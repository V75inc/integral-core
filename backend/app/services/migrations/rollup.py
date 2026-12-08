"""Phase 5 Plan 05-02 — OperationalModel.migration_status rollup.

Rolls per-Entry migration_status values up into a single OperationalModel-level
status. Persists to ``published_cp.migration_status`` and returns the new
status string. Consumed by the async runner at the end of every per-Entry
pass; also exposed for callers that want to recompute without spawning the
runner.

Status semantics (locked decision §A5 / RESEARCH §"Migration tracker"):

  - ``"failed"``       — at least one Entry reports ``migration_status="failed"``
  - ``"in_progress"``  — at least one Entry reports ``"pending"`` or ``"running"``
  - ``"complete"``     — every Entry reports ``"complete"``

Reads ``Entry.migration_status`` via ``getattr`` with a ``"complete"`` default
so this works against Entry rows pre-dating the Plan 05-01 field addition
(idempotent: rows without the field are treated as ``"complete"``).
"""

from typing import List

from app.models.nodes import Entry, OperationalModel


class MigrationStatePersistenceError(RuntimeError):
    """A migration tracker state could not be durably saved."""


async def persist_profile_status(published_cp: OperationalModel, status: str) -> None:
    """Never report a new profile state unless its save succeeds."""
    previous = getattr(published_cp, "migration_status", "complete")
    published_cp.migration_status = status
    try:
        await published_cp.save()
    except Exception as exc:
        # A failed save must not leave a cached object advertising success.
        published_cp.migration_status = previous
        raise MigrationStatePersistenceError(
            "Operational Model migration status could not be saved"
        ) from exc


async def rollup_cp_status(
    *,
    published_cp: OperationalModel,
    affected_entries: List[Entry],
    failed_track_count: int = 0,
) -> str:
    """Compute and persist the CP-level status; propagate persistence failures."""
    statuses = [
        str(getattr(e, "migration_status", "complete") or "complete")
        for e in affected_entries
    ]
    if failed_track_count or any(
        s not in {"pending", "running", "complete"} for s in statuses
    ):
        new_status = "failed"
    elif any(s in {"pending", "running"} for s in statuses):
        new_status = "in_progress"
    else:
        new_status = "complete"
    await persist_profile_status(published_cp, new_status)
    return new_status
