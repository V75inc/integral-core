"""Version-bound profile permission review of signed installed App capabilities.

Settings alone confer no authority. The explicit grant transaction binds them to
current profile identity, publication, issuer and executable App contracts.
"""

from copy import deepcopy
from dataclasses import replace

from jvspatial.core.context import get_default_context

from app.agentive.services import profile_management
from app.agentive.services.installed_static_preview import current_review_source
from app.agentive.services.managed_operation_actor import (
    bound_operation_actor_id,
    private_actor_binding,
)
from app.api.errors import BadRequestError, InsufficientPermissionsError
from app.contracts.operations import canonical_request_hash
from app.exceptions import AuthorizationUnavailableError
from app.middleware.permissions_cache import isolated_permissions_cache
from app.schemas.agentive.connection_profiles import SaveCapabilitySettings
from app.services.app_operations.transaction_scope import graph_transaction_available
from app.services.capability_audiences import CapabilityAudienceError
from app.services.profile_capability_review import review_declarations
from app.services.sharing_write_scope import emit_sharing_change, sharing_write_scope
from app.utils.time import utc_now_iso


def _catalogue(reads, installed, authored, *, audience="public"):
    """Only signed declarations present in both sources. No raw tool keys."""
    try:
        canonical = installed["app"]
        raw = authored["app"].get("profile_review")
        if canonical_request_hash({"review": raw}) != canonical_request_hash(
            {"review": canonical.get("profile_review")}
        ):
            raise CapabilityAudienceError("Declaration mismatch")
        reserved = {
            item["key"]
            for section in ("tools", "queries", "operations", "skills", "static_reads")
            for item in canonical.get(section, [])
        }
        candidates = (
            review_declarations(raw, reserved=reserved) if raw is not None else []
        )
        rows = {row["key"]: row for row in candidates}
        for read in reads:
            if read.key in rows:
                raise CapabilityAudienceError("Duplicate read")
            rows[read.key] = {
                "key": read.key,
                "audience": read.audience,
                "name": read.name,
                "type": "literal",
                "dependencies": [],
                "text": read.text,
            }
        from app.services.profile_exports import export_rows

        exports = canonical.get("profile_exports")
        if exports != authored["app"].get("profile_exports"):
            raise CapabilityAudienceError("App profile exports changed")
        extra = export_rows(
            exports,
            canonical.get("static_reads", []),
            canonical.get("operations", []),
            canonical.get("tools", []),
            audience=audience,
        )
        if rows.keys() & extra.keys():
            raise CapabilityAudienceError("Conflicting capability declarations")
        rows.update(extra)
        if len(rows) > 100:
            raise CapabilityAudienceError("Review limit exceeded")
        return rows
    except (ValueError, CapabilityAudienceError) as exc:
        raise BadRequestError(
            "Current signed capability declarations required"
        ) from exc


def validate_modes(rows, modes, within_skill=None):
    """Require complete selection. A skill must never upgrade its dependencies."""
    within_skill = within_skill or {}
    if set(rows) != set(modes):
        raise BadRequestError("Review each current capability")
    for key, parent in within_skill.items():
        if (
            key not in rows
            or parent not in rows
            or key == parent
            or rows[parent]["type"] != "skill"
            or key not in rows[parent]["dependencies"]
            or modes[parent] == "off"
            or modes[key] == "off"
        ):
            raise BadRequestError("Select a current required skill dependency")
    for key, mode in modes.items():
        if mode not in ("off", "review", "standing"):
            raise BadRequestError("Unknown review mode")
        row = rows[key]
        if mode == "standing" and row["type"] == "staged":
            raise BadRequestError("App requires review")
        for dependency in row["dependencies"]:
            if mode != "off" and within_skill.get(dependency, key) != key:
                raise BadRequestError("Dependency reserved for a different skill")
            if mode != "off" and modes.get(dependency, "off") == "off":
                raise BadRequestError("Enable the required capabilities first")
            if mode == "standing" and modes.get(dependency) != "standing":
                raise BadRequestError("Automatic use requires automatic dependencies")


def _binding(source, rows):
    return canonical_request_hash(
        {
            "version": 3 if source.actor_required else 2,
            **(
                {"actor_binding": source.actor_binding} if source.actor_required else {}
            ),
            "workspace": source.workspace_id,
            "profile": source.profile_key,
            "publication": source.published_version,
            "identity": source.public_actor_id,
            "subject": source.profile_principal_id,
            "installation": source.app_id,
            "artifact": source.artifact_fingerprint,
            "definition": source.definition_fingerprint,
            "candidates": rows,
        }
    )


async def _load(actor, workspace, request, *, serving=False):
    source, installed, authored = await current_review_source(
        actor, workspace, request, serving=serving
    )
    config = await profile_management.record(workspace)
    if config is None or config.revision != request.expected_revision:
        raise BadRequestError("Profiles changed. Reload and try again.")
    required, binding = await private_actor_binding(
        config, request.key, serving=serving
    )
    source = replace(source, actor_required=required, actor_binding=binding)
    rows = _catalogue(source.reads, installed, authored, audience=source.audience)
    if source.template_keys is not None:
        rows = {key: row for key, row in rows.items() if key in source.template_keys}
        while any(set(row["dependencies"]) - rows.keys() for row in rows.values()):
            rows = {
                key: row
                for key, row in rows.items()
                if set(row["dependencies"]) <= rows.keys()
            }
    return source, config, rows, _binding(source, rows)


def _same_actor(source, saved):
    return (
        saved.get("subject") == source.profile_principal_id
        and saved.get("actor_binding") == source.actor_binding
        and (
            not source.actor_required
            or bool(source.actor_binding)
            or "standing" not in saved["modes"].values()
        )
    )


async def describe_declarations(actor, workspace, request):
    """List only names, dependencies, kinds and audiences. Never issue a save binding."""
    from app.agentive.services.installed_static_preview import draft_declaration_source

    rows = _catalogue(*await draft_declaration_source(actor, workspace, request))
    return {
        "app_id": request.app_id,
        "revision": request.expected_revision,
        "activation_supported": False,
        "candidates": [
            {
                key: row[key]
                for key in ("key", "name", "dependencies", "type", "audience")
            }
            for row in rows.values()
        ],
    }


async def describe_settings(actor, workspace, request):
    """Fresh manager read. No opaque actor, issuer or policy identifiers leave Core."""
    with isolated_permissions_cache():
        source, config, rows, binding = await _load(actor, workspace, request)
        saved = config.capability_review_settings.get(request.key, {}).get(
            request.app_id
        )
        modes = dict.fromkeys(rows, "off")
        state = "unset"
        within_skill = {}
        if saved is not None:
            state = "stale"
            if saved["source_fingerprint"] == binding and _same_actor(source, saved):
                modes = saved["modes"]
                within_skill = saved.get("within_skill", {})
                validate_modes(rows, modes, within_skill)
                state = "saved"
        from app.agentive.services.profile_grants import permission_summary

        summary = await permission_summary(source, config, rows, binding, saved)
        return {
            **summary,
            "profile_key": request.key,
            "profile_name": config.profiles[request.key]["published"]["name"],
            "app_id": request.app_id,
            "revision": config.revision,
            "published_version": source.published_version,
            "source_fingerprint": binding,
            "state": state,
            "within_skill": within_skill,
            "activation_supported": False,
            "candidates": [{**row, "mode": modes[k]} for k, row in rows.items()],
        }


async def save_settings(actor, workspace, request: SaveCapabilitySettings):
    """Persist one complete reviewed selection under the relationship write fence."""
    from app.services.change_event import emit_change_event

    db = get_default_context().database
    if not graph_transaction_available(db):
        raise AuthorizationUnavailableError()
    async with sharing_write_scope(
        workspace, principal_ids=(actor,), active_principal_ids=(actor,)
    ):
        with isolated_permissions_cache():
            source, config, rows, binding = await _load(actor, workspace, request)
            if request.source_fingerprint != binding or not rows:
                raise BadRequestError("Reload current App and profile before saving")
            validate_modes(rows, request.modes, request.within_skill)
            if (
                source.actor_required
                and not source.actor_binding
                and "standing" in request.modes.values()
            ):
                raise BadRequestError(
                    "A current owner-provisioned profile identity is required for automatic use"
                )
            records = deepcopy(config.capability_review_settings)
            by_app = records.setdefault(request.key, {})
            old = by_app.get(request.app_id)
            if old and old.get("explicit_permissions"):
                raise BadRequestError(
                    "Use Save permissions to change an active managed selection"
                )
            if (
                old
                and old.get("within_skill")
                and "within_skill" not in request.model_fields_set
            ):
                raise BadRequestError("Review current skill restrictions")
            revision = config.revision + 1
            by_app[request.app_id] = {
                "source_fingerprint": binding,
                "issuer": source.manager_id,
                "subject": source.profile_principal_id,
                **(
                    {"actor_binding": source.actor_binding}
                    if source.actor_required
                    else {}
                ),
                "modes": request.modes,
                "within_skill": request.within_skill,
                "revision": revision,
                "updated_at": utc_now_iso(),
            }
            if sum(len(row) for row in records.values()) > 100:
                raise BadRequestError("Workspace profile rule limit exceeded")
            updated = await db.find_one_and_update(
                "node",
                {"id": config.id, "context.revision": config.revision},
                {
                    "$set": {
                        "context.revision": revision,
                        "context.capability_review_settings": records,
                    }
                },
            )
            if updated is None:
                raise BadRequestError("Profiles changed. Reload and try again.")
            await emit_sharing_change(
                clock={"id": config.id, "context": {"revision": revision}},
                emitter=emit_change_event,
                actor_kind="human",
                actor_id=source.manager_id,
                action="workspace.update",
                resource_type="Workspace",
                resource_id=workspace,
                scope=f"ws:{workspace}",
                before=(
                    {"modes": old["modes"], "within_skill": old.get("within_skill", {})}
                    if old
                    else None
                ),
                after={
                    "profile_capability_review": request.key,
                    "profile_principal_id": source.profile_principal_id,
                    **(
                        {"actor_binding": source.actor_binding}
                        if source.actor_required
                        else {}
                    ),
                    "app_id": request.app_id,
                    "published_version": source.published_version,
                    "configuration_revision": revision,
                    "source_fingerprint": binding,
                    "modes": request.modes,
                    "within_skill": request.within_skill,
                },
            )
    return await profile_management.describe(actor, workspace)


async def automatic_literals(actor, workspace, request):
    """Re-evaluate a manager's own private, reviewed literal selection each time."""
    with isolated_permissions_cache():
        source, config, rows, binding = await _load(actor, workspace, request)
        saved = config.capability_review_settings.get(request.key, {}).get(
            request.app_id
        )
        if (
            not saved
            or saved.get("explicit_permissions")
            or saved["source_fingerprint"] != binding
            or not _same_actor(source, saved)
            or saved["issuer"] != source.manager_id
        ):
            raise InsufficientPermissionsError("Current manager review required")
        validate_modes(rows, saved["modes"], saved.get("within_skill", {}))
        keys = frozenset(
            key
            for key, mode in saved["modes"].items()
            if mode == "standing"
            and rows[key]["type"] == "literal"
            and key not in saved.get("within_skill", {})
        )
        if not keys:
            raise InsufficientPermissionsError("No approved automatic reads")
        return source, keys, saved["revision"]


async def reviewed_operation_identity(
    actor, workspace, request, *, operation_key: str, idempotency_key: str
):
    """Derive the private journal namespace from an exact owner-reviewed App.

    For identity comparison only. This does not attest skill execution,
    establish a grant, dispatch, read saved output or authorize release.
    No caller-selected execution subject or principal aliases are accepted.
    """
    from app.contracts.operations import OperationIdentity

    with isolated_permissions_cache():
        source, config, rows, binding = await _load(actor, workspace, request)
        saved = config.capability_review_settings.get(request.key, {}).get(
            request.app_id
        )
        if (
            not saved
            or not source.actor_required
            or not source.actor_binding
            or not _same_actor(source, saved)
            or saved["issuer"] != source.manager_id
            or saved["source_fingerprint"] != binding
            or rows.get(operation_key, {}).get("type") not in ("read", "direct")
            or saved["modes"].get(operation_key) != "standing"
            or type(idempotency_key) is not str
            or not 1 <= len(idempotency_key) <= 256
            or idempotency_key != idempotency_key.strip()
            or not idempotency_key.isprintable()
        ):
            raise InsufficientPermissionsError(
                "Current managed operation review required"
            )
        validate_modes(rows, saved["modes"], saved.get("within_skill", {}))
        return OperationIdentity.create(
            workspace_id=source.workspace_id,
            app_id=source.app_id,
            operation_key=operation_key,
            principal_id=await bound_operation_actor_id(
                config, request.key, source.actor_binding
            ),
            idempotency_key=idempotency_key,
        )
