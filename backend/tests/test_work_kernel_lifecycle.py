"""Work-kernel lifecycle posture (Task 10)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from app.agentive.services import work_lifecycle


@pytest.mark.asyncio
async def test_mongo_rejected_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production still refuses an unsupported durable store."""
    monkeypatch.setenv("JVSPATIAL_DB_TYPE", "mongo")
    monkeypatch.setattr(work_lifecycle, "_is_dev_boot", lambda: False)
    with pytest.raises(work_lifecycle.WorkKernelBootError, match="Mongo"):
        await work_lifecycle.assert_work_kernel_store_posture()


@pytest.mark.asyncio
async def test_sqlite_allowed_in_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    """Development retains single-process store compatibility."""
    monkeypatch.setenv("JVSPATIAL_DB_TYPE", "sqlite")
    monkeypatch.setattr(work_lifecycle, "_is_dev_boot", lambda: True)
    await work_lifecycle.assert_work_kernel_store_posture()


@pytest.mark.asyncio
async def test_startup_recovery_runs() -> None:
    """The unchanged recovery service remains callable."""
    report = await work_lifecycle.run_startup_recovery()
    assert report.expired >= 0
    assert report.reclaimed >= 0


@pytest.mark.asyncio
async def test_http_startup_does_not_wait_for_recovery(monkeypatch) -> None:
    """Blocked recovery cannot hold HTTP startup or start workers early."""
    entered = asyncio.Event()
    release = asyncio.Event()

    async def recover():
        entered.set()
        await release.wait()

    monkeypatch.setattr(work_lifecycle, "assert_work_kernel_store_posture", AsyncMock())
    monkeypatch.setattr(work_lifecycle, "_recover_work_kernel", recover)
    start_workers = Mock()
    monkeypatch.setattr(work_lifecycle, "_start_workers", start_workers)
    monkeypatch.setattr(work_lifecycle, "_kernel_status", "not_started")
    tasks = []
    try:
        await asyncio.wait_for(work_lifecycle.start_work_kernel_background(tasks), 1)
        await asyncio.wait_for(entered.wait(), 1)
        assert work_lifecycle.work_kernel_status() == "recovering"
        assert len(tasks) == 1
        start_workers.assert_not_called()
        release.set()
        await asyncio.wait_for(tasks[0], 1)
        assert work_lifecycle.work_kernel_status() == "ready"
        start_workers.assert_called_once_with(tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_store_failure_still_blocks_http_startup(monkeypatch) -> None:
    """Required store validation remains a synchronous startup gate."""
    monkeypatch.setattr(
        work_lifecycle,
        "assert_work_kernel_store_posture",
        AsyncMock(side_effect=work_lifecycle.WorkKernelBootError("missing CAS")),
    )
    monkeypatch.setattr(work_lifecycle, "_kernel_status", "not_started")
    tasks = []
    with pytest.raises(work_lifecycle.WorkKernelBootError, match="missing CAS"):
        await work_lifecycle.start_work_kernel_background(tasks)
    assert tasks == []
    assert work_lifecycle.work_kernel_status() == "not_started"


@pytest.mark.asyncio
async def test_production_recovery_failure_never_starts_workers(monkeypatch) -> None:
    """Failed production recovery leaves dispatch closed and exposes failure."""
    from app.agentive.services import work_outbox
    from app.services import resident_assignment_execution
    from app.services.app_operations import event_outbox

    monkeypatch.setattr(work_lifecycle, "assert_work_kernel_store_posture", AsyncMock())
    monkeypatch.setattr(work_lifecycle, "_is_dev_boot", lambda: False)
    monkeypatch.setattr(work_lifecycle, "_kernel_status", "not_started")
    monkeypatch.setattr(work_outbox, "reconcile_missing_outbox_facts", AsyncMock())
    monkeypatch.setattr(event_outbox, "deliver_pending_cleanup_events", AsyncMock())
    monkeypatch.setattr(
        resident_assignment_execution,
        "deliver_resident_assignment_approvals",
        AsyncMock(),
    )
    monkeypatch.setattr(
        work_lifecycle,
        "run_startup_recovery",
        AsyncMock(side_effect=RuntimeError("store offline")),
    )
    start_workers = Mock()
    monkeypatch.setattr(work_lifecycle, "_start_workers", start_workers)
    tasks = []
    await work_lifecycle.start_work_kernel_background(tasks)
    await asyncio.wait_for(tasks[0], 1)
    assert work_lifecycle.work_kernel_status() == "failed"
    start_workers.assert_not_called()


@pytest.mark.asyncio
async def test_shutdown_cancels_recovery_without_starting_workers(monkeypatch) -> None:
    """Shutdown drains recovery before it can spawn dispatch loops."""
    entered = asyncio.Event()
    cancelled = asyncio.Event()

    async def recover():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(work_lifecycle, "assert_work_kernel_store_posture", AsyncMock())
    monkeypatch.setattr(work_lifecycle, "_recover_work_kernel", recover)
    monkeypatch.setattr(work_lifecycle, "_kernel_status", "not_started")
    start_workers = Mock()
    monkeypatch.setattr(work_lifecycle, "_start_workers", start_workers)
    tasks = []
    await work_lifecycle.start_work_kernel_background(tasks)
    await asyncio.wait_for(entered.wait(), 1)
    tasks[0].cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert cancelled.is_set()
    assert work_lifecycle.work_kernel_status() == "stopped"
    start_workers.assert_not_called()


@pytest.mark.asyncio
async def test_periodic_recovery_does_not_immediately_repeat_full_history(monkeypatch):
    """The first periodic pass uses a recent window after startup recovery."""
    from app.agentive.services import work_recovery

    recover = AsyncMock(side_effect=asyncio.CancelledError())
    monkeypatch.setattr(work_recovery, "run_recovery_pass", recover)
    with pytest.raises(asyncio.CancelledError):
        await work_lifecycle._recovery_loop()
    assert recover.call_args.kwargs["reconcile_updated_since"] is not None
