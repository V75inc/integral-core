"""Read-only native Tasks index over canonical published task Entries.

Type metadata only narrows candidates; entry admission and the published
task contract are checked on every page. This is not an execution queue.
"""

from types import SimpleNamespace
from urllib.parse import quote

from jvspatial.core.context import get_default_context

from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    ResourceNotFoundError,
)
from app.exceptions import AuthorizationUnavailableError
from app.models.nodes import App, ChatThread, EntryType
from app.schemas.tasks import TaskPage, TaskSummary
from app.services.entry_access_projection import (
    candidate_query,
    merge_queries,
    select_page,
)
from app.services.query_boundary import decide_app
from app.services.release_admission import release_admission
from app.services.resident_assignment import (
    get_resident_assignment,
    published_task_snapshot,
)
from app.services.resource_location import ACTIVE_APP_STATES, locate_resources
from app.services.task_tracking import AdmittedSource, TrackingReader, read_task_source
from app.services.workspace_permissions import can_access_workspace


async def _declared_type_ids(track_ids: list[str]) -> list[str]:
    """Use existing Track-indexed metadata in bounded windows, not Entry scans."""
    database = get_default_context().database
    ids: list[str] = []
    for start in range(0, len(track_ids), 200):
        last = None
        while True:
            query = {
                "entity": EntryType._entity_name(),
                "context.track_id": {"$in": track_ids[start : start + 200]},
                "context.form_schema.task_semantics.version": {"$in": [1, 2]},
            }
            if last is not None:
                query["id"] = {"$gt": last}
            rows = await database.find("node", query, limit=200, sort=[("id", 1)])
            ids.extend(row["id"] for row in rows)
            if len(rows) < 200:
                break
            last = rows[-1]["id"]
    return ids


async def list_declared_tasks(
    *,
    user_id: str,
    workspace_id: str,
    limit: int = 20,
    cursor: str | None = None,
    track_id: str | None = None,
    native_user: bool = True,
) -> TaskPage:
    """Page current task records under the native signed-in user's audience."""
    if not isinstance(limit, int) or not 1 <= limit <= 50:
        raise BadRequestError(message="Select between 1 and 50 tasks")
    if cursor and len(cursor) > 2048:
        raise BadRequestError(message="Invalid task cursor")
    if not workspace_id or await can_access_workspace(user_id, workspace_id) in (
        None,
        "none",
    ):
        raise InsufficientPermissionsError(message="Select an accessible workspace")
    async with release_admission(user_id, workspace_id):
        candidates = await candidate_query(user_id, workspace_id=workspace_id)
        if not candidates:
            return TaskPage(workspace_id=workspace_id, items=[])
        # The shared workspace selector deliberately covers direct Entry grants
        # even without a Track grant. It returns canonical candidate Track ids.
        track_ids = candidates["context.track_id"]["$in"]
        if track_id:
            track_ids = [tid for tid in track_ids if tid == track_id]
        if not native_user:
            # Generic agent reads retain the installed-App declared-query boundary.
            open_tracks = []
            # The canonical helper prefetches the graph in bounded windows;
            # each Track still receives the same full containment proof. Keep
            # the existing per-track App decision and final page admission.
            locations = await locate_resources(
                "track",
                track_ids,
                workspace_hints=[workspace_id],
                allowed_app_states=ACTIVE_APP_STATES,
            )
            for tid in track_ids:
                location = locations.get(tid)
                if location is None or location.workspace_id != workspace_id:
                    continue
                parent = await App.get(location.app_id) if location.app_id else None
                if (not location.app_id or parent is not None) and decide_app(
                    parent
                ).allowed:
                    open_tracks.append(tid)
            track_ids = open_tracks
        type_ids = await _declared_type_ids(track_ids)
        if not type_ids:
            return TaskPage(workspace_id=workspace_id, items=[])
        entries, metadata = await select_page(
            user_id,
            merge_queries(
                candidates,
                {
                    "context.track_id": {"$in": track_ids},
                    "context.type_id": {"$in": type_ids},
                    "context.status": {"$in": ["active", "archived"]},
                },
            ),
            limit=limit,
            cursor=cursor,
            include_total=False,
            workspace_id=workspace_id,
            sort=[("context.updated_at", -1)],
        )
        summaries = []
        memory_sources: dict[tuple[str, int], tuple[AdmittedSource, list[str]]] = {}

        def remember_source(source: AdmittedSource, outcome: str) -> None:
            key = (source.entry.id, source.entry.record_revision)
            _, terms = memory_sources.setdefault(key, (source, []))
            if outcome not in terms:
                terms.append(outcome[:512])

        for entry in entries:
            # Reuse current point-read admission; mapped status never grants assignment.
            try:
                assignment = await get_resident_assignment(
                    user_id=user_id, workspace_id=workspace_id, entry_id=entry.id
                )
            except ResourceNotFoundError as exc:
                # The canonical page and current point-read must agree. Do
                # not publish a stale row or continuation on a changed audience.
                raise AuthorizationUnavailableError() from exc
            snapshot = await published_task_snapshot(
                entry.id,
                entry.track_id,
                {
                    "type_id": entry.type_id,
                    "title": entry.title,
                    "custom_fields": entry.custom_fields,
                },
            )
            if snapshot is None:
                continue
            due = snapshot["due_date"]
            outcome = snapshot["outcome"]
            reader = TrackingReader(user_id, workspace_id, native_user=native_user)
            tracking = await reader.project(entry, snapshot)
            if not native_user:
                # Only successful current native conversation reads contribute
                # disposable locators. No raw source statements or inferred relations.
                main = await read_task_source(
                    user_id, workspace_id, entry.id, native_user=False
                )
                if (
                    main is not None
                    and main.entry.record_revision == entry.record_revision
                ):
                    remember_source(main, outcome)
                    if tracking:
                        links = [tracking.owner, tracking.project, tracking.evidence]
                        links.extend(dep.source for dep in tracking.dependencies)
                        for link in links:
                            source = reader.sources.get(link.entry_id) if link else None
                            if source is not None:
                                remember_source(source, outcome)

            summaries.append(
                TaskSummary(
                    entry_id=entry.id,
                    outcome=outcome[:512],
                    outcome_truncated=len(outcome) > 512,
                    href=f"/entries/{quote(entry.id, safe='')}",
                    record_status=entry.status,
                    due_date=due if isinstance(due, str) else None,
                    resident_assignment=assignment.state,
                    assignment_readiness=assignment.readiness,
                    tracking=tracking,
                    revision=entry.record_revision,
                )
            )
        if not native_user:
            from app.services.working_memory import capture_retrieved_evidence

            for source, outcomes in memory_sources.values():
                if source.app_id:
                    capture_retrieved_evidence(
                        SimpleNamespace(
                            user_id=user_id,
                            workspace_id=workspace_id,
                            app_id=source.app_id,
                        ),
                        [
                            SimpleNamespace(
                                entry_id=source.entry.id,
                                source_revision=source.entry.record_revision,
                                title=source.entry.title,
                            )
                        ],
                        query=" ".join(outcomes),
                    )
        # A page can be sparse if a declaration was withdrawn or malformed.
        # A continuation is never a claim of an exact task total.
        return TaskPage(
            workspace_id=workspace_id,
            items=summaries,
            next_cursor=metadata.get("next_cursor"),
        )


async def list_tasks_for_dispatch(
    *, user_id: str, limit: int = 10, cursor: str = "", track_id: str = ""
) -> dict:
    """Current task read in a bound, authenticated native human chat only."""
    from app.services.agent_scope import (
        current_chat_thread_id,
        current_scope_workspace_id,
    )
    from app.services.chat_history_authority import chat_history_workspace
    from app.services.working_memory import active_capture
    from app.services.workspace_governance import ordinary_authority_only

    capture = active_capture.get()
    workspace = current_scope_workspace_id.get()
    thread_id = current_chat_thread_id.get()
    if (
        not capture
        or capture.principal != user_id
        or capture.workspace != workspace
        or capture.thread != thread_id
    ):
        raise InsufficientPermissionsError(
            message="Current tasks require a bound native user conversation"
        )
    thread = await ChatThread.get(thread_id)
    if (
        not thread
        or thread.user_id != user_id
        or thread.workspace_id != workspace
        or thread.archived
        or thread.provider_id != "integral_native"
        or thread.agent_profile_key
        or (thread.provider_session_id or "").startswith(("wa:", "web:", "pkg:"))
        or await chat_history_workspace(user_id, thread_id) != workspace
    ):
        raise InsufficientPermissionsError(
            message="Current tasks require a bound native user conversation"
        )
    # Keep a compact model-facing page; IDs and receipts are locators, never grants.
    if type(limit) is not int or not 1 <= limit <= 10:
        raise BadRequestError(message="Select between 1 and 10 task records per page")
    with ordinary_authority_only():
        page = await list_declared_tasks(
            user_id=user_id,
            workspace_id=workspace,
            limit=limit,
            cursor=cursor or None,
            track_id=track_id or None,
            native_user=False,
        )
    return {
        **page.model_dump(),
        "coverage": "current bounded page of readable workspace-authored task records",
        "note": "Archived is record lifecycle, not completion. A completed claim is verified only when current declared evidence matches and direct dependency coverage permits it. Unmapped or unavailable is unknown; never infer a task was done. Follow next_cursor if more records are needed. No execution or assignment authority.",
    }
