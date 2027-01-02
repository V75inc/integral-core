"""Characterize the legacy dispatch gap; loss is not the target contract."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, NoReturn

import pytest

from app.agentive.services import routine_state, routine_tasks
from app.services import routine_task_scheduler as scheduler


class SimulatedProcessExit(BaseException):
    """Stand in for process loss, not an error caught by the scheduler."""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("app_id", "cron", "persisted_cursor"),
    [
        ("fictional-stock", "0 9 * * *", "2026-12-27T09:00:00+00:00"),
        ("fictional-learning", "", None),
    ],
    ids=["recurring-fire-lost", "one-shot-stranded"],
)
async def test_characterize_legacy_crash_before_durable_admission(
    monkeypatch: pytest.MonkeyPatch,
    app_id: str,
    cron: str,
    persisted_cursor: str | None,
) -> None:
    """Show that the next sweep cannot rediscover the unadmitted slot."""
    # Exercise the real scheduler sweep and cron calculation. Simulate
    # persistent storage and loss of the process at the dispatch boundary.
    due_at = "2026-12-26T09:00:00+00:00"
    persisted = {"next_run_at": due_at}
    admissions: list[dict[str, Any]] = []
    routine_id = f"{app_id}-routine"

    async def find(query: dict[str, Any]) -> list[SimpleNamespace]:
        assert query == {"status": "active", "next_run_at": {"$lte": due_at}}
        cursor = persisted["next_run_at"]
        if cursor is not None and cursor <= due_at:
            return [new_routine()]
        return []

    def new_routine() -> SimpleNamespace:
        # Fresh instances approximate reloading after a restart.
        routine = SimpleNamespace(
            id=routine_id,
            app_id=app_id,
            user_id=f"{app_id}-owner",
            status="active",
            delivery_mode="agent",
            cron=cron,
            timezone="UTC",
            next_run_at=persisted["next_run_at"],
        )

        async def save() -> None:
            persisted["next_run_at"] = routine.next_run_at

        routine.save = save
        return routine

    @asynccontextmanager
    async def lock(
        task_id: str, *, principal_id: str | None
    ) -> AsyncIterator[SimpleNamespace]:
        assert task_id == routine_id
        assert principal_id is None
        yield new_routine()

    def interrupt_before_enqueue(user_id: str, task_ids: list[str]) -> NoReturn:
        assert user_id == f"{app_id}-owner"
        assert task_ids == [routine_id]
        raise SimulatedProcessExit()

    async def record_admission(**kwargs: Any) -> None:
        admissions.append(kwargs)

    monkeypatch.setattr(scheduler.RoutineTask, "find", find)
    monkeypatch.setattr(routine_state, "locked_routine", lock)
    monkeypatch.setattr(scheduler, "utc_now_iso", lambda: due_at)
    monkeypatch.setattr(scheduler, "_dispatch_batch", interrupt_before_enqueue)
    monkeypatch.setattr(routine_tasks, "enqueue_routine_turn_work", record_admission)

    with pytest.raises(SimulatedProcessExit):
        await scheduler.run_scheduler_pass()
    assert persisted["next_run_at"] == persisted_cursor
    assert not admissions

    def unexpected_dispatch(*args: Any) -> NoReturn:
        pytest.fail("Expected the legacy scheduler to have lost its due slot")

    monkeypatch.setattr(scheduler, "_dispatch_batch", unexpected_dispatch)
    assert await scheduler.run_scheduler_pass() == 0
    assert not admissions
