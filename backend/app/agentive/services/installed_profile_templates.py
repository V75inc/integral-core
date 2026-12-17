"""Materialize signed App declarations into inert workspace profile drafts."""

from copy import deepcopy
from uuid import uuid4

from jvspatial.api.exceptions import JVSpatialAPIException
from jvspatial.core.context import get_default_context

from app.api.errors import BadRequestError
from app.models.nodes import App
from app.schemas.agentive.app_profile_templates import parse_templates
from app.services.access_delegation import current_definition
from app.services.app_operations.transaction_scope import postgres_graph_transaction
from app.services.entitlements import require_installed_app_entitlement
from app.services.membership_write_scope import membership_write_scope
from app.services.model_authority import platform_seed_model

_PRESENTATION = ("name", "description", "icon", "persona")


def declarations(manifest):
    """Read the profile templates from an App-scoped manifest."""
    return (manifest.get("app") or {}).get("profile_templates", [])


async def _signed_templates(app, canonical):
    """Only the installed, producer-verified artifact may supply defaults or scope."""
    library = await platform_seed_model(app.installed_from_library_id)
    meta = library.metadata if library else {}
    if (
        meta.get("seed_status") != "active"
        or meta.get("signature_verified") is not True
        or meta.get("signature_reason") != "valid"
        or not app.installed_artifact_fingerprint
        or meta.get("bundle_fingerprint") != app.installed_artifact_fingerprint
        or meta.get("slug") != app.installed_package_slug
    ):
        raise BadRequestError("Profile templates require a current signed App package")
    authored = parse_templates(declarations(library.manifest))
    if authored != declarations(canonical):
        raise BadRequestError(
            "Installed profile templates differ from the signed package"
        )
    return authored


async def current_template(workspace, origin):
    """Recheck the owning installation before publication or identity use."""
    app = await App.find_one({"id": origin["app_id"]})
    if not app or app.workspace_id != workspace or app.lifecycle_state != "active":
        return False
    try:
        await require_installed_app_entitlement(app)
        _, definition = await current_definition(app.id)
        templates = await _signed_templates(
            app, definition["context"]["canonical_manifest"]
        )
    except (ValueError, JVSpatialAPIException):
        return False
    return origin["defaults"] in templates


def requested_keys(origin, package, app_id):
    """Resolve the template ceiling for one independently authorized installation."""
    if origin is None:
        return None
    if package == origin["package"] and app_id != origin["app_id"]:
        return set()
    return set(origin["defaults"]["requested_capabilities"].get(package, []))


async def _withdraw(config, key):
    """Retire routes and grants minted for the previous authority contract."""
    from app.services.profile_operation_runtime import replace_policies

    group = config.profile_operation_grants.pop(key, {})
    for grant in group.get("apps", {}).values():
        await replace_policies(grant, None)
    config.capability_review_settings.pop(key, None)
    config.managed_operation_actor_identities.pop(key, None)
    config.public_profile_service_identities.pop(key, None)
    config.bindings = {
        route: target for route, target in config.bindings.items() if target != key
    }
    config.native_chat_profiles = [
        target for target in config.native_chat_profiles if target != key
    ]
    if config.public_web_chat.get("profile_key") == key:
        config.public_web_chat = {
            **config.public_web_chat,
            "profile_key": None,
            "enabled": False,
            "generation": config.public_web_chat.get("generation", 0) + 1,
        }


async def sync_templates(app, canonical, *, retire=False):
    """Join the App lifecycle transaction and serialize with profile edits."""
    from app.agentive.services.profile_management import record
    from app.agentive.services.profile_principals import ensure_principal

    async with postgres_graph_transaction(), membership_write_scope(app.workspace_id):
        desired = [] if retire else await _signed_templates(app, canonical)
        config = await record(app.workspace_id, create=True)
        profiles = deepcopy(config.profiles)
        existing = {
            item["template"]["defaults"]["key"]: key
            for key, item in profiles.items()
            if item.get("template", {}).get("app_id") == app.id
        }
        for template in desired:
            key = existing.pop(template["key"], None)
            origin = {
                "app_id": app.id,
                "package": app.installed_package_slug,
                "defaults": template,
            }
            if key is None:
                if len(profiles) >= 100:
                    raise BadRequestError("Workspace profile limit reached")
                key = f"p_{uuid4().hex}"
                draft = {field: template[field] for field in _PRESENTATION}
                draft.update(
                    key=key, audience=template["audience"], tools=[], omissions=[]
                )
                item = profiles[key] = {"draft": draft, "template": origin}
                await ensure_principal(config, key, item, draft_app=app)
                continue
            item = profiles[key]
            old = item["template"]["defaults"]
            if old == template:
                continue
            if template["revision"] <= old["revision"]:
                raise BadRequestError(
                    "Changed profile templates require a higher revision"
                )
            for field in _PRESENTATION:
                if item["draft"].get(field) == old[field]:
                    item["draft"][field] = template[field]
            if any(
                old[field] != template[field]
                for field in ("audience", "requested_capabilities")
            ):
                await _withdraw(config, key)
                item.pop("published", None)
                item["draft"]["audience"] = template["audience"]
            item.pop("test", None)
            item["template"] = origin
        for key in existing.values():
            await _withdraw(config, key)
            del profiles[key]
        if profiles != config.profiles:
            values = {
                "context.profiles": profiles,
                "context.revision": config.revision + 1,
                **{
                    f"context.{field}": getattr(config, field)
                    for field in (
                        "native_chat_profiles",
                        "bindings",
                        "public_web_chat",
                        "capability_review_settings",
                        "managed_operation_actor_identities",
                        "profile_operation_grants",
                        "public_profile_service_identities",
                    )
                },
            }
            updated = await get_default_context().database.find_one_and_update(
                "node",
                {"id": config.id, "context.revision": config.revision},
                {"$set": values},
            )
            if updated is None:
                raise BadRequestError(
                    "Workspace profiles changed during App installation"
                )
