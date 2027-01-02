"""Workspace API — canonical surface for the workspace model.

Personal and Organization workspaces are exposed under one path; ``kind``
discriminates behaviour. Org-kind workspaces own members
(``IS_MEMBER_OF``), invitations (``INVITED_TO``), and a storage quota;
personal-kind workspaces have a single implicit member (the owner), no
invitations, and no quota enforcement.
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from jvspatial.api import endpoint
from jvspatial.api.exceptions import FileTooLargeError, ValidationError

from app.api.attachments import _read_multipart_files
from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    MissingAuthenticationError,
    ResourceConflictError,
    ResourceNotFoundError,
)
from app.api.utils import export_node, public_user_view, resolve_principal_id
from app.api.validators_common import (
    compute_fold,
    non_empty_after_strip,
    validate_hex_color,
)
from app.config import settings
from app.models.edges import HAS_ATTACHMENT, IS_MEMBER_OF
from app.models.nodes import Attachment, Workspace
from app.schemas.avatar import (
    AvatarUploadResponse,
    AvatarValidationError,
    AvatarVariant,
)
from app.schemas.resident_assignment import ResidentAssignmentSettings
from app.schemas.workspace_membership import WorkspaceMembershipInput
from app.schemas.workspace_provisioning import WorkspaceProvisioningSummary
from app.services.app_graph import catalog_workspace
from app.services.attachment_storage import get_attachment_storage_service
from app.services.authority_facts import relationship_flag, relationship_literal
from app.services.avatar_resize import resize_avatar
from app.services.change_event import emit_change_event
from app.services.email_identity import roster_account_emails
from app.services.host_hooks import enrich_workspace_export
from app.services.permissions import get_user_node
from app.services.workspace_permissions import (
    can_access_workspace,
    count_owned_personal_workspaces,
    is_workspace_owner,
    list_accessible_workspaces,
    member_creation_flags,
    read_member_facts,
)
from app.utils.time import utc_now_iso

logger = logging.getLogger(__name__)


async def _validate_raw_member_rights(request: Request) -> None:
    """Reject raw HTTP rights coercion; in-process kwargs are service-validated.

    The pinned endpoint binder reduces Annotated StrictBool to bool. Validate
    the original JSON with the schema before trusting the bound parameters.
    Rights supplied via query strings are not JSON booleans and are refused.
    """
    if request.method not in {"POST", "PATCH"}:
        return
    fields = {"role", "can_create_apps", "can_create_tracks"}
    if any(field in request.query_params for field in fields):
        raise BadRequestError(message="Membership rights must be supplied as JSON")
    try:
        body = await request.json()
        WorkspaceMembershipInput.model_validate(body)
    except ValueError as exc:
        raise BadRequestError(message="Invalid membership rights") from exc


# Suggested workspace-type categories surfaced in the UI. The set is
# advisory — callers may pass any non-empty string. ``workspace_type="personal"``
# provisions a ``kind="personal"`` workspace; anything else (canonically
# ``"collaborative"``) provisions a ``kind="collaborative"`` workspace with a
# member pool + invitations. ``"company"`` / ``"organization"`` are accepted as
# legacy aliases for ``"collaborative"`` (see ``_kind_for_workspace_type``).
SUGGESTED_WORKSPACE_TYPES = ("collaborative", "personal")


def _kind_for_workspace_type(workspace_type: str) -> str:
    """Map a validated ``workspace_type`` label to the stored ``kind``.

    ``"personal"`` → ``"personal"``; everything else → ``"organization"``,
    which is the canonical INTERNAL discriminator for a collaborative
    (multi-member) workspace. The user-facing TERM is "Collaborative"
    (``workspace_type="collaborative"``); the stored ``kind`` stays
    ``"organization"`` so the permission layer's existing checks keep working.
    Recognize collaborative-kind anywhere via
    :func:`app.services.workspace_kind.is_collaborative_kind`.
    """
    return "personal" if workspace_type == "personal" else "organization"


def _validate_workspace_type(value: Optional[str]) -> str:
    """Normalize and validate the user-facing workspace_type label."""
    raw = (value or "").strip().lower()
    if not raw:
        from app.runtime.composition import runtime

        return (
            "personal"
            if "organization" not in runtime().workspace_kinds
            else "collaborative"
        )
    if len(raw) > 40:
        raise BadRequestError(message="workspace_type must be 40 characters or fewer")
    if not all(ch.isalnum() or ch in ("-", "_") for ch in raw):
        raise BadRequestError(
            message="workspace_type may contain only letters, digits, '-' or '_'"
        )
    return raw


async def _caller_member_creation_flags(
    user_id: str, ws: Workspace
) -> tuple[bool, bool]:
    """Return ``(can_create_apps, can_create_tracks)`` for the caller.

    Owners hold both rights
    unconditionally. For org members — INCLUDING admins — creation rights are
    a selective, explicitly-granted capability carried on the ``IS_MEMBER_OF``
    edge (per the access model's "selective creation rights for apps/tracks"
    and the 9ffd952 "authority requires explicit grant" tier split). Admin role
    governs the member pool / settings, not app/track creation, so the stored
    edge flags are honored rather than auto-granted.
    """
    if await is_workspace_owner(user_id, ws.id):
        return True, True
    if ws.kind == "personal":
        return False, False
    user = await get_user_node(user_id)
    if not user:
        return False, False
    return await member_creation_flags(user, ws.id)


async def _export_workspace(
    ws: Workspace,
    your_role: str = "",
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    data = await export_node(ws)
    if your_role:
        data["your_role"] = your_role
    if user_id:
        can_apps, can_tracks = await _caller_member_creation_flags(user_id, ws)
        data["can_create_apps"] = can_apps
        data["can_create_tracks"] = can_tracks
    # Host cells may attach opaque enricher fields via enrich_workspace_export.
    return await enrich_workspace_export(data, ws.id)


async def _assert_workspace_name_unique_for_user(
    user_id: str,
    name_fold: str,
    raw_name: str,
    exclude_id: Optional[str] = None,
) -> None:
    """Reject duplicate workspace names owned by the same user (any kind)."""
    if not name_fold:
        return
    accessible = await list_accessible_workspaces(user_id)
    for ws in accessible:
        if exclude_id is not None and ws.id == exclude_id:
            continue
        if (getattr(ws, "name_fold", "") or "") != name_fold:
            continue
        if not await is_workspace_owner(user_id, ws.id):
            continue
        err = ResourceConflictError(
            message=(
                f"Workspace with name '{raw_name}' already exists under your account"
            ),
            details={
                "entity": "workspace",
                "field": "name",
                "value": raw_name,
                "conflict_id": ws.id,
            },
        )
        err.error_code = "resource.duplicate_workspace"
        raise err


async def _require_workspace_role(
    workspace_id: str, user_id: str, minimum: str = "member"
) -> tuple[Workspace, str]:
    """Resolve workspace + caller's role, gate on minimum."""
    ws = await Workspace.get(workspace_id)
    if not ws:
        raise ResourceNotFoundError(message="Workspace not found")
    role = await can_access_workspace(user_id, workspace_id)
    if role == "none":
        raise InsufficientPermissionsError(message="Access denied")
    rank = {"none": 0, "guest": 1, "member": 2, "admin": 3, "owner": 4}
    if rank.get(role, 0) < rank.get(minimum, 2):
        raise InsufficientPermissionsError(message="Insufficient role")
    return ws, role


# ── Listing & detail ────────────────────────────────────────────────────────


@endpoint("/workspaces", methods=["GET"], auth=True, tags=["Workspaces"])
async def list_workspaces(
    request: Request, limit: Optional[int] = None
) -> Dict[str, Any]:
    """List every workspace the user can read (Personal + each org membership)."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    user = await get_user_node(user_id)
    if not user:
        return {"workspaces": [], "total": 0}
    if limit is not None:
        # Bounded navigation projection without per-row export/host enrichers.
        from app.services.request_scope import resolve_workspace_id_from_request

        page_size = min(max(limit, 1), 20)
        current = await resolve_workspace_id_from_request(request, user_id)
        workspaces = await list_accessible_workspaces(user_id, limit=page_size + 1)
        rows = {workspace.id: workspace for workspace in workspaces}
        if current and current not in rows:
            active = await Workspace.get(current)
            if active is not None and await can_access_workspace(user_id, current) in {
                "owner",
                "admin",
                "member",
            }:
                rows[current] = active
        ordered = sorted(rows.values(), key=lambda ws: ws.id != current)
        return {
            "workspaces": [
                {"id": row.id, "name": row.name} for row in ordered[:page_size]
            ],
            "has_more": len(ordered) > page_size,
        }
    workspaces = await list_accessible_workspaces(user_id)
    items: List[Dict[str, Any]] = []
    for ws in workspaces:
        role = await can_access_workspace(user_id, ws.id)
        items.append(await _export_workspace(ws, role, user_id))
    return {"workspaces": items, "total": len(items)}


@endpoint(
    "/library/workspace-models",
    methods=["GET"],
    auth=True,
    tags=["Library"],
)
async def list_workspace_operational_models(request: Request) -> Dict[str, Any]:
    """List library bundles authored at ``scope: workspace``.

    Frontend surface for the workspace-creation picker (Phase D4). Filters
    ``load_library_operational_models()`` down to scope=workspace bundles so the
    client never has to know about app/track-scope packages here. Returns
    an empty list when no workspace-scope bundle has been authored yet
    (D5 ships the first sample bundle).
    """
    from app.services.operational_model_library_sync import load_library_snapshot

    _, specs, _ = await load_library_snapshot()
    return {
        "operational_models": [
            {
                "slug": s.slug,
                "name": s.name,
                "version": s.version,
                "description": s.description,
                "tags": (s.manifest.get("package") or {}).get("tags") or [],
            }
            for s in specs
            if (s.manifest or {}).get("scope") == "workspace"
        ]
    }


@endpoint("/workspaces/{workspace_id}", methods=["GET"], auth=True, tags=["Workspaces"])
async def get_workspace(request: Request, workspace_id: str) -> Dict[str, Any]:
    """Return a single workspace the caller can read."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    ws, role = await _require_workspace_role(workspace_id, user_id, "guest")
    return {"workspace": await _export_workspace(ws, role, user_id)}


@endpoint("/workspaces", methods=["POST"], auth=True, tags=["Workspaces"])
async def create_workspace(
    request: Request,
    name: str,
    description: Optional[str] = None,
    accent_color: Optional[str] = None,
    avatar_url: Optional[str] = None,
    workspace_type: Optional[str] = None,
    operational_model_slug: Optional[str] = None,
    operational_model_slugs: Optional[List[str]] = None,
    library_operational_model_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Create a Workspace.

    Two surfaces exist:

      - ``workspace_type="collaborative"`` (default) — collaborative kind
        (stored ``kind="organization"``); members via ``IS_MEMBER_OF``;
        invitations + storage quota meaningful. ``"company"`` / ``"organization"``
        are accepted as legacy workspace_type aliases.
      - ``workspace_type="personal"`` — ``kind="personal"``; single-user
        workspace. The caller may own multiple personals (the per-user
        auto-provisioned one is created at signup; additional ones can be
        created via this endpoint).

    When ``operational_model_slug`` (single) or ``operational_model_slugs`` (list) is supplied,
    after the bare workspace is created the strict-init service
    (``operational_model_workspace_init``) provisions all apps declared by each
    scope=workspace bundle, in order. Validation / mid-write failures roll the
    workspace itself back; an "already provisioned" conflict keeps the
    workspace (clean state) and surfaces 400. Personal workspaces may be seeded
    too — operational models apply to any workspace kind.
    """
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    user = await get_user_node(user_id)
    if not user:
        raise InsufficientPermissionsError(message="User profile not found")
    safe_name = non_empty_after_strip(name, "name")
    if len(safe_name) > 120:
        raise BadRequestError(message="name must be 120 characters or fewer")
    name_fold = compute_fold(safe_name)
    safe_accent = validate_hex_color(accent_color, allow_empty=True)
    safe_type = _validate_workspace_type(workspace_type)
    ws_kind = _kind_for_workspace_type(safe_type)
    if ws_kind != "personal":
        from app.runtime.composition import require_capability

        require_capability("collaboration")
    await _assert_workspace_name_unique_for_user(user_id, name_fold, safe_name)
    now = utc_now_iso()
    ws = await Workspace.create(
        kind=ws_kind,
        workspace_type=safe_type,
        name=safe_name,
        name_fold=name_fold,
        description=description or "",
        accent_color=safe_accent,
        avatar_url=(avatar_url or "").strip(),
        created_at=now,
        updated_at=now,
    )
    await user.connect(
        ws,
        edge=IS_MEMBER_OF,
        role="owner",
        joined_at=now,
        can_create_apps=True,
        can_create_tracks=True,
    )
    await catalog_workspace(ws)

    # Optional strict-init from a scope=workspace bundle (Phase D4). When
    # validation or mid-write fails we roll the workspace back so the
    # caller doesn't end up with an empty, half-provisioned organization
    # tied to their account. A "conflict" outcome only fires when the
    # workspace already records the same bundle in ``applied_profiles`` —
    # impossible for a freshly-created workspace, but we surface it as a
    # 400 without rollback in case the service is reused.
    # Collect the bundle(s) to provision: the new multi-select ``operational_model_slugs``
    # plus the legacy single ``operational_model_slug``, de-duplicated in stable order.
    slugs_to_init: List[str] = []
    for s in [*(operational_model_slugs or []), operational_model_slug]:
        s = (s or "").strip()
        if s and s not in slugs_to_init:
            slugs_to_init.append(s)

    if slugs_to_init:
        from app.services.operational_model_workspace_init import (
            WorkspaceInitConflict,
            WorkspaceInitFailed,
            WorkspaceInitValidationError,
            init_workspace_from_profile,
        )

        for slug in slugs_to_init:
            try:
                await init_workspace_from_profile(
                    workspace=ws, operational_model_slug=slug, actor_id=user_id
                )
            except WorkspaceInitValidationError as exc:
                msg = str(exc)
                await ws.delete()
                if "not found" in msg:
                    raise ResourceNotFoundError(message=msg) from exc
                raise BadRequestError(message=msg) from exc
            except WorkspaceInitConflict as exc:
                await ws.delete()
                raise BadRequestError(message=str(exc)) from exc
            except WorkspaceInitFailed as exc:
                await ws.delete()
                raise BadRequestError(message=f"workspace init failed: {exc}") from exc

    # Optional app-scope library packages (the create-wizard's "Add apps" step
    # offers the same app bundles as the Manage Apps dialog). Each selected
    # package is installed as an App in the new workspace via the shared
    # batch-install service. Mid-write failure rolls the workspace back.
    cp_ids: List[str] = []
    for cp_id in library_operational_model_ids or []:
        cp_id = (cp_id or "").strip()
        if cp_id and cp_id not in cp_ids:
            cp_ids.append(cp_id)

    provisioning: Optional[Dict[str, Any]] = None
    if cp_ids:
        from app.services.app_batch_install import batch_install

        # Streamlined provisioning via the SHARED install service:
        #  - ``resolve_dependencies`` auto-pulls each bundle's hard app deps so
        #    the user need not hand-pick prerequisites;
        #  - ``use_default_settings`` activates apps immediately with their
        #    settings_schema defaults instead of pausing at awaiting_settings.
        # (The Manage Apps dialog reuses the same service, opting into dep
        # resolution only — it keeps its per-app settings-finalize step.)
        try:
            result = await batch_install(
                workspace_id=ws.id,
                items=[{"library_cp_id": cp_id} for cp_id in cp_ids],
                actor_id=user.id,
                resolve_dependencies=True,
                use_default_settings=True,
            )
        except Exception as exc:  # noqa: BLE001 — preflight failure → roll back
            # Pre-flight errors (unknown bundle, circular dep) raise before any
            # write, so nothing is installed — drop the bare workspace too.
            await ws.delete()
            raise BadRequestError(message=f"app provisioning failed: {exc}") from exc

        # Per-bundle outcomes don't raise: the workspace + whatever installed is
        # kept, and the caller surfaces a summary. ``awaiting_settings`` apps are
        # installed-but-paused; ``failed`` are e.g. a required setting with no
        # default.
        installed_rows = result.get("installed") or []
        provisioning = WorkspaceProvisioningSummary.model_validate(
            {
                "installed": sum(
                    1 for r in installed_rows if (r.get("status") or "") == "active"
                ),
                "awaiting_settings": sum(
                    1
                    for r in installed_rows
                    if (r.get("status") or "") == "awaiting_settings"
                ),
                "skipped": len(result.get("skipped") or []),
                "failed": len(result.get("failed") or []),
                "auto_dependencies": int(result.get("auto_dependencies") or 0),
                "failures": [
                    {
                        "library_cp_id": str(row.get("library_cp_id") or ""),
                        "name": str(row.get("name") or "App"),
                        "error_code": str(row.get("error_code") or "install_failed"),
                    }
                    for row in result.get("failed") or []
                ],
            }
        ).model_dump()

    await emit_change_event(
        actor_kind="human",
        actor_id=user_id,
        action="workspace.create",
        resource_type="Workspace",
        resource_id=ws.id,
        before=None,
        after=await _export_workspace(ws, "owner", user_id),
        scope=f"user:{user_id}",
    )
    response: Dict[str, Any] = {
        "workspace": await _export_workspace(ws, "owner", user_id),
        "message": "Workspace created",
    }
    if provisioning is not None:
        response["provisioning"] = provisioning
    return response


@endpoint(
    "/workspaces/{workspace_id}/resident-assignment-settings",
    methods=["GET"],
    auth=True,
    tags=["Workspaces"],
)
async def read_resident_assignment_settings(
    request: Request, workspace_id: str
) -> ResidentAssignmentSettings:
    """Read the workspace's resident assignment opt-in."""
    from app.services.resident_assignment import get_resident_assignment_settings

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    return await get_resident_assignment_settings(
        user_id=user_id, workspace_id=workspace_id
    )


@endpoint(
    "/workspaces/{workspace_id}/resident-assignment-settings",
    methods=["PUT"],
    auth=True,
    tags=["Workspaces"],
)
async def update_resident_assignment_settings(
    request: Request, workspace_id: str
) -> ResidentAssignmentSettings:
    """Enable or disable workspace resident assignment intake."""
    from pydantic import ValidationError

    from app.services.resident_assignment import set_resident_assignment_settings

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    try:
        settings = ResidentAssignmentSettings.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        raise BadRequestError(message="Invalid resident assignment request") from exc
    return await set_resident_assignment_settings(
        user_id=user_id, workspace_id=workspace_id, settings=settings
    )


@endpoint(
    "/workspaces/{workspace_id}", methods=["PATCH"], auth=True, tags=["Workspaces"]
)
async def update_workspace(
    request: Request,
    workspace_id: str,
    name: Optional[str] = None,
    description: Optional[str] = None,
    accent_color: Optional[str] = None,
    avatar_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Update workspace name, description, accent, or avatar (owner or admin)."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    ws, role = await _require_workspace_role(workspace_id, user_id, "admin")
    prior = await _export_workspace(ws, role, user_id)
    if name is not None:
        safe_name = non_empty_after_strip(name, "name")
        if len(safe_name) > 120:
            raise BadRequestError(message="name must be 120 characters or fewer")
        new_fold = compute_fold(safe_name)
        if new_fold != (getattr(ws, "name_fold", "") or ""):
            await _assert_workspace_name_unique_for_user(
                user_id, new_fold, safe_name, exclude_id=ws.id
            )
        ws.name = safe_name
        ws.name_fold = new_fold
    if description is not None:
        ws.description = description
    if accent_color is not None:
        ws.accent_color = validate_hex_color(accent_color, allow_empty=True)
    if avatar_url is not None:
        ws.avatar_url = avatar_url.strip()
    ws.updated_at = utc_now_iso()
    await ws.save()
    await emit_change_event(
        actor_kind="human",
        actor_id=user_id,
        action="workspace.update",
        resource_type="Workspace",
        resource_id=ws.id,
        before=prior,
        after=await _export_workspace(ws, role, user_id),
        scope=f"user:{user_id}",
    )
    return {
        "workspace": await _export_workspace(ws, role, user_id),
        "message": "Updated",
    }


@endpoint(
    "/workspaces/{workspace_id}", methods=["DELETE"], auth=True, tags=["Workspaces"]
)
async def delete_workspace(request: Request, workspace_id: str) -> Dict[str, Any]:
    """Delete a workspace the caller owns.

    Organization-kind workspaces may always be deleted by the owner.
    Personal-kind workspaces may be deleted only when the caller still
    owns at least one other personal workspace afterward (every user
    must retain at least one personal workspace).
    """
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    ws = await Workspace.get(workspace_id)
    if not ws:
        raise ResourceNotFoundError(message="Workspace not found")
    if not await is_workspace_owner(user_id, workspace_id):
        raise InsufficientPermissionsError(message="Only the owner can delete")
    owned_personal = await count_owned_personal_workspaces(user_id)
    if owned_personal < 1:
        raise BadRequestError(
            message="No personal workspace found; cannot delete workspace"
        )
    if ws.kind == "personal" and owned_personal <= 1:
        raise BadRequestError(message="You must keep at least one personal workspace")
    raw_cascade = request.query_params.get("cascade_delete", "")
    cascade = str(raw_cascade).strip().lower() in ("1", "true", "yes")
    prior = await _export_workspace(ws, "owner")
    from app.services.workspace_lifecycle import delete_workspace_cascade

    unlinked_spaces, unlinked_tracks, deleted_spaces, deleted_tracks = (
        await delete_workspace_cascade(ws, cascade=cascade, actor_id=user_id)
    )
    await emit_change_event(
        actor_kind="human",
        actor_id=user_id,
        action="workspace.delete",
        resource_type="Workspace",
        resource_id=workspace_id,
        before=prior,
        after=None,
        scope=f"user:{user_id}",
    )
    return {
        "message": "Workspace deleted",
        "deleted_workspace_id": workspace_id,
        "unlinked_spaces": unlinked_spaces,
        "unlinked_tracks": unlinked_tracks,
        "deleted_spaces": deleted_spaces,
        "deleted_tracks": deleted_tracks,
    }


# ── Contained resources ─────────────────────────────────────────────────────


@endpoint(
    "/workspaces/{workspace_id}/apps",
    methods=["GET"],
    auth=True,
    tags=["Workspaces"],
)
async def list_workspace_spaces(request: Request, workspace_id: str) -> Dict[str, Any]:
    """List Apps contained in this workspace.

    Filters per-App through ``permissions.resolve_role`` so members
    only see Apps they have an effective role on. Without this filter
    Mission Control's RECENT APPS leaks metadata for private Apps a
    member has never been added to.
    """
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    await _require_workspace_role(workspace_id, user_id, "guest")
    from app.services.permissions import get_user_accessible_apps

    out: list[Dict[str, Any]] = []
    for sp in await get_user_accessible_apps(user_id):
        if (getattr(sp, "workspace_id", "") or "") != workspace_id:
            continue
        out.append(await export_node(sp))
    return {"apps": out, "total": len(out), "workspace_id": workspace_id}


@endpoint(
    "/workspaces/{workspace_id}/tracks",
    methods=["GET"],
    auth=True,
    tags=["Workspaces"],
)
async def list_workspace_tracks(request: Request, workspace_id: str) -> Dict[str, Any]:
    """List standalone Tracks contained in this workspace.

    Per-track access is enforced via ``permissions.resolve_role`` —
    members see only the tracks they have an effective role on (owner,
    editor, commenter, viewer). Private tracks the caller has no
    collaborator grant on are filtered out, matching the contract that
    ``/api/tracks`` already enforces. Mission Control's per-workspace
    track aggregation reads this endpoint, so a missing filter was
    over-reporting TOTAL TRACKS and leaking track metadata (title,
    purpose, owner_id, etc.) to non-collaborators.

    Each surviving row carries ``entry_count`` so the Mission Control
    "TRACKS IN MOTION" rows show real counts instead of "0 entries".
    """
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    await _require_workspace_role(workspace_id, user_id, "guest")

    # Lazy import — top-level would trigger a circular via app.api.utils
    # back through app.api.__init__'s endpoint registration sweep.
    from app.services.entry_context import (
        attach_anchor_source_to_track_data,
        attach_parent_app_to_track_data,
    )
    from app.services.permissions import (
        count_user_accessible_entries_for_tracks,
        get_user_accessible_tracks,
    )

    tracks = [
        tr
        for tr in await get_user_accessible_tracks(user_id)
        if (getattr(tr, "workspace_id", "") or "") == workspace_id
    ]
    from app.services.workspace_features import retained_inputs

    omit = await retained_inputs(workspace_id, user_id)
    tracks = [tr for tr in tracks if tr.id not in omit]
    # One shared count for every Track (the same counter the App and Tracks
    # lists use) instead of a separate count per Track, which was 81% of a
    # 22 s request on a 313-Track workspace.
    counts = await count_user_accessible_entries_for_tracks(user_id, tracks)
    gate = asyncio.Semaphore(8)

    async def _row(tr: Any) -> Dict[str, Any]:
        async with gate:
            row = await export_node(tr)
            row["entry_count"] = counts.get(tr.id, 0)
            await attach_parent_app_to_track_data(row, tr)
            await attach_anchor_source_to_track_data(row, tr)
            return row

    out = list(await asyncio.gather(*(_row(tr) for tr in tracks)))
    return {"tracks": out, "total": len(out), "workspace_id": workspace_id}


# ── Members (org-kind only) ─────────────────────────────────────────────────


@endpoint(
    "/workspaces/{workspace_id}/members",
    methods=["GET"],
    auth=True,
    tags=["Workspaces"],
)
async def list_workspace_members(request: Request, workspace_id: str) -> Dict[str, Any]:
    """List members of this workspace with their roles and creation rights."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    ws, role = await _require_workspace_role(workspace_id, user_id, "admin")
    members: List[Dict[str, Any]] = []
    member_nodes, _next = await ws.nodes_page(
        edge=["IS_MEMBER_OF"],
        direction="in",
        node=["User"],
        limit=2000,
    )
    emails = await roster_account_emails(member_nodes)
    for u in member_nodes:
        # Never full-export User in a list every member can read. A raw export
        # carries `preferences` — which holds the email-verification OTP slot
        # ({hash, expires_at, attempts}) and, historically, `reset_token` — plus
        # `notification_preferences` (phone_e164), `email_verified`,
        # `onboarded_at` and `active_workspace_id`. Anyone with `guest` on the
        # workspace could read all of it for every other member.
        data = await public_user_view(u)
        # `user_id` is deliberately restored on top of the allowlist. It is the
        # AuthUser principal id — an opaque identifier of the same class as
        # `id`, not a secret — and the members page needs it: it resolves "which
        # of these is me" via `isSamePrincipal(me, m.user_id || m.id)` and keys
        # rows by it. Dropping it silently breaks self-identification rather
        # than erroring, so it is added back explicitly instead of widening
        # PUBLIC_USER_FIELDS for every other caller of the view.
        if getattr(u, "user_id", None):
            data["user_id"] = u.user_id
        # The route is admin-only and the members page identifies people by
        # email, so it is added here too, never to the shared public view.
        if u.user_id in emails:
            data["email"] = emails[u.user_id]
        row = await read_member_facts(u, ws.id)
        if row is None:
            from app.exceptions import AuthorizationUnavailableError

            raise AuthorizationUnavailableError()
        data["role"] = relationship_literal(
            row, "role", {"owner", "admin", "member", "guest"}
        )
        data["can_create_apps"] = relationship_flag(row, "can_create_apps")
        data["can_create_tracks"] = relationship_flag(row, "can_create_tracks")
        members.append(data)
    return {"members": members, "total": len(members), "workspace_id": ws.id}


@endpoint(
    "/workspaces/{workspace_id}/members/provision",
    methods=["POST"],
    auth=True,
    tags=["Workspaces"],
)
async def provision_workspace_member_route(
    request: Request, workspace_id: str
) -> Dict[str, Any]:
    """Create or reuse a login account and add them as a workspace member."""
    from app.schemas.api.workspaces_hire import ProvisionWorkspaceMemberRequest
    from app.services.member_provision import provision_workspace_member
    from app.services.workspace_kind import is_collaborative_kind

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    ws, _ = await _require_workspace_role(workspace_id, user_id, "admin")
    if not is_collaborative_kind(ws.kind):
        raise BadRequestError(message="Personal workspaces have no members to manage")

    if request.query_params:
        raise BadRequestError(message="Provisioning accepts JSON fields only")
    if request.headers.get("X-Integral-Scope") is not None:
        from app.services.request_scope import resolve_workspace_id_from_request

        if await resolve_workspace_id_from_request(request, user_id) != workspace_id:
            raise BadRequestError(message="Workspace scope does not match target")
    try:
        body = ProvisionWorkspaceMemberRequest.model_validate(await request.json())
    except (ValidationError, ValueError) as exc:
        raise BadRequestError(message="Invalid provisioning request") from exc

    return await provision_workspace_member(
        workspace=ws,
        email=str(body.email),
        display_name=body.display_name,
        role=body.role,
        send_credentials=body.send_credentials,
        welcome_message=body.welcome_message,
        credentials_email=(
            str(body.credentials_email) if body.credentials_email else None
        ),
        personal_email=str(body.personal_email) if body.personal_email else None,
        mailbox_verification_proof_id=(
            str(body.mailbox_verification_proof_id)
            if body.mailbox_verification_proof_id
            else None
        ),
        mailbox_subject_entry_id=(
            str(body.mailbox_subject_entry_id)
            if body.mailbox_subject_entry_id
            else None
        ),
        mailbox_verification_purpose=(
            str(body.mailbox_verification_purpose)
            if body.mailbox_verification_purpose
            else None
        ),
        actor_id=user_id,
    )


@endpoint(
    "/workspaces/{workspace_id}/members/{member_user_id}/activation-delivery",
    methods=["GET"],
    auth=True,
    tags=["Workspaces"],
)
async def get_member_activation_delivery_status(
    request: Request, workspace_id: str, member_user_id: str
) -> Dict[str, Any]:
    """Safe activation delivery snapshot for workspace account management."""
    from app.schemas.api.credentials_delivery import ActivationDeliveryStatusResponse
    from app.services.credential_delivery import activation_delivery_public_status
    from app.services.permissions import get_user_node
    from app.services.workspace_kind import is_collaborative_kind
    from app.services.workspace_permissions import read_member_facts

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    ws, _ = await _require_workspace_role(workspace_id, user_id, "admin")
    if not is_collaborative_kind(ws.kind):
        raise BadRequestError(message="Personal workspaces have no members to manage")
    member = await get_user_node(member_user_id)
    if member is None or await read_member_facts(member, workspace_id) is None:
        raise InsufficientPermissionsError(
            message="Member unavailable in this workspace"
        )
    payload = activation_delivery_public_status(member, workspace_id=workspace_id)
    return ActivationDeliveryStatusResponse.model_validate(payload).model_dump()


@endpoint(
    "/workspaces/{workspace_id}/members/{member_user_id}/activation-delivery/retry",
    methods=["POST"],
    auth=True,
    tags=["Workspaces"],
)
async def retry_member_activation_delivery(
    request: Request, workspace_id: str, member_user_id: str
) -> Dict[str, Any]:
    """Retry pending verified-mailbox activation mail for an existing member."""
    from pydantic import ValidationError

    from app.schemas.api.credentials_delivery import (
        ActivationDeliveryStatusResponse,
        RetryActivationDeliveryRequest,
    )
    from app.services.credential_delivery import (
        retry_verified_mailbox_activation_delivery,
    )
    from app.services.workspace_kind import is_collaborative_kind

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    ws, _ = await _require_workspace_role(workspace_id, user_id, "admin")
    if not is_collaborative_kind(ws.kind):
        raise BadRequestError(message="Personal workspaces have no members to manage")
    if request.query_params:
        raise BadRequestError(message="Activation retry accepts JSON fields only")
    try:
        body = RetryActivationDeliveryRequest.model_validate(await request.json())
    except ValidationError as exc:
        raise BadRequestError(message="Invalid activation retry request") from exc
    try:
        payload = await retry_verified_mailbox_activation_delivery(
            workspace_id=workspace_id,
            member_user_id=member_user_id,
            actor_user_id=user_id,
            intent_id=body.intent_id,
        )
    except ValueError as exc:
        raise BadRequestError(message=str(exc)) from exc
    safe_fields = set(ActivationDeliveryStatusResponse.model_fields)
    merged = ActivationDeliveryStatusResponse.model_validate(
        {k: payload[k] for k in safe_fields if k in payload}
    ).model_dump()
    if payload.get("activation_emailed") is not None:
        merged["activation_emailed"] = bool(payload.get("activation_emailed"))
    if payload.get("delivery_retryable") is not None:
        merged["delivery_retryable"] = bool(payload.get("delivery_retryable"))
    return merged


@endpoint(
    "/workspaces/{workspace_id}/members",
    methods=["POST"],
    auth=True,
    tags=["Workspaces"],
)
async def add_workspace_member(
    request: Request,
    workspace_id: str,
    member_user_id: Optional[str] = None,
    role: str = "member",
    can_create_apps: bool = False,
    can_create_tracks: bool = False,
) -> Dict[str, Any]:
    """Add a user as a member of an organization-kind workspace."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    from app.services.workspace_membership import add_member

    await _validate_raw_member_rights(request)
    if not member_user_id:
        raise BadRequestError(message="member_user_id is required")
    return await add_member(
        actor_id=user_id,
        workspace_id=workspace_id,
        member_id=member_user_id,
        role=role,
        can_create_apps=can_create_apps,
        can_create_tracks=can_create_tracks,
    )


@endpoint(
    "/workspaces/{workspace_id}/members/{member_user_id}",
    methods=["PATCH"],
    auth=True,
    tags=["Workspaces"],
)
async def patch_workspace_member(
    request: Request,
    workspace_id: str,
    member_user_id: str,
    role: Optional[str] = None,
    can_create_apps: Optional[bool] = None,
    can_create_tracks: Optional[bool] = None,
) -> Dict[str, Any]:
    """Update a member's role or creation flags. Owner or workspace admin."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    from app.services.workspace_membership import update_member

    await _validate_raw_member_rights(request)
    return await update_member(
        actor_id=user_id,
        workspace_id=workspace_id,
        member_id=member_user_id,
        role=role,
        can_create_apps=can_create_apps,
        can_create_tracks=can_create_tracks,
    )


@endpoint(
    "/workspaces/{workspace_id}/members/{member_user_id}",
    methods=["DELETE"],
    auth=True,
    tags=["Workspaces"],
)
async def remove_workspace_member(
    request: Request,
    workspace_id: str,
    member_user_id: str,
) -> Dict[str, Any]:
    """Remove a member from the workspace. Owner or workspace admin."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    from app.services.workspace_membership import remove_member

    return await remove_member(
        actor_id=user_id, workspace_id=workspace_id, member_id=member_user_id
    )


@endpoint(
    "/workspaces/{workspace_id}/membership",
    methods=["DELETE"],
    auth=True,
    tags=["Workspaces"],
)
async def leave_workspace(request: Request, workspace_id: str) -> Dict[str, Any]:
    """Remove the caller's membership without deleting the workspace.

    Unlike the administrative member-removal route, this also supports a
    guest who was added to a personal workspace to receive a resource share.
    Owners must transfer ownership or delete the workspace instead.
    """
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    from app.services.workspace_membership import remove_member

    return await remove_member(
        actor_id=user_id, workspace_id=workspace_id, member_id=user_id, leave=True
    )


@endpoint(
    "/workspaces/{workspace_id}/storage-usage",
    methods=["GET"],
    auth=True,
    tags=["Workspaces"],
)
async def get_workspace_storage_usage(
    request: Request, workspace_id: str
) -> Dict[str, Any]:
    """Return the workspace's attachment storage usage snapshot."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    await _require_workspace_role(workspace_id, user_id, "guest")
    from app.services.workspace_storage_usage import get_usage

    usage = await get_usage(workspace_id)
    if usage is None:
        raise ResourceNotFoundError(message="Workspace not found")
    return {"usage": usage.to_dict()}


@endpoint(
    "/workspaces/{workspace_id}/storage-usage/recalculate",
    methods=["POST"],
    auth=True,
    tags=["Workspaces"],
)
async def recalculate_workspace_storage_usage(
    request: Request, workspace_id: str
) -> Dict[str, Any]:
    """Re-sum the workspace's attachment bytes from the graph. Owner only."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    if not await is_workspace_owner(user_id, workspace_id):
        raise InsufficientPermissionsError(
            message="Only the workspace owner can recalculate storage usage."
        )
    from app.services.workspace_storage_usage import recalculate_for_workspace

    usage = await recalculate_for_workspace(workspace_id)
    return {"usage": usage.to_dict(), "message": "Storage usage recalculated"}


# ────────────────────────────────────────────────────────────────────────
# Workspace avatar pipeline (Phase 9 extension — workspaces as logos)
#
# Mirrors the User avatar pipeline in ``app/api/users.py`` — same Pillow
# resize service (``services/avatar_resize``), same 32/64/128/256 variant
# set, same ``HAS_ATTACHMENT(role="avatar", size=N)`` associative-edge
# pattern, same A4 ``AVATAR_MAX_UPLOAD_BYTES`` cap enforced BEFORE Pillow
# runs. Differs only in:
#
# 1. Permission gate — caller must be the workspace owner OR hold the
#    ``IS_MEMBER_OF{role:admin}`` membership edge (workspace admins are
#    co-equal with the owner for org-level config like the logo).
# 2. ``ws.avatar_url`` is set to a stable ``/api/workspaces/{id}/avatar?
#    size=128&v={updated_at}`` URL after upload so existing consumers
#    (``WorkspaceSwitcher``, ``MissionControlPage`` workspace tiles)
#    continue to read ``ws.avatar_url`` without code changes — the
#    workspace-attachment-served URL transparently replaces a previously
#    pasted free-form URL.
# 3. ChangeEvent action is ``workspace.update`` (existing Literal — no
#    new ChangeEventAction member; D-05 single-emission preserved).
# ────────────────────────────────────────────────────────────────────────


async def _persist_workspace_avatar_variant(
    *,
    workspace: Workspace,
    size_n: int,
    png_bytes: bytes,
    actor_user_id: str,
) -> Attachment:
    """Persist one resized PNG variant + connect via HAS_ATTACHMENT edge."""
    filename = f"workspace-avatar-{workspace.id}-{size_n}.png"
    attachment = await Attachment.create(
        filename=filename,
        mime_type="image/png",
        size=len(png_bytes),
        storage_key="",
        source_type="file",
        external_url="",
        uploaded_by=actor_user_id,
        content_hash="",
        scan_status="skipped",
        metadata_status="complete",
        metadata={"role": "avatar", "size": size_n},
        created_at=utc_now_iso(),
    )
    storage = get_attachment_storage_service()
    try:
        result = await storage.save_attachment(
            entry_id=workspace.id,
            attachment_id=attachment.id,
            filename=filename,
            content=png_bytes,
            metadata={
                "owner_workspace_id": workspace.id,
                "attachment_id": attachment.id,
                "uploaded_by": actor_user_id,
                "role": "avatar",
                "size": str(size_n),
            },
        )
    except Exception:
        await attachment.delete()
        raise
    attachment.storage_key = str(result.get("path") or "")
    await attachment.save()

    await workspace.connect(
        attachment,
        edge=HAS_ATTACHMENT,
        attached_at=utc_now_iso(),
        attached_by=actor_user_id,
        role="avatar",
        size=size_n,
    )
    return attachment


async def _find_workspace_avatar_variant(
    workspace: Workspace, size: int
) -> Optional[Attachment]:
    """Return the workspace's avatar Attachment matching the requested size."""
    atts = await workspace.nodes(
        edge=[HAS_ATTACHMENT], direction="out", node=["Attachment"]
    )
    if not atts:
        return None
    ctx = await workspace.get_context()
    for att in atts:
        edges = await ctx.find_edges_between(
            workspace.id, att.id, edge_class=HAS_ATTACHMENT
        )
        for e in edges:
            if (
                getattr(e, "role", None) == "avatar"
                and getattr(e, "size", None) == size
            ):
                return att  # type: ignore[return-value]
    return None


def _avatar_url_for_workspace(workspace: Workspace) -> str:
    """Build the stable served-URL for the canonical (128-px) variant.

    Cache-busts via ``v=<updated_at>`` so consumers keyed on
    ``ws.avatar_url`` invalidate browser-side image cache on each upload.
    """
    return (
        f"/api/workspaces/{workspace.id}/avatar?size=128"
        f"&v={(workspace.updated_at or '').replace(':', '_')}"
    )


@endpoint(
    "/workspaces/{workspace_id}/avatar",
    methods=["POST"],
    auth=True,
    tags=["Workspaces"],
)
async def upload_workspace_avatar(
    request: Request,
    workspace_id: str,
) -> Dict[str, Any]:
    """Upload + resize a workspace logo (PNG/JPEG/WebP → 32/64/128/256 PNG).

    Permission: caller must be the workspace owner OR hold an
    ``IS_MEMBER_OF{role:admin}`` edge. Personal-kind workspaces allow
    only the owner. Emits ONE ``workspace.update`` ChangeEvent per
    successful upload (D-05 single-emission invariant).
    """
    caller_id = resolve_principal_id(request)
    if not caller_id:
        raise MissingAuthenticationError(message="Authentication required")

    workspace = await Workspace.get(workspace_id)
    if not workspace:
        raise ResourceNotFoundError(message="Workspace not found")

    # Permission gate — owner OR admin member.
    caller_user = await get_user_node(caller_id)
    is_owner = caller_user is not None and await is_workspace_owner(
        caller_id, workspace_id
    )
    is_admin = False
    if not is_owner and caller_user is not None:
        from app.services.workspace_permissions import _read_member_edge_role

        role = await _read_member_edge_role(caller_user, workspace_id)
        is_admin = (role or "").lower() == "admin"
    if not (is_owner or is_admin):
        raise InsufficientPermissionsError(
            message="Only the workspace owner or an admin can change the avatar"
        )

    # A4 hard cap BEFORE Pillow.
    files = await _read_multipart_files(request, "file")
    if not files:
        raise ValidationError(message="file field missing")
    upload = files[0]
    content = await upload.read()
    if len(content) > settings.AVATAR_MAX_UPLOAD_BYTES:
        raise FileTooLargeError(
            message=(
                f"Avatar exceeds {settings.AVATAR_MAX_UPLOAD_BYTES} bytes "
                f"(received {len(content)})"
            )
        )
    if upload.content_type not in settings.AVATAR_ALLOWED_MIMES:
        raise ValidationError(
            message=(
                f"Avatar MIME must be one of {settings.AVATAR_ALLOWED_MIMES}; "
                f"received {upload.content_type!r}"
            )
        )

    try:
        variants_bytes = resize_avatar(content, sizes=settings.AVATAR_SIZES)
    except AvatarValidationError as exc:
        raise ValidationError(message=str(exc)) from exc

    previous_attachment_id = workspace.avatar_attachment_id
    previous_avatar_url = workspace.avatar_url
    variants_meta: List[AvatarVariant] = []
    for size_n, png_bytes in variants_bytes.items():
        att = await _persist_workspace_avatar_variant(
            workspace=workspace,
            size_n=size_n,
            png_bytes=png_bytes,
            actor_user_id=caller_id,
        )
        variants_meta.append(AvatarVariant(size=size_n, attachment_id=att.id))

    canonical = next(v for v in variants_meta if v.size == 128)
    workspace.avatar_attachment_id = canonical.attachment_id
    workspace.updated_at = utc_now_iso()
    # Overwrite avatar_url with the served-attachment URL so existing
    # consumers continue to render the workspace logo without code change.
    workspace.avatar_url = _avatar_url_for_workspace(workspace)
    await workspace.save()

    await emit_change_event(
        actor_kind="human",
        actor_id=caller_id,
        action="workspace.update",
        resource_type="Workspace",
        resource_id=workspace.id,
        before={
            "avatar_attachment_id": previous_attachment_id,
            "avatar_url": previous_avatar_url,
        },
        after={
            "avatar_attachment_id": canonical.attachment_id,
            "avatar_url": workspace.avatar_url,
        },
        scope=f"workspace:{workspace.id}",
        details={
            "avatar_attachment_id": canonical.attachment_id,
            "previous_avatar_attachment_id": previous_attachment_id,
        },
    )

    return AvatarUploadResponse(
        avatar_attachment_id=canonical.attachment_id,
        variants=variants_meta,
        updated_at=workspace.updated_at or "",
    ).model_dump()


@endpoint(
    "/workspaces/{workspace_id}/avatar",
    methods=["GET"],
    auth=True,
    tags=["Workspaces"],
)
async def get_workspace_avatar(
    request: Request,
    workspace_id: str,
) -> Response:
    """Stream a workspace's avatar variant as ``image/png``.

    Public to every authenticated user with access to the workspace —
    avatars are non-sensitive identity surfaces, mirroring the User
    avatar policy. Missing variant (workspace never uploaded a logo)
    returns 404 so frontends fall back to the colored-initials Avatar
    primitive.
    """
    caller_id = resolve_principal_id(request)
    if not caller_id:
        raise MissingAuthenticationError(message="Authentication required")
    raw_size = request.query_params.get("size", "128")
    try:
        size = int(raw_size)
    except (TypeError, ValueError):
        raise ValidationError(message=f"size must be an integer; got {raw_size!r}")
    if size not in settings.AVATAR_SIZES:
        raise ValidationError(
            message=f"size must be one of {settings.AVATAR_SIZES}; got {size}"
        )
    workspace = await Workspace.get(workspace_id)
    if not workspace or not workspace.avatar_attachment_id:
        raise ResourceNotFoundError(message="Avatar not found")

    # Workspace access gate — caller must be able to read the workspace.
    if await can_access_workspace(caller_id, workspace_id) == "none":
        raise InsufficientPermissionsError(message="Access denied")

    variant = await _find_workspace_avatar_variant(workspace, size)
    if not variant:
        raise ResourceNotFoundError(message=f"size={size} variant not found")
    storage = get_attachment_storage_service()
    png_bytes = await storage.read_attachment(variant.storage_key)
    if png_bytes is None:
        raise ResourceNotFoundError(message=f"size={size} variant bytes missing")
    return Response(content=png_bytes, media_type="image/png")


@endpoint(
    "/workspaces/{workspace_id}/apps/order",
    methods=["PATCH"],
    auth=True,
    tags=["Workspaces"],
)
async def reorder_workspace_apps(
    request: Request,
    workspace_id: str,
    app_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Phase 36 — set the display order of Apps within a Workspace.

    Body shape::

        {"app_ids": ["n.WorkspaceApp.A", "n.WorkspaceApp.B", ...]}

    Updates each App's ``position`` field so subsequent
    ``GET /apps?X-Integral-Scope: ws:<id>`` returns them in this
    order. Apps in the workspace whose id is not in the list keep
    their existing position (and sort after the explicit set in the
    listing endpoint).

    The caller must have admin access to the workspace (or owner for
    personal-kind workspaces).
    """
    from app.models.nodes import App
    from app.services.change_event import emit_change_event

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    if app_ids is None:
        app_ids = []
    if not isinstance(app_ids, list):
        raise BadRequestError(message="app_ids must be a list")

    workspace = await Workspace.get(workspace_id)
    if not workspace:
        raise ResourceNotFoundError(message="Workspace not found")
    role = await can_access_workspace(user_id, workspace_id)
    if role not in ("owner", "admin"):
        raise InsufficientPermissionsError(
            message="Only workspace owner or admin can reorder apps",
        )

    updated: List[str] = []
    skipped: List[str] = []
    for idx, app_id in enumerate(app_ids):
        app_node = await App.get(app_id)
        if app_node is None:
            skipped.append(app_id)
            continue
        if (getattr(app_node, "workspace_id", "") or "") != workspace_id:
            skipped.append(app_id)
            continue
        app_node.position = idx
        await app_node.save()
        updated.append(app_id)

    await emit_change_event(
        actor_kind="human",
        actor_id=user_id,
        action="workspace.apps_reorder",
        resource_type="Workspace",
        resource_id=workspace_id,
        before=None,
        after={"app_ids": app_ids, "updated": updated, "skipped": skipped},
        scope=f"workspace:{workspace_id}",
    )

    return {
        "message": "Apps reordered",
        "workspace_id": workspace_id,
        "updated": updated,
        "skipped": skipped,
    }


@endpoint(
    "/workspaces/{workspace_id}/features/{feature_key}",
    methods=["GET"],
    auth=True,
    tags=["Workspaces"],
)
async def workspace_feature(
    request: Request, workspace_id: str, feature_key: str, edit: bool = False
) -> Response:
    """Return a freshly authorized projection or the administration surface."""
    from app.services.workspace_features import access

    user = resolve_principal_id(request)
    if not user:
        raise MissingAuthenticationError(message="Authentication required")
    return JSONResponse(
        await access(workspace_id, feature_key, user, edit),
        headers={"Cache-Control": "private, no-store"},
    )


@endpoint(
    "/workspaces/{workspace_id}/features/{feature_key}",
    methods=["PUT"],
    auth=True,
    tags=["Workspaces"],
)
async def save_workspace_feature(
    request: Request, workspace_id: str, feature_key: str
) -> Response:
    """Apply a typed workspace configuration to the installed capability."""
    from app.services.workspace_features import access

    user = resolve_principal_id(request)
    if not user:
        raise MissingAuthenticationError(message="Authentication required")
    try:
        data = await request.json()
        if type(data) is not dict or not data:
            raise ValueError("Expected a document")
    except ValueError as exc:
        raise BadRequestError(message="Invalid workspace settings") from exc
    return JSONResponse(
        await access(workspace_id, feature_key, user, True, data),
        headers={"Cache-Control": "private, no-store"},
    )
