"""Entry CRUD API endpoints (access governed by track/app permissions only)."""

import asyncio
import logging
from typing import Any, Dict, List, Optional

from fastapi import Request
from jvspatial.api import endpoint

from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    MissingAuthenticationError,
    ResourceConflictError,
    ResourceNotFoundError,
)
from app.api.utils import (
    attach_author_exports,
    export_node,
    export_nodes,
    public_user_view,
    resolve_principal_id,
)
from app.models.edges import (
    CONTAINS,
    WATCHES,
)
from app.models.nodes import Entry, EntryType, Track
from app.schemas.policy import Resource, Subject
from app.schemas.resident_assignment import (
    ResidentAssignmentPlacementView,
    ResidentAssignmentRequest,
    ResidentAssignmentResponse,
    ResidentAssignmentReviewDecision,
    ResidentAssignmentReviewRequest,
    ResidentAssignmentReviewView,
    ResidentAssignmentView,
)
from app.services import notification_router
from app.services.app_graph import ensure_track_attached_operational_model
from app.services.change_event import emit_change_event
from app.services.computed_fields import project_computed_values
from app.services.entry_comment_stats import (
    apply_prefetched_comment_count,
    attach_comment_count,
    prefetch_comment_counts,
)
from app.services.entry_context import (
    attach_backlinks,
    attach_track_and_space,
    prefetch_attachments_for_entries,
    prefetch_entry_tag_edges,
    prefetch_tags_for_entries,
    prefetch_tracks_and_spaces_for_entries,
)
from app.services.entry_listing import (
    fetch_accessible_entries_page,
    selected_entry_ids,
    tag_filter_clauses,
)
from app.services.mentions import link_mentions
from app.services.notification_paths import entry_path
from app.services.operational_model_derived_fields import (
    resolve_derived_fields_for_entry,
)
from app.services.perf_trace import perf_traced
from app.services.permissions import get_user_node
from app.services.policy_engine import evaluate as policy_evaluate
from app.services.request_scope import resolve_workspace_id_from_request
from app.services.retrieval import get_embedding_store, semantic_retrieval_available
from app.services.retrieval.embedding_model import embed_entry_text
from app.utils.time import utc_now_iso

logger = logging.getLogger(__name__)


def _fields_of(entry_type: EntryType) -> List[Dict[str, Any]]:
    schema = entry_type.form_schema or {}
    fields = schema.get("fields") if isinstance(schema, dict) else None
    return list(fields) if isinstance(fields, list) else []


def _project_computed(exported: Dict[str, Any], fields: List[Dict[str, Any]]) -> None:
    custom_fields = exported.get("custom_fields")
    exported["custom_fields"] = project_computed_values(
        custom_fields if isinstance(custom_fields, dict) else {},
        fields,
    )


async def _project_entry_computed(entry: Entry, exported: Dict[str, Any]) -> None:
    type_id = str(entry.type_id or "")
    if not type_id:
        return
    entry_type = await EntryType.get(type_id)
    if entry_type is None:
        return
    _project_computed(exported, _fields_of(entry_type))


# ---------------------------------------------------------------------------
# RET-02 — re-embed / soft-delete hooks.
#
# Wired immediately after every entry.create / entry.update / entry.delete
# ``emit_change_event`` call site (L371 / L547 / L600). Failure discipline
# mirrors ``policy_engine.evaluate``'s denial-emit path (L403-431): wrap in
# try/except Exception, log a WARNING, NEVER re-raise. A retrieval re-embed
# failure MUST NOT roll back the parent write — the embedding store is a
# projection of the graph, not a primary system-of-record.
#
# Tag-only mutations (``add_tag_to_entry`` / ``remove_tag_from_entry`` /
# ``add_reaction`` / ``remove_reaction``) DO NOT route here — embed input
# is ``title + body + string-valued custom_fields`` only (CONTEXT lock #4).
# ---------------------------------------------------------------------------


async def _dispatch_entry_mentions(
    *,
    entry: Entry,
    track: Track,
    text: str,
    actor_user_id: str,
    actor_user: Optional[Any],
    now: str,
) -> None:
    """Resolve + dispatch @mention notifications for an entry body / title.

    Best-effort — failures in resolution / MENTIONS edge write /
    notification dispatch are swallowed so the entry create / update
    parent path never rolls back on a mention-side failure. Mirrors
    the comment-side wiring in ``api/comments.py``.
    """
    actor_name = ""
    if actor_user:
        actor_name = (
            getattr(actor_user, "display_name", "")
            or getattr(actor_user, "email", "")
            or actor_user_id
        )
    mentioned_users = await link_mentions(
        Entry,
        entry.id,
        text or "",
        actor_id=actor_user_id,
        track_id=track.id,
        entry_id=entry.id,
        mentioned_at=now,
    )
    for mentioned in mentioned_users:
        try:
            await notification_router.dispatch(
                user_id=mentioned.user_id or mentioned.id,
                kind="mention",
                payload={
                    "entry_id": entry.id,
                    "entry_title": entry.title or "",
                    "actor_id": actor_user_id,
                    "actor_name": actor_name,
                    "snippet": (text or "")[:280],
                    "track_id": track.id,
                },
                actor_id=actor_user_id,
                actor_kind="human",
                # Idempotency key includes ``now`` so a follow-up update
                # that adds new mentions does not dedupe against the
                # original create — every dispatch is a new notification
                # (router-side dedupe is per-key, not per-(user,kind)).
                idempotency_key=f"entry_mention:{entry.id}:{mentioned.id}:{now}",
            )
        except Exception:
            pass


async def _reembed_entry(entry: Entry) -> None:
    """Best-effort re-embed of ``entry``. NEVER rolls back the parent write.

    Skips entirely when ``semantic_retrieval_available()`` is False (the
    graph-only / null-store path — Wave 2 of the SaaS-deployment plan).
    The early-return avoids loading the embedding model on a deployment
    that has no vector store to write to.
    """

    if not semantic_retrieval_available():
        return

    from app.services.retrieval.pgvector_driver import PgVectorEmbeddingStore

    if isinstance(get_embedding_store(), PgVectorEmbeddingStore):
        # Canonical commands persist durable work inside their transaction.
        # Never block this HTTP write on model loading or vector availability.
        return
    try:
        vector = await embed_entry_text(entry)
        await get_embedding_store().upsert(
            entry_id=entry.id,
            vector=vector,
            metadata={
                "track_id": entry.track_id or "",
                "type_id": entry.type_id or "",
            },
        )
    except Exception as exc:  # noqa: BLE001 — see module-level comment.
        logger.warning("retrieval re-embed failed (entry write succeeded): %s", exc)


async def _soft_delete_embedding(entry_id: str) -> None:
    """Best-effort soft-delete of the embedding row keyed on ``entry_id``.

    Routes to ``EmbeddingStore.soft_delete`` (I-RET-03 — entry deletes
    NEVER hard-delete the embedding row; soft-delete preserves audit-log
    + agent-memory recall). NEVER rolls back the parent write.
    """

    try:
        await get_embedding_store().soft_delete(entry_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "retrieval embedding soft-delete failed " "(entry delete succeeded): %s",
            exc,
        )


def _slugify_entry_type_key(value: str) -> str:
    import re as _re

    s = str(value or "").strip().lower()
    s = _re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


async def _materialize_entry_types_from_tier(track: Track) -> List[EntryType]:
    """Compat shim — prefer ``materialize_entry_types_from_tier`` in services."""
    from app.services.entry_type_service import materialize_entry_types_from_tier

    return await materialize_entry_types_from_tier(track)


async def _apply_view_entry_type_filter(
    view_node: Any, entries: List[Entry]
) -> List[Entry]:
    """Filter entries to those whose EntryType slug is in ``view.entry_type_keys``.

    No-op when the view is unconstrained (empty ``entry_type_keys``). Resolution
    walks each entry's IS_OF_TYPE edge once via a track-scoped EntryType cache.
    """
    track_id = getattr(view_node, "track_id", "") or ""
    if not track_id:
        return entries
    track = await Track.get(track_id)
    if track is None:
        return entries

    # Hydrate legacy Views that pre-date entry_type_keys from the manifest
    # the first time they're queried. Idempotent + no-op when already set.
    if not (getattr(view_node, "entry_type_keys", None) or []):
        from app.services.operational_model_runtime import (
            backfill_view_entry_type_constraints_from_manifest,
        )

        await backfill_view_entry_type_constraints_from_manifest(track, [view_node])

    keys = list(getattr(view_node, "entry_type_keys", None) or [])
    if not keys or not entries:
        return entries
    allowed_keys = {k for k in (_slugify_entry_type_key(x) for x in keys) if k}
    if not allowed_keys:
        return entries

    cp = await ensure_track_attached_operational_model(track)
    if cp is None:
        return entries
    ets = await cp.nodes(edge=[CONTAINS], node=["EntryType"])
    from app.services.entry_type_resolver import canonical_entry_type_key

    et_id_to_key = {
        et.id: canonical_entry_type_key(et) for et in ets if getattr(et, "id", None)
    }
    allowed_ids = {tid for tid, slug in et_id_to_key.items() if slug in allowed_keys}
    if not allowed_ids:
        return []

    return [e for e in entries if (getattr(e, "type_id", "") or "") in allowed_ids]


@perf_traced("entries.enrichment")
async def enrich_entry_page_for_response(
    page_entries: List[Entry],
) -> List[Dict[str, Any]]:
    """Export and hydrate one page of entries for list/feed responses."""
    track_by_id, space_by_track = await prefetch_tracks_and_spaces_for_entries(
        page_entries
    )
    entry_datas: List[Dict[str, Any]] = await export_nodes(page_entries)

    await attach_author_exports(entry_datas)

    tag_lookup = await prefetch_tags_for_entries(page_entries, entry_datas)
    edge_tags = await prefetch_entry_tag_edges(page_entries, entry_datas)
    comment_counts = await prefetch_comment_counts(page_entries)
    attachment_lookup = await prefetch_attachments_for_entries(page_entries)

    from app.services.entry_type_resolver import canonical_entry_type_key

    type_ids = list({e.type_id for e in page_entries if getattr(e, "type_id", None)})
    type_slug_by_id: Dict[str, str] = {}
    fields_by_type_id: Dict[str, List[Dict[str, Any]]] = {}
    if type_ids:
        et_nodes = await EntryType.find({"id": {"$in": type_ids}})
        for et in et_nodes:
            tid_et = getattr(et, "id", None)
            if tid_et:
                type_slug_by_id[tid_et] = canonical_entry_type_key(et)
                fields_by_type_id[tid_et] = _fields_of(et)

    async def _enrich_one(e: Entry, ed: Dict[str, Any]) -> Dict[str, Any]:
        tid = (e.track_id or "").strip()
        tr = track_by_id.get(tid) if tid else None
        if tr is not None:
            sp = space_by_track.get(tid)
            await attach_track_and_space(
                ed,
                e,
                track=tr,
                prefetched_app_export=sp,
                use_prefetched_track_app=True,
                tag_lookup=tag_lookup,
                attachment_lookup=attachment_lookup,
                prefetched_edge_tags=edge_tags.get(e.id),
            )
        else:
            await attach_track_and_space(
                ed,
                e,
                tag_lookup=tag_lookup,
                attachment_lookup=attachment_lookup,
                prefetched_edge_tags=edge_tags.get(e.id),
            )
        apply_prefetched_comment_count(ed, e, comment_counts)
        et_id = getattr(e, "type_id", "") or ""
        if et_id and et_id in type_slug_by_id:
            ed["type"] = type_slug_by_id[et_id]
        if et_id in fields_by_type_id:
            _project_computed(ed, fields_by_type_id[et_id])
        return ed

    return list(
        await asyncio.gather(
            *(_enrich_one(e, ed) for e, ed in zip(page_entries, entry_datas))
        )
    )


@endpoint("/entries", methods=["GET"], auth=True, tags=["Entries"])
async def list_entries(
    request: Request,
    track_id: Optional[str] = None,
    view_id: Optional[str] = None,
    status: Optional[str] = None,
    cursor: Optional[str] = None,
    limit: int = 20,
    q: Optional[str] = None,
    include_total: bool = True,
    tag_id: Optional[str] = None,
    tag_ids: Optional[str] = None,
    entry_ids: Optional[str] = None,
) -> Dict[str, Any]:
    """List all entries accessible to the current user (cursor pagination).

    When ``view_id`` is provided, applies that view's filters and sort from its
    saved config before pagination.
    """
    user_id = resolve_principal_id(request)
    if not user_id:
        # Peer handlers raise here. These four used to return an empty
        # collection. auth=True means an authenticated request whose
        # principal still failed to resolve — surface it (see
        # test_list_endpoints_auth_envelope).
        raise MissingAuthenticationError(message="Authentication required")
    workspace_id = await resolve_workspace_id_from_request(request, user_id)
    view_node = None
    if view_id:
        from app.models.nodes import View as ViewNode

        view_node = await ViewNode.get(view_id)

    from app.api.utils import is_native_session_request
    from app.services.entry_listing import exact_field_search_term

    page_entries, response = await fetch_accessible_entries_page(
        user_id,
        track_id=track_id,
        workspace_id=workspace_id,
        view_node=view_node,
        status=status,
        native_exact_fields=bool(
            track_id
            and exact_field_search_term(q)
            and is_native_session_request(request, user_id)
        ),
        q=q,
        cursor=cursor,
        limit=limit,
        include_total=include_total,
        entry_ids=selected_entry_ids(entry_ids),
        filters=tag_filter_clauses(tag_id, tag_ids),
    )
    response["entries"] = await enrich_entry_page_for_response(page_entries)
    return response


@endpoint("/entries/check", methods=["POST"], auth=True, tags=["Entries"])
async def check_entry(
    request: Request,
    track_id: str = "",
    type_id: str = "",
    entry_id: str = "",
    title: str = "",
    custom_fields: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Would this create (no ``entry_id``) or update save? Runs the save's validation and App
    rules without writing: ``{"ok": true}`` or ``{"ok": false, "message", "field"?}``.
    """
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    from app.services.entry_write_check import check_entry_write

    return await check_entry_write(
        user_id=user_id,
        track_id=track_id,
        type_id=type_id,
        entry_id=entry_id,
        title=title,
        custom_fields=custom_fields,
    )


@endpoint("/entries", methods=["POST"], auth=True, tags=["Entries"])
async def create_entry(
    request: Request,
    track_id: str,
    title: str = "",
    type_id: str = "",
    body: Optional[str] = None,
    description: Optional[str] = None,
    attachment_ids: Optional[List[str]] = None,
    custom_fields: Optional[Dict[str, Any]] = None,
    tags: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Create a new entry in a track."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    # entry.create gates on parent track's edit permission (engine maps the
    # action via resource.scope=track:<id>; resource.id is the not-yet-created
    # entry placeholder per Plan 03-01 D-03).
    _decision = await policy_evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.create",
        resource=Resource(
            kind="entry",
            id="",
            scope=f"track:{track_id}",
        ),
    )
    if not _decision.allowed:
        raise InsufficientPermissionsError(message="Access denied")

    track = await Track.get(track_id)
    if not track:
        raise ResourceNotFoundError(message="Track not found")
    entry_type = await EntryType.get(type_id) if type_id else None
    if entry_type and entry_type.track_id and entry_type.track_id != track_id:
        raise InsufficientPermissionsError(
            message="Entry type does not belong to this track"
        )

    entry_body = body if body is not None else (description or "")
    from app.services.request_scope import resolve_create_workspace_id

    workspace_id = await resolve_create_workspace_id(
        request, user_id, track.workspace_id
    )
    from app.services.entry_create import create_entry_in_track

    entry = await create_entry_in_track(
        track=track,
        user_id=user_id,
        title=title,
        body=entry_body,
        custom_fields=custom_fields,
        tags=tags,
        entry_type=entry_type,
        type_id=type_id or "",
        attachment_ids=attachment_ids,
        workspace_id=workspace_id or "",
        actor_kind=getattr(request.state, "actor_kind", "human") or "human",
    )

    # Command-owned transactions are closed before response projections run.
    entry = await Entry.get(entry.id)
    if entry is None:
        raise ResourceNotFoundError(message="Created entry is no longer available")
    entry_data = await export_node(entry)
    await _project_entry_computed(entry, entry_data)
    await attach_author_exports([entry_data])
    await attach_track_and_space(entry_data, entry, track=track)
    await _attach_app_record_readonly(entry_data, user_id)
    entry_data["comment_count"] = 0

    user = await get_user_node(user_id)
    try:
        from app.services.notification_router import notify_entry_watchers

        await notify_entry_watchers(
            entry_id=entry.id,
            action="create",
            actor_id=user_id,
            actor_kind=getattr(request.state, "actor_kind", "human"),
            idempotency_suffix=entry.created_at,
        )
    except Exception as exc:
        logger.warning(
            "Failed to trigger create notifications for entry %s watchers: %s",
            entry.id,
            exc,
        )

    # Phase 9 NOTIF-02 — fan out @mention notifications from entry
    # body + title (best-effort; failures swallowed). Resolution chain
    # at services/mentions.resolve_mentions: id → user_id →
    # display_name → email local-part. Self-mention suppressed.
    now = utc_now_iso()
    await _dispatch_entry_mentions(
        entry=entry,
        track=track,
        text=f"{title or ''}\n{entry_body}",
        actor_user_id=user_id,
        actor_user=user,
        now=now,
    )

    # RET-02 hook — best-effort re-embed (see _reembed_entry docstring).
    await _reembed_entry(entry)

    return {"entry": entry_data, "message": "Entry created successfully"}


async def _attach_app_record_readonly(entry_data: Dict[str, Any], user_id: str) -> None:
    if app := entry_data.get("app"):
        from app.services.entry_record_readonly import entry_is_app_readonly

        if await entry_is_app_readonly(
            workspace_id=app["workspace_id"],
            entry_id=entry_data["id"],
            principal_id=user_id,
        ):
            entry_data["app_record_readonly"] = True


@endpoint("/entries/{entry_id}", methods=["GET"], auth=True, tags=["Entries"])
async def get_entry(request: Request, entry_id: str) -> Dict[str, Any]:
    """Get a specific entry by ID."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    # Always the saved record: each API worker keeps its own in-memory entity cache, so after a write handled
    # by another worker (an action button, a background job) this worker's copy is stale and the page would
    # show the old status until restart. A record page asks for one record, so one database read is cheap.
    from jvspatial.core.context import get_default_context

    await get_default_context()._evict_from_cache(entry_id)
    entry = await Entry.get(entry_id)
    if not entry:
        raise ResourceNotFoundError(message="Entry not found")
    _decision = await policy_evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.read",
        resource=Resource(
            kind="entry",
            id=entry_id,
            scope=f"track:{entry.track_id or ''}",
        ),
    )
    if not _decision.allowed:
        raise InsufficientPermissionsError(message="Access denied")
    entry_data = await export_node(entry)
    await _project_entry_computed(entry, entry_data)
    from app.services.entry_read_time_fields import resolve_entry_read_time_fields

    live_fields = await resolve_entry_read_time_fields(entry, user_id)
    if live_fields:
        entry_data["read_time_fields"] = live_fields
    await attach_author_exports([entry_data])
    await attach_track_and_space(entry_data, entry)
    await _attach_app_record_readonly(entry_data, user_id)
    await attach_comment_count(entry_data, entry)
    # Standard backlinks: anchor source entry + incoming REFERENCES. Always
    # present (None / [] when absent) so the frontend can rely on a stable
    # contract for the "Linked from" / "Referenced by" sections in EntryDetail.
    await attach_backlinks(entry_data, entry)
    # Plan 03 — Phase 4: surface ``expose_metadata`` projections from
    # any file/files custom fields. Read-time so the values stay
    # current with attachment metadata refreshes.
    derived = await resolve_derived_fields_for_entry(entry)
    if derived:
        entry_data["derived_fields"] = derived
    track_id = str(entry.track_id or "").strip()
    if track_id:
        entry_data["action_url"] = entry_path(entry_id, track_id)
    return {"entry": entry_data}


@endpoint(
    "/entries/{entry_id}/resident-assignment",
    methods=["GET"],
    auth=True,
    tags=["Entries"],
)
async def read_resident_assignment(
    request: Request, entry_id: str
) -> ResidentAssignmentView:
    """Read resident assignment at the caller's current Entry scope."""
    from app.services.resident_assignment import get_resident_assignment

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    workspace_id = await resolve_workspace_id_from_request(request, user_id)
    if not workspace_id:
        raise InsufficientPermissionsError(message="Workspace scope required")
    return await get_resident_assignment(
        user_id=user_id, workspace_id=workspace_id, entry_id=entry_id
    )


@endpoint(
    "/entries/{entry_id}/resident-assignment",
    methods=["PUT"],
    auth=True,
    tags=["Entries"],
)
async def update_resident_assignment(
    request: Request, entry_id: str
) -> ResidentAssignmentResponse:
    """Assign or withdraw the workspace resident at the observed revision."""
    from pydantic import ValidationError

    from app.services.resident_assignment import set_resident_assignment

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    try:
        assignment = ResidentAssignmentRequest.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        raise BadRequestError(message="Invalid resident assignment request") from exc
    workspace_id = await resolve_workspace_id_from_request(request, user_id)
    if not workspace_id:
        raise InsufficientPermissionsError(message="Workspace scope required")
    return await set_resident_assignment(
        user_id=user_id,
        workspace_id=workspace_id,
        entry_id=entry_id,
        request=assignment,
    )


@endpoint(
    "/entries/{entry_id}/resident-assignment/review",
    methods=["GET"],
    auth=True,
    tags=["Entries"],
)
async def read_resident_assignment_review(
    request: Request, entry_id: str
) -> ResidentAssignmentReviewView | None:
    """Return the current assignment review to an authorized viewer."""
    from app.services.resident_assignment import get_resident_assignment_review

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    workspace_id = await resolve_workspace_id_from_request(request, user_id)
    if not workspace_id:
        raise InsufficientPermissionsError(message="Workspace scope required")
    return await get_resident_assignment_review(
        user_id=user_id, workspace_id=workspace_id, entry_id=entry_id
    )


@endpoint(
    "/entries/{entry_id}/resident-assignment/review",
    methods=["POST"],
    auth=True,
    tags=["Entries"],
)
async def request_entry_resident_assignment_review(
    request: Request, entry_id: str
) -> ResidentAssignmentReviewView | None:
    """Request preparation review for the displayed assignment revision."""
    from app.services.resident_assignment import (
        get_resident_assignment_review,
        request_resident_assignment_review,
    )

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    workspace_id = await resolve_workspace_id_from_request(request, user_id)
    if not workspace_id:
        raise InsufficientPermissionsError(message="Workspace scope required")
    try:
        payload = ResidentAssignmentReviewRequest.model_validate(await request.json())
    except ValueError as exc:
        raise BadRequestError(message="Invalid assignment review request") from exc
    await request_resident_assignment_review(
        user_id=user_id,
        workspace_id=workspace_id,
        entry_id=entry_id,
        assignment_revision=payload.expected_assignment_revision,
    )
    return await get_resident_assignment_review(
        user_id=user_id, workspace_id=workspace_id, entry_id=entry_id
    )


@endpoint(
    "/entries/{entry_id}/resident-assignment/review",
    methods=["PUT"],
    auth=True,
    tags=["Entries"],
)
async def decide_resident_assignment_review(
    request: Request, entry_id: str
) -> ResidentAssignmentReviewView | None:
    """Approve the exact assignment review shown to the reviewer."""
    from app.services.resident_assignment import (
        approve_resident_assignment_review,
        get_resident_assignment_review,
    )

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    workspace_id = await resolve_workspace_id_from_request(request, user_id)
    if not workspace_id:
        raise InsufficientPermissionsError(message="Workspace scope required")
    try:
        decision = ResidentAssignmentReviewDecision.model_validate(await request.json())
    except ValueError as exc:
        raise BadRequestError(message="Invalid assignment review decision") from exc
    view = await get_resident_assignment_review(
        user_id=user_id, workspace_id=workspace_id, entry_id=entry_id
    )
    if view is None:
        raise ResourceNotFoundError(message="Resident assignment review not found")
    await approve_resident_assignment_review(
        workspace_id=workspace_id,
        reviewer_id=user_id,
        work_item_id=view.work_item_id,
        expected_review_digest=decision.review_digest,
    )
    return await get_resident_assignment_review(
        user_id=user_id, workspace_id=workspace_id, entry_id=entry_id
    )


@endpoint(
    "/entries/{entry_id}/resident-assignment/placement",
    methods=["POST"],
    auth=True,
    tags=["Entries"],
)
async def propose_resident_assignment_placement(
    request: Request, entry_id: str
) -> ResidentAssignmentPlacementView:
    """Stage the private preparation result for placement on its original Entry."""
    from app.agentive.staging import StagingError
    from app.services.resident_assignment_placement import stage_assignment_placement

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    workspace_id = await resolve_workspace_id_from_request(request, user_id)
    if not workspace_id:
        raise InsufficientPermissionsError(message="Workspace scope required")
    try:
        payload = ResidentAssignmentReviewDecision.model_validate(await request.json())
    except ValueError as exc:
        raise BadRequestError(message="Invalid assignment placement request") from exc
    try:
        staged = await stage_assignment_placement(
            user_id=user_id,
            workspace_id=workspace_id,
            entry_id=entry_id,
            review_digest=payload.review_digest,
        )
    except StagingError as exc:
        raise ResourceConflictError(message=str(exc)) from exc
    return ResidentAssignmentPlacementView(proposal_token=staged.token)


@endpoint("/entries/{entry_id}", methods=["PUT"], auth=True, tags=["Entries"])
async def update_entry(
    request: Request,
    entry_id: str,
    title: Optional[str] = None,
    body: Optional[str] = None,
    description: Optional[str] = None,
    attachment_ids: Optional[List[str]] = None,
    custom_fields: Optional[Dict[str, Any]] = None,
    status: Optional[str] = None,
    type_id: Optional[str] = None,
    tags: Optional[List[str]] = None,
    expected_record_revision: Optional[int] = None,
    expected_schema_revision: Optional[int] = None,
) -> Dict[str, Any]:
    """Update an entry."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    _decision = await policy_evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.update",
        resource=Resource(kind="entry", id=entry_id, scope=f"entry:{entry_id}"),
    )
    if not _decision.allowed:
        raise InsufficientPermissionsError(message="Access denied")

    entry = await Entry.get(entry_id)
    if not entry:
        raise ResourceNotFoundError(message="Entry not found")
    from app.services.request_scope import require_effect_parent_scope

    await require_effect_parent_scope(request, user_id, Track, entry.track_id)
    # Phase 5 Plan 05-03 — mirror_only read-only gate (locked decision §Q10).
    # Refuse direct writes to connector-sourced entries when the bound
    # Connector's ``conflict_policy == "mirror_only"`` — the source system is
    # truth, local edits would be silently lost on the next sync tick.
    # Provenance shape uses ``source="connector"`` + ``source_id="<id>:<ext>"``
    # (I-CON-01 split). Best-effort: any failure to resolve the connector or
    # its subclass falls through to the normal write path (defensive — never
    # block writes on stale provenance).
    _prov = getattr(entry, "provenance", None)
    # jvspatial may hand back either a typed Provenance instance OR a bare
    # dict depending on the round-trip path.
    if _prov is not None:
        if isinstance(_prov, dict):
            _prov_source = _prov.get("source")
            _prov_source_id = _prov.get("source_id")
        else:
            _prov_source = getattr(_prov, "source", None)
            _prov_source_id = getattr(_prov, "source_id", None)
        if _prov_source == "connector" and _prov_source_id:
            connector_id = str(_prov_source_id).split(":", 1)[0]
            if connector_id:
                try:
                    from app.agentive.nodes import Connector as _Connector
                    from app.services.connectors.registry import (
                        get_sync_connector as _get_sync_connector,
                    )

                    _connector = await _Connector.get(connector_id)
                    _slug = (
                        getattr(_connector, "subclass_slug", "") or ""
                        if _connector is not None
                        else ""
                    )
                    if _connector is not None and _slug:
                        # I-CON-02 — subclass dispatch via subclass_slug.
                        _sub = _get_sync_connector(_slug.strip())
                        _stored = getattr(_connector, "package_manifest", None)
                        try:
                            from app.connectors.package_runtime import (
                                package_conflict_policy,
                            )

                            _policy = package_conflict_policy(
                                _stored if isinstance(_stored, dict) else None,
                                _slug.strip(),
                            )
                        except ValueError:
                            _policy = getattr(_sub, "conflict_policy", "")
                        if _policy == "mirror_only":
                            raise InsufficientPermissionsError(
                                message=(
                                    "Entry is sourced from a mirror_only "
                                    "connector — direct edits refused"
                                ),
                                details={"error_code": "read_only_via_connector"},
                            )
                except InsufficientPermissionsError:
                    raise
                except Exception:
                    # Unknown slug, missing connector, or import failure —
                    # fall through to the normal permission check so a
                    # misconfigured connector does not block ALL writes on
                    # entries that happen to carry a ``connector`` source.
                    pass

    track = await Track.get(entry.track_id) if entry.track_id else None
    if not track:
        raise ResourceNotFoundError(message="Track not found for entry")
    from app.services.entry_update import update_entry_in_track

    updated = await update_entry_in_track(
        entry_id=entry_id,
        user_id=user_id,
        workspace_id=track.workspace_id,
        actor_kind=getattr(request.state, "actor_kind", "human"),
        title=title,
        body=body,
        description=description,
        attachment_ids=attachment_ids,
        custom_fields=custom_fields,
        status=status,
        type_id=type_id,
        tags=tags,
        expected_record_revision=expected_record_revision,
        expected_schema_revision=expected_schema_revision,
    )
    # The command's PG transaction has closed; presentation uses a fresh node.
    entry = await Entry.get(updated.id)
    if entry is None:
        raise ResourceNotFoundError(message="Entry not found after update")

    # Gated entry.transform auto-dispatch (e.g. opportunity stage=won → project).
    # Best-effort: never rolls back the parent update. Only when custom_fields
    # participated in this write — gates live on custom field values.
    if custom_fields is not None:
        try:
            from app.services.hooks.transform_runtime import (
                maybe_auto_transform_after_update,
            )

            ws_for_xform = getattr(track, "workspace_id", "") or ""
            await maybe_auto_transform_after_update(
                entry=entry,
                workspace_id=ws_for_xform,
                user_id=user_id,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "auto_transform after update failed for entry %s: %s",
                entry.id,
                exc,
            )

    try:
        from app.services.notification_router import notify_entry_watchers

        await notify_entry_watchers(
            entry_id=entry.id,
            action="update",
            actor_id=user_id,
            actor_kind=getattr(request.state, "actor_kind", "human"),
            idempotency_suffix=entry.updated_at,
        )
    except Exception as exc:
        logger.warning(
            "Failed to trigger update notifications for entry %s watchers: %s",
            entry.id,
            exc,
        )

    entry_data = await export_node(entry)
    await _project_entry_computed(entry, entry_data)
    await attach_author_exports([entry_data])
    await attach_track_and_space(entry_data, entry)
    await _attach_app_record_readonly(entry_data, user_id)
    await attach_comment_count(entry_data, entry)

    # Phase 9 NOTIF-02 — fan out @mention notifications on update too.
    # New mentions introduced by an edit are dispatched; previous-state
    # mentions that already fired on create are deduped via the
    # idempotency_key (router consults Notification.metadata.dispatched_to).
    actor_user = await get_user_node(user_id)
    update_now = utc_now_iso()
    await _dispatch_entry_mentions(
        entry=entry,
        track=track,
        text=f"{entry.title or ''}\n{entry.body or ''}",
        actor_user_id=user_id,
        actor_user=actor_user,
        now=update_now,
    )

    # RET-02 hook — best-effort re-embed (see _reembed_entry docstring).
    await _reembed_entry(entry)

    return {"entry": entry_data, "message": "Entry updated successfully"}


@endpoint("/entries/{entry_id}", methods=["DELETE"], auth=True, tags=["Entries"])
async def delete_entry(request: Request, entry_id: str) -> Dict[str, Any]:
    """Delete an entry."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    _decision = await policy_evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.delete",
        resource=Resource(kind="entry", id=entry_id, scope=f"entry:{entry_id}"),
    )
    if not _decision.allowed:
        raise InsufficientPermissionsError(message="Access denied")

    entry = await Entry.get(entry_id)
    if not entry:
        raise ResourceNotFoundError(message="Entry not found")

    from app.services.request_scope import require_effect_parent_scope

    await require_effect_parent_scope(request, user_id, Track, entry.track_id)

    prior_snapshot = await export_node(
        entry
    )  # D-03 before-snapshot (capture before destroy)
    track_id_for_scope = entry.track_id or ""
    # Use the targeted fast-delete helper instead of the default
    # ``entry.delete()``. The default kicks off jvspatial's
    # ``cascade=True`` graph-traversal cleanup, which on tagged entries
    # walks every co-tagged Entry and its neighbours one round-trip at
    # a time — measured at 10–30s on SQLite for entries with even
    # moderately popular tags. The fast helper deletes the entry and
    # its descendant comments explicitly, in O(edges + comments). See
    # app/services/entry_deletion.py for the rationale.
    from app.services.entry_deletion import delete_entry_fast

    await delete_entry_fast(
        entry,
        actor_user_id=user_id,
        actor_kind=getattr(request.state, "actor_kind", "human"),
    )

    from app.agentive.services.staging_execution import (
        deliver_staging_command_events,
        staged_command_completed,
    )

    if not staged_command_completed("delete_entry"):
        # D-05 single emission path. Sync inline emit before HTTP response (D-06).
        await emit_change_event(
            actor_kind="human",
            actor_id=user_id,
            action="entry.delete",
            resource_type="Entry",
            resource_id=entry_id,
            before=prior_snapshot,
            after=None,
            scope=f"track:{track_id_for_scope}",
        )

    else:
        await deliver_staging_command_events()

    # RET-02 hook — soft-delete the embedding row (I-RET-03: NEVER hard-delete).
    await _soft_delete_embedding(entry_id)

    return {"message": "Entry deleted successfully", "deleted_entry_id": entry_id}


async def _change_entry_tag_request(
    request: Request, entry_id: str, tag_id: str, *, present: bool
) -> Dict[str, Any]:
    """Keep transport scope checks outside the shared tag-delta command."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    decision = await policy_evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.update",
        resource=Resource(kind="entry", id=entry_id, scope=f"entry:{entry_id}"),
    )
    if not decision.allowed:
        raise InsufficientPermissionsError(message="Access denied")
    entry = await Entry.get(entry_id)
    if entry is None:
        raise ResourceNotFoundError(message="Entry not found")
    from app.services.request_scope import require_effect_parent_scope

    await require_effect_parent_scope(request, user_id, Track, entry.track_id)
    from app.services.entry_tag_commands import change_entry_tag

    return await change_entry_tag(
        user_id=user_id, entry_id=entry_id, tag_id=tag_id, present=present
    )


@endpoint("/entries/{entry_id}/tags", methods=["POST"], auth=True, tags=["Entries"])
async def add_tag_to_entry(
    request: Request, entry_id: str, tag_id: str
) -> Dict[str, Any]:
    """Add a tag through the canonical revision and exact-approval boundary."""
    return await _change_entry_tag_request(request, entry_id, tag_id, present=True)


@endpoint(
    "/entries/{entry_id}/tags/{tag_id}", methods=["DELETE"], auth=True, tags=["Entries"]
)
async def remove_tag_from_entry(
    request: Request, entry_id: str, tag_id: str
) -> Dict[str, Any]:
    """Remove a tag through the canonical revision and exact-approval boundary."""
    return await _change_entry_tag_request(request, entry_id, tag_id, present=False)


async def _entry_reaction(
    request: Request, entry_id: str, emoji: str, mode: str
) -> Dict[str, Any]:
    from app.services.reactions import mutate_reaction

    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    return await mutate_reaction(
        user_id=user_id, target_id=entry_id, emoji=emoji, mode=mode, request=request
    )


@endpoint(
    "/entries/{entry_id}/reactions", methods=["POST"], auth=True, tags=["Entries"]
)
async def add_reaction(request: Request, entry_id: str, emoji: str) -> Dict[str, Any]:
    """Compatibility toggle; selecting another emoji replaces the prior choice."""
    return await _entry_reaction(request, entry_id, emoji, "toggle")


@endpoint("/entries/{entry_id}/reactions", methods=["PUT"], auth=True, tags=["Entries"])
async def select_reaction(
    request: Request, entry_id: str, emoji: str
) -> Dict[str, Any]:
    """Idempotently select a supported reaction."""
    return await _entry_reaction(request, entry_id, emoji, "select")


@endpoint(
    "/entries/{entry_id}/reactions/{emoji}",
    methods=["DELETE"],
    auth=True,
    tags=["Entries"],
)
async def remove_reaction(
    request: Request, entry_id: str, emoji: str
) -> Dict[str, Any]:
    """Retract only this caller's reaction; viewers may retract their own."""
    return await _entry_reaction(request, entry_id, emoji, "remove")


@endpoint("/entries/{entry_id}/watchers", methods=["GET"], auth=True, tags=["Entries"])
async def get_entry_watchers(request: Request, entry_id: str) -> Dict[str, Any]:
    """Get the list of watchers for an entry."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")

    entry = await Entry.get(entry_id)
    if not entry:
        raise ResourceNotFoundError(message="Entry not found")

    _decision = await policy_evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.read",
        resource=Resource(kind="entry", id=entry_id, scope=f"entry:{entry_id}"),
    )
    if not _decision.allowed:
        raise InsufficientPermissionsError(message="Access denied")

    ctx = await entry.get_context()
    watches_edges = await ctx.find_edges_between(None, entry.id, edge_class=WATCHES)
    watcher_ids = {e.source for e in watches_edges}
    raw_watchers = await entry.nodes(edge=[WATCHES], direction="in", node=["User"])
    watchers = [w for w in raw_watchers if w.id in watcher_ids]

    user_node = await get_user_node(user_id)
    user_node_id = user_node.id if user_node else None

    watcher_exports = []
    is_watching = False
    for w in watchers:
        # Never full-export User in a list other users can read: a raw export
        # carries `preferences` (the email-verification OTP slot),
        # `notification_preferences` (phone_e164), `email_verified` and
        # `active_workspace_id`. The watcher UI reads only display_name,
        # avatar_url, avatar_attachment_id and id — all inside the allowlist —
        # so unlike the members list this needs no field restored.
        watcher_exports.append(await public_user_view(w))
        if user_node_id and w.id == user_node_id:
            is_watching = True

    return {
        "watchers": watcher_exports,
        "is_watching": is_watching,
        "count": len(watchers),
    }


@endpoint("/entries/{entry_id}/watch", methods=["POST"], auth=True, tags=["Entries"])
async def watch_entry(request: Request, entry_id: str) -> Dict[str, Any]:
    """Watch an entry for updates."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")

    entry = await Entry.get(entry_id)
    if not entry:
        raise ResourceNotFoundError(message="Entry not found")

    _decision = await policy_evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.read",
        resource=Resource(kind="entry", id=entry_id, scope=f"entry:{entry_id}"),
    )
    if not _decision.allowed:
        raise InsufficientPermissionsError(message="Access denied")

    user_node = await get_user_node(user_id)
    if not user_node:
        raise ResourceNotFoundError(message="User not found")

    from app.services.watchers import ensure_watch_edge

    await ensure_watch_edge(user_node, entry)

    return {"message": "Watching entry", "is_watching": True}


@endpoint("/entries/{entry_id}/unwatch", methods=["POST"], auth=True, tags=["Entries"])
async def unwatch_entry(request: Request, entry_id: str) -> Dict[str, Any]:
    """Stop watching an entry."""
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")

    entry = await Entry.get(entry_id)
    if not entry:
        raise ResourceNotFoundError(message="Entry not found")

    _decision = await policy_evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.read",
        resource=Resource(kind="entry", id=entry_id, scope=f"entry:{entry_id}"),
    )
    if not _decision.allowed:
        raise InsufficientPermissionsError(message="Access denied")

    user_node = await get_user_node(user_id)
    if not user_node:
        raise ResourceNotFoundError(message="User not found")

    ctx = await entry.get_context()
    existing_edges = await ctx.find_edges_between(
        user_node.id, entry.id, edge_class=WATCHES
    )
    for edge in existing_edges:
        await edge.delete()

    return {"message": "Stopped watching entry", "is_watching": False}
