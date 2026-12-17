"""Phase 5 Plan 05-02 — migrations subpackage.

MIG-02 + MIG-03 — async migration runner + per-Entry tracker + CP rollup +
no-migration-path reject gate. Extends
``backend/app/services/operational_model_migrations.py`` (the 9-op declarative
runner) with the publish-path automation surface. Does NOT replace the
existing runner — locked decision #2 (extension, not greenfield).

Public surface:
  - ``run_migration_async`` — called after the published schema swap. Persists
    the queued profile state before exposing claimable durable WorkItem work.
  - ``_async_migration_runner`` — executes the prepared graph-owned targets
    once per Track, including empty Tracks; refreshes Entries before final
    tracker writes so operation changes survive; emits the completion audit.
  - ``rollup_cp_status`` — returns OperationalModel migration status only
    after persistence succeeds. Unknown or failed targets cannot be reported
    complete. Persistence failures request the existing bounded worker retry.
  - ``detect_unhandled_breaks`` — cross-references manifest changes against
    declared migration operations.

Restart reconciliation leaves active leased work alone. Abandoned queued or
in-progress profiles, including empty Tracks, are marked failed for explicit
recovery. Incomplete target enumeration is never an empty successful migration;
progress reads return temporarily unavailable rather than partial counts.
Editors can inspect durable status and enqueue a child retry. Prior terminal
WorkItems remain immutable evidence.
"""

from .reject_gate import detect_unhandled_breaks
from .rollup import rollup_cp_status
from .runner import _async_migration_runner, run_migration_async

__all__ = [
    "run_migration_async",
    "_async_migration_runner",
    "rollup_cp_status",
    "detect_unhandled_breaks",
]
