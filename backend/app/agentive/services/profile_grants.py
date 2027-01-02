"""Private profile grants. Approval settings, actor identity and authority are distinct.

Only the explicit permissions transaction can create an operation grant. Existing
review rows, generic Policy CRUD and the visitor host have no issuance path.
"""

from copy import deepcopy
from dataclasses import dataclass

from jvspatial.core.context import get_default_context

from app.agentive.services import profile_management
from app.agentive.services.managed_operation_actor import (
    _manager,
    bound_operation_actor_id,
    change_operation_actor,
)
from app.agentive.services.profile_capability_settings import _load, validate_modes
from app.api.errors import BadRequestError, InsufficientPermissionsError
from app.config import settings
from app.contracts.operations import canonical_request_hash
from app.exceptions import AuthorizationUnavailableError
from app.middleware.permissions_cache import isolated_permissions_cache
from app.schemas.agentive.connection_profiles import (
    InstalledStaticReadCandidates,
    ManagedOperationActorRevision,
)
from app.services.app_operations.transaction_scope import graph_transaction_available
from app.services.sharing_write_scope import emit_sharing_change, sharing_write_scope
from app.utils.time import utc_now_iso


def _enabled(workspace):
    return bool(
        workspace
        and workspace in settings.INTEGRAL_PROFILE_GRANT_WORKSPACE_ALLOWLIST
        and workspace in settings.INTEGRAL_MANAGED_PROFILE_ACTOR_WORKSPACE_ALLOWLIST
    )


def _deny():
    raise InsufficientPermissionsError("Current exact profile permission required")


def _candidate(config, key, app):
    return InstalledStaticReadCandidates(
        key=key, app_id=app, expected_revision=config.revision
    )


async def _contracts(source, rows, modes):
    """Check actual registrations and issuer rights. Never convert a proposed row."""
    from app.services.app_operations.dispatch import operation_declaration_fingerprint
    from app.services.app_operations.registry import get_app_operation
    from app.services.hooks.errors import HookMisconfiguredError
    from app.services.hooks.registry import get_workspace_tools
    from app.services.hooks.tool_dispatch import resolve_handler
    from app.services.service_delegation import validate_policy_issuance

    result = {}
    for name, mode in modes.items():
        if mode == "off":
            continue
        row = rows[name]
        if row["type"] == "literal":
            result[name] = canonical_request_hash(row)
            continue
        if row.get("origin") != "registered":
            if mode == "review":
                continue  # Authoring-only review rows remain inert.
            raise BadRequestError(
                f"{name} is a review-only declaration. No executable export is installed."
            )
        if row["type"] == "skill":
            result[name] = canonical_request_hash(row)
            continue
        spec = get_app_operation(source.workspace_id, source.app_id, name)
        tool = (
            get_workspace_tools(source.workspace_id).get(spec.get("tool"))
            if spec
            else None
        )
        if (
            row["type"] not in {"direct", "staged", "read"}
            or not spec
            or spec.get("_app_id") != source.app_id
            or spec.get("_definition_fingerprint") != source.definition_fingerprint
            or not spec.get("authorization")
            or not tool
            or not tool.get("handler_ref")
            or any(
                tool.get(k)
                for k in (
                    "_package_installation_id",
                    "_mcp_connector_id",
                    "_mcp_connector_slug",
                )
            )
            or not spec.get("_bundle_slug")
            or tool.get("_bundle_slug") != spec["_bundle_slug"]
        ):
            raise BadRequestError(f"Current typed handler required for {name}")
        await validate_policy_issuance(
            issuer_id=source.manager_id,
            scope=f"app:{source.app_id}",
            actions=[f"app:{source.app_id}:{name}"],
        )
        try:
            resolve_handler(tool["handler_ref"])
        except HookMisconfiguredError as exc:
            raise BadRequestError(f"Installed handler unavailable for {name}") from exc
        result[name] = canonical_request_hash(
            {
                "operation": operation_declaration_fingerprint(spec),
                "handler": tool["handler_ref"],
            }
        )
    return result


async def _grant(source, config, rows, binding, change, revision, *, serving=False):
    validate_modes(rows, change.modes, change.within_skill)
    if not source.actor_binding or not source.actor_required:
        _deny()
    principal = await bound_operation_actor_id(
        config, source.profile_key, source.actor_binding, serving=serving
    )
    return {
        "version": 2,
        "scope": "profile_operations",
        "workspace": source.workspace_id,
        "profile": source.profile_key,
        "app": source.app_id,
        "actor": principal,
        "subject": source.profile_principal_id,
        "issuer": source.manager_id,
        "publication": source.published_version,
        "binding": source.actor_binding,
        "source": binding,
        "revision": revision,
        "modes": dict(change.modes),
        "within_skill": dict(change.within_skill),
        "contracts": await _contracts(source, rows, change.modes),
    }


async def save_permissions(actor, workspace, request):
    """Save an explicit owner delegation and its audit intent atomically."""
    from app.services.change_event import emit_change_event

    db = get_default_context().database
    if not graph_transaction_available(db):
        raise AuthorizationUnavailableError()
    ids = [item.app_id for item in request.changes] + request.withdraw
    if not ids or len(set(ids)) != len(ids):
        raise BadRequestError("One explicit change per App required")
    async with sharing_write_scope(
        workspace, principal_ids=(actor,), active_principal_ids=(actor,)
    ):
        with isolated_permissions_cache():
            manager = await _manager(actor, workspace)
            cfg = await profile_management.record(workspace)
            if not cfg or cfg.workspace_id != workspace:
                _deny()
            if request.changes and not _enabled(workspace):
                _deny()
            data = deepcopy(cfg.profile_operation_grants)
            group = data.setdefault(request.key, {"apps": {}})
            grants = group["apps"]
            digest = canonical_request_hash(
                {"issuer": manager.id, "request": request.model_dump()}
            )
            if group.get("request_id") == request.request_id:
                if (
                    group.get("digest") != digest
                    or group.get("revision") != cfg.revision
                ):
                    raise BadRequestError("Permissions changed. Reload the profile.")
                return _reply(cfg.revision, True, grants)
            if cfg.revision != request.expected_revision:
                raise BadRequestError("Permissions changed. Reload the profile.")
            for app in request.withdraw:
                if app not in grants:
                    raise BadRequestError("Unknown profile permission")
            # Validate the whole owner-visible snapshot before changing identity.
            prepared = {}
            for change in request.changes:
                source, _, rows, binding = await _load(
                    actor, workspace, _candidate(cfg, request.key, change.app_id)
                )
                if binding != change.source_fingerprint or not rows:
                    raise BadRequestError("App or profile changed. Reload permissions.")
                validate_modes(rows, change.modes, change.within_skill)
                prepared[change.app_id] = (
                    source,
                    rows,
                    await _contracts(source, rows, change.modes),
                )
            if any(not s.actor_binding for s, _, _ in prepared.values()):
                # Joined relationship transaction. Any later error rolls this back too.
                await change_operation_actor(
                    actor,
                    workspace,
                    ManagedOperationActorRevision(
                        key=request.key, expected_revision=cfg.revision
                    ),
                )
                cfg = await profile_management.record(workspace)
            revision = cfg.revision + 1
            reviews = deepcopy(cfg.capability_review_settings)
            choices = reviews.setdefault(request.key, {})
            before = {app: grants[app]["revision"] for app in ids if app in grants}
            from app.services.profile_operation_runtime import replace_policies

            for app in request.withdraw:
                await replace_policies(grants[app], None)
                del grants[app]
                choices.pop(app, None)
            for change in request.changes:
                source, _, rows, binding = await _load(
                    actor, workspace, _candidate(cfg, request.key, change.app_id)
                )
                grant = await _grant(source, cfg, rows, binding, change, revision)
                earlier, old_rows, old_contracts = prepared[change.app_id]
                if (
                    rows != old_rows
                    or grant["contracts"] != old_contracts
                    or source.definition_fingerprint != earlier.definition_fingerprint
                    or source.artifact_fingerprint != earlier.artifact_fingerprint
                    or source.published_version != earlier.published_version
                    or source.profile_principal_id != earlier.profile_principal_id
                ):
                    raise BadRequestError(
                        "App or profile changed during permission update"
                    )
                await replace_policies(grants.get(change.app_id), grant)
                grants[change.app_id] = grant
                choices[change.app_id] = {
                    "source_fingerprint": binding,
                    "subject": grant["subject"],
                    "actor_binding": grant["binding"],
                    "issuer": manager.id,
                    "modes": grant["modes"],
                    "within_skill": grant["within_skill"],
                    "revision": revision,
                    "updated_at": utc_now_iso(),
                    "explicit_permissions": True,
                }
            if (
                sum(len(g["apps"]) for g in data.values()) > 100
                or sum(len(a) for a in reviews.values()) > 100
            ):
                raise BadRequestError("Profile permission limit exceeded")
            group.update(
                revision=revision, request_id=request.request_id, digest=digest
            )
            changed = await get_default_context().database.find_one_and_update(
                "node",
                {"id": cfg.id, "context.revision": cfg.revision},
                {
                    "$set": {
                        "context.revision": revision,
                        "context.profile_operation_grants": data,
                        "context.capability_review_settings": reviews,
                    }
                },
            )
            if changed is None:
                raise BadRequestError("Concurrent profile update. Reload permissions.")
            await emit_sharing_change(
                clock={"id": cfg.id, "context": {"revision": revision}},
                emitter=emit_change_event,
                actor_kind="human",
                actor_id=manager.id,
                action="workspace.update",
                resource_type="Workspace",
                resource_id=workspace,
                scope=f"ws:{workspace}",
                before={"permission_revisions": before},
                after={
                    "profile_permission_change": request.key,
                    "revision": revision,
                    "withdrawn": request.withdraw,
                    "selections": [
                        {
                            "app": c.app_id,
                            "actor": grants[c.app_id]["actor"],
                            "modes": c.modes,
                            "within_skill": c.within_skill,
                            "source": grants[c.app_id]["source"],
                        }
                        for c in request.changes
                    ],
                },
            )
    return _reply(revision, False, grants)


def _reply(revision, replayed, grants):
    return {
        "revision": revision,
        "replayed": replayed,
        "scope": (
            "profile_operations"
            if any(g.get("policies") for g in grants.values())
            else "private_profile"
        ),
        "live_activation_supported": any(g.get("policies") for g in grants.values()),
    }


@dataclass(frozen=True)
class CurrentGrant:
    actor_id: str
    revision: int
    path: tuple[str, ...]
    operation: str
    kind: str
    source: object
    contract_fingerprint: str
    mode: str = "standing"
    policy_id: str = ""


async def current_grant(
    workspace,
    profile,
    app,
    operation,
    *,
    skill_path=(),
    serving=False,
    allow_review=False,
):
    """Rebuild the exact decision from the owner record on each invocation.

    Internal host inputs only. No model-provided skill ancestry or principal.
    This check is necessary but insufficient for a command effect.
    """
    (decision,) = await current_app_grants(
        workspace,
        profile,
        app,
        ((operation, skill_path),),
        serving=serving,
        allow_review=allow_review,
    )
    return decision


async def current_app_grants(
    workspace, profile, app, selections, *, serving=False, allow_review=False
):
    """Validate one App catalogue at one boundary, then every exact skill path."""
    saved, source, rows = await _checked_app(
        workspace, profile, app, selections=selections, serving=serving
    )
    return tuple(
        _decision(saved, source, rows, operation, path, allow_review)
        for operation, path in selections
    )


async def _checked_app(workspace, profile, app, *, selections, serving, discovery=None):
    """One fresh owner and installation check. Never retain a decision across calls.

    Discovery derives the selections from the very rows validated here. It
    requires the original owner record, so a changed selection fails closed.
    """
    from app.schemas.agentive.connection_profiles import ProfilePermissionChange

    if not _enabled(workspace) or (not selections and discovery is None):
        _deny()
    with isolated_permissions_cache():
        cfg = await profile_management.record(workspace)
        saved = (
            cfg.profile_operation_grants.get(profile, {}).get("apps", {}).get(app)
            if cfg
            else None
        )
        if (
            not saved
            or (
                discovery is not None
                and (cfg.revision != discovery[0] or saved != discovery[1])
            )
            or any(
                type(path) is not tuple
                or operation not in saved["contracts"]
                or len(path) > 32
                for operation, path in selections
            )
        ):
            _deny()
        source, fresh, rows, binding = await _load(
            saved["issuer"], workspace, _candidate(cfg, profile, app), serving=serving
        )
        if fresh.revision != cfg.revision:
            _deny()
        selection = ProfilePermissionChange(
            app_id=app,
            source_fingerprint=binding,
            modes=saved["modes"],
            within_skill=saved["within_skill"],
        )
        validate_modes(rows, selection.modes, selection.within_skill)
        if binding != saved["source"] or {
            k: v for k, v in saved.items() if k != "policies"
        } != await _grant(
            source, cfg, rows, binding, selection, saved["revision"], serving=serving
        ):
            _deny()
        return saved, source, rows


def _decision(saved, source, rows, operation, skill_path, allow_review):
    if not allow_review and any(
        saved["modes"].get(k) != "standing" for k in (*skill_path, operation)
    ):
        _deny()
    parent = None
    for key in (*skill_path, operation):
        if key not in saved["contracts"] or (
            parent and key not in rows[parent]["dependencies"]
        ):
            _deny()
        if key in saved["within_skill"] and saved["within_skill"][key] != parent:
            _deny()
        if key != operation and rows[key]["type"] != "skill":
            _deny()
        parent = key
    if rows[operation]["type"] == "skill" or operation in skill_path:
        _deny()
    return CurrentGrant(
        saved["actor"],
        saved["revision"],
        skill_path,
        operation,
        rows[operation]["type"],
        source,
        saved["contracts"][operation],
        (
            "review"
            if any(saved["modes"].get(k) == "review" for k in (*skill_path, operation))
            else "standing"
        ),
        saved.get("policies", {}).get(operation, ""),
    )


async def read_signed_information(workspace, profile, app, key):
    """Private host. Expand server-owned skill dependencies, never client paths.

    Return only signed literal App text, after current authorization and
    mandatory audit. No App mutation handler or arbitrary callback runs here.
    """
    from uuid import uuid4

    from app.agentive.services.installed_static_preview import _audit_saved_read
    from app.services.app_operation_authority import managed_operation_decision

    cfg = await profile_management.record(workspace)
    record = (
        cfg.profile_operation_grants.get(profile, {}).get("apps", {}).get(app)
        if cfg
        else None
    )
    if not record or not _enabled(workspace) or key not in record["contracts"]:
        _deny()
    _, _, rows, _ = await _load(
        record["issuer"], workspace, _candidate(cfg, profile, app)
    )
    result = {}
    session = uuid4().hex
    visited = set()
    paths = {}

    async def visit(name, path):
        if name in visited or name not in rows or name not in record["contracts"]:
            _deny()
        visited.add(name)
        row = rows[name]
        if row["type"] == "skill":
            if name in record["within_skill"] and (
                not path or path[-1] != record["within_skill"][name]
            ):
                _deny()
            for child in row["dependencies"]:
                await visit(child, (*path, name))
            return
        if row["type"] != "literal":
            _deny()
        grant = await managed_operation_decision(
            workspace_id=workspace,
            profile_key=profile,
            app_id=app,
            operation_key=name,
            resolved_payload={},
            skill_path=path,
        )
        if (
            grant.revision != record["revision"]
            or grant.source.revision != cfg.revision
        ):
            _deny()
        await _audit_saved_read(grant.source, name, session, managed_grant=grant)
        paths[name] = path
        result[name] = {"text": row["text"]}

    await visit(key, ())
    latest = await profile_management.record(workspace)
    if not result or not latest or latest.revision != cfg.revision:
        _deny()
    for name, path in paths.items():
        fresh = await current_grant(workspace, profile, app, name, skill_path=path)
        if fresh.source.revision != cfg.revision:
            _deny()
    return result


async def permission_summary(source, config, rows, binding, saved):
    """Server readback of delegated scope only. Do not imply visitor or effect access."""
    from app.api.errors import JVSpatialAPIException
    from app.schemas.agentive.connection_profiles import ProfilePermissionChange

    record = (
        config.profile_operation_grants.get(source.profile_key, {})
        .get("apps", {})
        .get(source.app_id)
    )
    if not _enabled(source.workspace_id):
        return {"permission_status": "disabled"} if record else {}
    status = "unissued"
    if record:
        status = "stale"
        try:
            if (
                saved
                and saved.get("explicit_permissions")
                and record["source"] == binding
            ):
                original, _, fresh, fingerprint = await _load(
                    record["issuer"],
                    source.workspace_id,
                    _candidate(config, source.profile_key, source.app_id),
                )
                selection = ProfilePermissionChange(
                    app_id=source.app_id,
                    source_fingerprint=binding,
                    modes=saved["modes"],
                    within_skill=saved["within_skill"],
                )
                if {k: v for k, v in record.items() if k != "policies"} == await _grant(
                    original, config, fresh, fingerprint, selection, saved["revision"]
                ):
                    status = "current"
        except (JVSpatialAPIException, AuthorizationUnavailableError, ValueError):
            pass
    return {"permission_status": status, "private_permissions": True}
