"""Durable per-Entry migration runner.

Wraps the existing 9-op declarative runner at
``backend/app/services/operational_model_migrations.py`` with per-Entry
status tracking plus a durable WorkItem lifecycle. Production callers enqueue
an idempotent ``kind=migration`` work item after publishing the schema. The
worker claims it under a lease and recovers it after restart; no production
migration depends on an in-process ``asyncio.create_task``. ``await_runner``
remains a deterministic test seam for the low-level runner.

Locked decision #5 (single ChangeEvent per runner): the runner emits a
single ``migration.run`` ChangeEvent on completion with
``details={state, mutated_entry_count, failed_entry_count, ops_applied,
affected_entry_count}`` covering the full lifecycle via ``details.state``.

Locked decision §security (RESEARCH Pitfall): the runner authorizes via
``policy_engine.evaluate`` with ``Subject(kind="system", id="migration_runner")``
which short-circuits to allowed (system-bypass per Plan 03-01); the call is
audit-only.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Dict, List, Optional
from uuid import uuid4

from app.models.edges import CONTAINS
from app.models.nodes import Entry, OperationalModel, Track
from app.schemas.policy import Resource, Subject
from app.services.change_event import emit_change_event
from app.services.operational_model_migrations import (
    _OP_HANDLERS,
    _affected_tracks,
)
from app.services.policy_engine import evaluate as policy_evaluate

from .rollup import (
    MigrationStatePersistenceError,
    persist_profile_status,
    rollup_cp_status,
)

logger = logging.getLogger(__name__)

_SYSTEM_SUBJECT = Subject(kind="system", id="migration_runner")


class MigrationTargetError(RuntimeError):
    """The complete set of migration targets could not be established."""


async def _collect_migration_targets(
    published_cp: OperationalModel,
) -> tuple[Dict[str, Track], Dict[str, List[Entry]]]:
    """Resolve the graph's Tracks and Entries once, without partial success."""
    tracks: Dict[str, Track] = {}
    entries_by_track: Dict[str, List[Entry]] = {}
    seen_entries: set[str] = set()
    try:
        for track in await _affected_tracks(published_cp):
            if track.id in tracks:
                continue
            tracks[track.id] = track
            entries = await track.nodes(edge=[CONTAINS], node=["Entry"])
            for entry in entries:
                if entry.id in seen_entries:
                    raise MigrationTargetError(
                        "Entry has ambiguous migration ownership"
                    )
                seen_entries.add(entry.id)
            entries_by_track[track.id] = entries
    except MigrationTargetError:
        raise
    except Exception as exc:
        raise MigrationTargetError("Could not enumerate all migration targets") from exc
    if published_cp.scope == "track" and not tracks:
        raise MigrationTargetError("The migration's attached Track is unavailable")
    return tracks, entries_by_track


async def gather_affected_entries(published_cp: OperationalModel) -> List[Entry]:
    """Collect the complete graph-owned Entry set or report failure."""
    _, groups = await _collect_migration_targets(published_cp)
    return [entry for entries in groups.values() for entry in entries]


async def migration_status_snapshot(
    published_cp: OperationalModel,
    *,
    sample_limit: int = 20,
) -> Dict[str, Any]:
    """Return durable migration progress and actionable failed-entry samples."""

    try:
        entries = await gather_affected_entries(published_cp)
    except MigrationTargetError as exc:
        from app.api.errors import ServiceUnavailableError

        raise ServiceUnavailableError(
            message="Migration progress is temporarily unavailable"
        ) from exc
    counts = {"pending": 0, "running": 0, "complete": 0, "failed": 0}
    failed_entries: List[Dict[str, str]] = []
    for entry in entries:
        status = str(getattr(entry, "migration_status", "complete") or "complete")
        counts[status if status in counts else "failed"] += 1
        if status == "failed" and len(failed_entries) < sample_limit:
            failed_entries.append(
                {
                    "entry_id": entry.id,
                    "track_id": str(getattr(entry, "track_id", "") or ""),
                    "error": str(getattr(entry, "migration_error", "") or ""),
                }
            )
    return {
        "operational_model_id": published_cp.id,
        "status": str(
            getattr(published_cp, "migration_status", "complete") or "complete"
        ),
        "affected_entry_count": len(entries),
        "counts": counts,
        "failed_entries": failed_entries,
    }


async def reconcile_orphaned_migrations(
    *,
    profile_id: Optional[str] = None,
    expected_manifest_fingerprint: Optional[str] = None,
) -> Dict[str, int]:
    """Reconcile abandoned trackers without competing with active durable work."""
    from app.agentive.work_models import WorkItem

    active_work_profile_ids = {
        str((item.input_payload or {}).get("operational_model_id") or "")
        for item in await WorkItem.find({"context.kind": "migration"})
        if str(getattr(item, "status", "") or "")
        in {"queued", "running", "retry_wait", "waiting_for_human", "waiting_for_event"}
    }
    query: Dict[str, Any] = {
        "context.migration_status": {"$in": ["queued", "in_progress"]}
    }
    if profile_id is not None:
        query["id"] = profile_id
    profiles = await OperationalModel.find(query)
    reconciled_profiles = 0
    reconciled_entries = 0
    for profile in profiles:
        if profile.id in active_work_profile_ids:
            continue
        if expected_manifest_fingerprint is not None and (
            _manifest_fingerprint(dict(profile.manifest or {}))
            != expected_manifest_fingerprint
        ):
            # A newer schema must not be reconciled using an older work item.
            continue
        try:
            entries = await gather_affected_entries(profile)
            for entry in entries:
                status = str(
                    getattr(entry, "migration_status", "complete") or "complete"
                )
                if status not in {"pending", "running"}:
                    continue
                await _persist_entry_status(
                    entry,
                    "failed",
                    "Migration interrupted by process restart; retry required.",
                )
                reconciled_entries += 1
            # Track-only and empty migrations can be abandoned too. No active
            # work means the profile must never remain blocked indefinitely.
            await persist_profile_status(profile, "failed")
            reconciled_profiles += 1
        except (MigrationTargetError, MigrationStatePersistenceError):
            logger.exception(
                "Migration recovery could not reconcile profile %s", profile.id
            )
    return {
        "profiles": reconciled_profiles,
        "entries": reconciled_entries,
    }


async def _persist_entry_status(
    entry: Entry, status: str, error: Optional[str] = None
) -> None:
    """Persist a tracker state; roll back in-memory flags on write failure."""
    previous = (entry.migration_status, entry.migration_error)
    entry.migration_status = status
    entry.migration_error = error
    try:
        await entry.save()
    except Exception as exc:
        entry.migration_status, entry.migration_error = previous
        raise MigrationStatePersistenceError(
            "Entry migration status could not be saved"
        ) from exc


async def mark_entries_pending(entries: List[Entry]) -> None:
    """Establish durable pending status before executing any operations."""
    for entry in entries:
        await _persist_entry_status(entry, "pending")


async def _async_migration_runner(
    *,
    published_cp: OperationalModel,
    compiled_manifest: Dict[str, Any],
    affected_entries: List[Entry],
    actor_id: Optional[str] = None,
    targets: Optional[tuple[Dict[str, Track], Dict[str, List[Entry]]]] = None,
) -> Dict[str, Any]:
    """Background task spawned by ``publish_draft``.

    Groups affected entries by parent Track, runs every declarative operation
    once per Track, then marks the Track's entries ``"complete"`` or
    ``"failed"``. Operation handlers are Track-wide by contract; invoking one
    per Entry would reapply the same transform repeatedly.

    Emits a single ``migration.run`` ChangeEvent on completion + rolls the
    OperationalModel.migration_status up.
    """
    # Audit-only policy gate — system subject short-circuits in policy_engine
    # (Plan 03-01 system-bypass). Re-raises on Decision(allowed=False) would
    # never happen but we surface the evaluation for observability.
    try:
        await policy_evaluate(
            subject=_SYSTEM_SUBJECT,
            action="migration.run",
            resource=Resource(
                kind="operational_model",
                id=published_cp.id,
                scope=f"operational_model:{published_cp.id}",
            ),
        )
    except Exception as exc:  # noqa: BLE001 — audit-only
        logger.warning("migration runner policy_evaluate failed: %s", exc)

    mutated_entry_ids: set[str] = set()
    failed_total = 0
    ops_applied: List[str] = []

    # Build the per-track op list once.
    declared_ops: List[Dict[str, Any]] = []
    for mig in (compiled_manifest or {}).get("migrations") or []:
        for op in (mig or {}).get("ops") or []:
            if isinstance(op, dict) and op.get("op"):
                declared_ops.append(op)
                if op["op"] not in ops_applied:
                    ops_applied.append(str(op["op"]))

    # Use the same fully enumerated ownership snapshot used for pending
    # stamps. The explicit test seam accepts caller-supplied Entry snapshots.
    if targets is not None:
        track_by_id, entries_by_track = targets
    else:
        tracks = await _affected_tracks(published_cp)
        track_by_id = {track.id: track for track in tracks}
        entries_by_track = {key: [] for key in track_by_id}
        for entry in affected_entries:
            track_id = str(getattr(entry, "track_id", "") or "")
            if not track_id and len(track_by_id) == 1:
                track_id = next(iter(track_by_id))
            entries_by_track.setdefault(track_id, []).append(entry)

    failed_track_count = 0
    for track_id, track_entries in entries_by_track.items():
        parent_track = track_by_id.get(track_id)
        failure: Optional[str] = None
        try:
            if parent_track is None:
                raise MigrationTargetError("Entry has no unambiguous parent Track")
            for entry in track_entries:
                await _persist_entry_status(entry, "running")
            for op in declared_ops:
                handler = _OP_HANDLERS.get(str(op.get("op") or ""))
                if handler is None:
                    raise RuntimeError("Unrecognized migration operation")
                log: Dict[str, Any] = {
                    "op": op["op"],
                    "mutated_entries": [],
                    "errors": [],
                    "pending_manual_review": [],
                }
                await handler(track=parent_track, op=op, log=log)
                mutated_entry_ids.update(
                    str(entry_id) for entry_id in log["mutated_entries"]
                )
                if log["errors"]:
                    raise RuntimeError(
                        "; ".join(str(e.get("reason") or e) for e in log["errors"][:3])
                    )
                if log["pending_manual_review"]:
                    raise RuntimeError("Migration requires manual review")
        except Exception as exc:  # isolate one Track from siblings
            failure = str(exc)[:500]
            logger.warning("migration runner — track %s failed: %s", track_id, exc)

        # Operations persist their own Entry instances. Re-read graph-owned
        # rows before writing metadata so old snapshots cannot undo their
        # changes or recreate a missing Entry.
        current_by_id: Dict[str, Entry] = {}
        if parent_track is not None and track_entries:
            try:
                current_entries = await parent_track.nodes(
                    edge=[CONTAINS], node=["Entry"]
                )
                current_by_id = {entry.id: entry for entry in current_entries}
                if set(current_by_id) != {entry.id for entry in track_entries}:
                    failure = failure or "Migration targets changed before completion"
            except Exception:
                failure = (
                    failure or "Could not confirm migration targets after operations"
                )
                logger.exception(
                    "Migration completion read failed for track %s", track_id
                )

        for entry in track_entries:
            current = current_by_id.get(entry.id)
            if current is None:
                failed_total += 1
                failure = failure or "Migration target unavailable at completion"
                continue
            status = "failed" if failure else "complete"
            try:
                await _persist_entry_status(current, status, failure)
                # Reflect only acknowledged state on the original snapshot.
                entry.migration_status = current.migration_status
                entry.migration_error = current.migration_error
            except MigrationStatePersistenceError:
                failed_total += 1
                failure = failure or "Could not persist completion status"
                logger.exception("Migration completion status failed for %s", entry.id)
                continue
            if status == "failed":
                failed_total += 1
        if failure:
            failed_track_count += 1

    # CP-level rollup
    final_status = await rollup_cp_status(
        published_cp=published_cp,
        affected_entries=affected_entries,
        failed_track_count=failed_track_count,
    )

    # Single audit emit on runner completion — covers the full lifecycle via
    # details.state per locked decision #5.
    try:
        await emit_change_event(
            actor_kind="system",
            actor_id="migration_runner",
            action="migration.run",  # type: ignore[arg-type]
            resource_type="OperationalModel",
            resource_id=published_cp.id,
            before=None,
            after={"migration_status": final_status},
            scope=f"operational_model:{published_cp.id}",
            details={
                "state": final_status,
                "mutated_entry_count": len(mutated_entry_ids),
                "failed_entry_count": failed_total,
                "failed_track_count": failed_track_count,
                "affected_entry_count": len(affected_entries),
                "ops_applied": ops_applied,
            },
        )
    except Exception as exc:  # noqa: BLE001 — audit best-effort
        logger.warning("migration runner — emit_change_event failed: %s", exc)
    return {
        "status": final_status,
        "mutated_entry_count": len(mutated_entry_ids),
        "failed_entry_count": failed_total,
        "failed_track_count": failed_track_count,
        "affected_entry_count": len(affected_entries),
    }


def _manifest_fingerprint(manifest: Dict[str, Any]) -> str:
    """Stable identity for the exact migration contract queued for execution."""
    encoded = json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def resolve_migration_work_scope(
    published_cp: OperationalModel,
) -> tuple[str, str, str]:
    """Resolve durable work scope from a profile's App or Track attachment.

    App-attached profiles retain ``app_id`` as a fast path. Track-attached
    profiles intentionally do not duplicate their Track's workspace onto the
    profile, so resolve that structural owner before queuing durable work.
    """
    workspace_id = str(getattr(published_cp, "workspace_id", "") or "")
    app_id = str(getattr(published_cp, "app_id", "") or "")
    definition_id = ""

    from app.models.edges import CONTAINS
    from app.models.nodes import App, Track

    if app_id:
        app_node = await App.get(app_id)
        if app_node is None:
            raise RuntimeError("migration profile App no longer exists")
        app_workspace_id = str(getattr(app_node, "workspace_id", "") or "")
        if workspace_id and app_workspace_id and workspace_id != app_workspace_id:
            raise RuntimeError("migration profile/App workspace mismatch")
        workspace_id = app_workspace_id or workspace_id
        definition_id = str(getattr(app_node, "active_definition_id", "") or "")
    elif not workspace_id:
        attached_tracks = await Track.find(
            {"context.attached_operational_model_id": published_cp.id}
        )
        if len(attached_tracks) > 1:
            raise RuntimeError("migration profile is attached to multiple Tracks")
        if attached_tracks:
            track = attached_tracks[0]
            workspace_id = str(getattr(track, "workspace_id", "") or "")
            parent_apps = await track.nodes(
                edge=[CONTAINS], direction="in", node=["WorkspaceApp"], limit=2
            )
            if len(parent_apps) > 1:
                raise RuntimeError("migration Track belongs to multiple Apps")
            if parent_apps:
                app_node = parent_apps[0]
                app_id = str(getattr(app_node, "id", "") or "")
                app_workspace_id = str(getattr(app_node, "workspace_id", "") or "")
                if (
                    workspace_id
                    and app_workspace_id
                    and workspace_id != app_workspace_id
                ):
                    raise RuntimeError("migration Track/App workspace mismatch")
                workspace_id = app_workspace_id or workspace_id
                definition_id = str(getattr(app_node, "active_definition_id", "") or "")
    if not workspace_id:
        raise RuntimeError("migration profile has no workspace scope")
    return workspace_id, app_id, definition_id


async def _migration_work_scope(
    published_cp: OperationalModel,
) -> tuple[str, str, str]:
    """Backward-compatible private alias for existing migration callers."""
    return await resolve_migration_work_scope(published_cp)


async def enqueue_migration_work(
    *,
    published_cp: OperationalModel,
    compiled_manifest: Dict[str, Any],
    actor_id: Optional[str],
    retry_of_work_item_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist a restart-safe migration plan and return its public tracker.

    A recovery must be a new durable WorkItem.  Reusing the initial
    fingerprint-only idempotency key would return its terminal failed record
    and leave the Operational Model marked queued with no claimable work.
    The prior item remains immutable evidence and becomes the new item's
    parent.  A legacy failure has no durable parent, so it receives a fresh
    recovery token instead.
    """
    from app.agentive.services.work_items import enqueue_work_item

    workspace_id, app_id, definition_id = await resolve_migration_work_scope(
        published_cp
    )
    principal_id = str(actor_id or "system:migration").strip()
    if not principal_id:
        raise RuntimeError("migration actor is required")
    fingerprint = _manifest_fingerprint(compiled_manifest)
    recovery_parent = str(retry_of_work_item_id or "").strip()
    idempotency_key = f"migration:{published_cp.id}:{fingerprint}"
    if recovery_parent:
        idempotency_key += f":retry:{recovery_parent}"
    elif retry_of_work_item_id == "":
        # The endpoint only supplies the explicit empty sentinel for a
        # pre-durable legacy failure. A fresh nonce prevents that terminal
        # state from being reattached on every recovery request.
        idempotency_key += f":retry:legacy:{uuid4().hex}"
    # Publish the blocking state before exposing claimable work. Saving
    # "queued" afterwards can overwrite a fast worker's terminal status.
    previous_status = str(
        getattr(published_cp, "migration_status", "complete") or "complete"
    )
    await persist_profile_status(published_cp, "queued")
    work = await enqueue_work_item(
        kind="migration",
        origin="operational_model",
        principal_id=principal_id,
        workspace_id=workspace_id,
        idempotency_key=idempotency_key,
        input_payload={
            "operational_model_id": published_cp.id,
            "manifest_fingerprint": fingerprint,
        },
        plan_revision=str(getattr(published_cp, "version_number", "") or fingerprint),
        plan={"kind": "migration", "operational_model_id": published_cp.id},
        precommit_draft={"manifest_fingerprint": fingerprint},
        remaining_obligations=[
            {
                "kind": "migration_completion",
                "operational_model_id": published_cp.id,
                "explanation": "Await durable migration work completion.",
            }
        ],
        app_id=app_id or None,
        definition_id=definition_id or None,
        parent_work_item_id=recovery_parent or None,
    )
    status = str(getattr(work, "status", "queued") or "queued")
    # Idempotent enqueue may return an existing terminal item. Do not leave
    # the profile queued forever, or infer completion from an older item
    # whose corresponding profile state was not durably complete.
    if status == "succeeded":
        terminal = "complete" if previous_status == "complete" else "failed"
        await persist_profile_status(published_cp, terminal)
        if terminal == "failed":
            status = "failed"
    elif status in {"failed", "cancelled", "expired", "dead_letter"}:
        await persist_profile_status(published_cp, "failed")
    return {
        "status": status,
        "work_item_id": work.work_item_id,
        "affected_entry_count": None,
    }


async def _prepare_and_run_migration(
    *,
    published_cp: OperationalModel,
    compiled_manifest: Dict[str, Any],
    actor_id: Optional[str],
) -> Dict[str, Any]:
    """Establish a complete durable target snapshot before any mutations."""
    await persist_profile_status(published_cp, "in_progress")
    entries: List[Entry] = []
    target_count: Optional[int] = None
    try:
        targets = await _collect_migration_targets(published_cp)
        entries = [entry for group in targets[1].values() for entry in group]
        target_count = len(entries)
        await mark_entries_pending(entries)
    except (MigrationTargetError, MigrationStatePersistenceError):
        # Leave acknowledged pending rows visible for explicit recovery. A
        # preparation failure never starts an operation on any Track.
        await persist_profile_status(published_cp, "failed")
        logger.exception("Migration preparation failed for %s", published_cp.id)
        try:
            await emit_change_event(
                actor_kind="system",
                actor_id="migration_runner",
                action="migration.run",  # type: ignore[arg-type]
                resource_type="OperationalModel",
                resource_id=published_cp.id,
                before=None,
                after={"migration_status": "failed"},
                scope=f"operational_model:{published_cp.id}",
                details={
                    "state": "failed",
                    "failure_stage": "preparation",
                    "failed_entry_count": target_count,
                    "affected_entry_count": target_count,
                    "mutated_entry_count": 0,
                },
            )
        except Exception:
            logger.exception("Could not emit migration preparation failure")
        return {
            "status": "failed",
            "affected_entry_count": target_count,
            "failed_entry_count": target_count,
            "mutated_entry_count": 0,
        }
    return await _async_migration_runner(
        published_cp=published_cp,
        compiled_manifest=compiled_manifest,
        affected_entries=entries,
        actor_id=actor_id,
        targets=targets,
    )


async def execute_migration_work_item(
    *,
    published_cp: OperationalModel,
    expected_manifest_fingerprint: str,
    actor_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Run a claimed durable migration against the exact queued manifest."""
    compiled_manifest = dict(getattr(published_cp, "manifest", None) or {})
    actual_fingerprint = _manifest_fingerprint(compiled_manifest)
    try:
        if actual_fingerprint != expected_manifest_fingerprint:
            from app.schemas.agentive.work import WorkError

            await persist_profile_status(published_cp, "failed")
            raise WorkError(
                "work.definition_stale",
                "migration profile changed after it was queued; publish a new migration plan",
            )
        return await _prepare_and_run_migration(
            published_cp=published_cp,
            compiled_manifest=compiled_manifest,
            actor_id=actor_id,
        )
    except MigrationStatePersistenceError as exc:
        from app.schemas.agentive.work import WorkError

        # Never acknowledge successful WorkItem completion without a positive
        # durable profile write. The existing bounded retry policy owns recovery.
        raise WorkError(
            "work.transient_migration_state",
            "Migration state persistence was not confirmed; retry required",
        ) from exc


async def run_migration_async(
    *,
    published_cp: OperationalModel,
    compiled_manifest: Dict[str, Any],
    actor_id: Optional[str] = None,
    await_runner: bool = False,
    retry_of_work_item_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Queue migration work; retain direct execution only for focused tests.

    Production calls persist a WorkItem before returning. A process restart
    therefore leaves recoverable queued/running work, rather than an orphaned
    event-loop task.
    """
    if not await_runner:
        enqueue_kwargs: Dict[str, Any] = {
            "published_cp": published_cp,
            "compiled_manifest": compiled_manifest,
            "actor_id": actor_id,
        }
        if retry_of_work_item_id is not None:
            enqueue_kwargs["retry_of_work_item_id"] = retry_of_work_item_id
        return await enqueue_migration_work(**enqueue_kwargs)

    result = await _prepare_and_run_migration(
        published_cp=published_cp,
        compiled_manifest=compiled_manifest,
        actor_id=actor_id,
    )
    return {
        "status": result["status"],
        "affected_entry_count": result["affected_entry_count"],
    }
