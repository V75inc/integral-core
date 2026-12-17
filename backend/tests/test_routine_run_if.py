"""Synthetic routine-condition checks, with no live App or connector calls."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock

import pytest

import app.api  # noqa: F401 - the app's import order
from app.services import routine_task_scheduler as scheduler
from app.services import workspace_tools

TASK = SimpleNamespace(
    id="r1",
    user_id="u1",
    workspace_id="w1",
    source_app_id="a1",
    source_schedule_key="daily",
    run_if_tool="demo_pending",
    delivery_mode="agent",
    source_staging_token="",
    status="active",
    updated_at="revision-1",
    awaits_app_schedule_thread=True,
)


@pytest.mark.parametrize(
    "result,idle",
    [
        ({"count": 0}, True),
        ({"count": 2}, False),
        (RuntimeError("offline"), True),
        (None, True),
        ({}, True),
        ({"count": "2"}, True),
        ({"count": True}, True),
    ],
)
async def test_condition_report_is_bounded_and_exact(monkeypatch, result, idle):
    async def read(**kwargs):
        if isinstance(result, Exception):
            raise result
        return result

    dispatch = AsyncMock(side_effect=read)
    monkeypatch.setattr(workspace_tools, "invoke_scheduled_app_read", dispatch)
    assert await scheduler._nothing_to_do(TASK) is idle
    dispatch.assert_awaited_once_with(
        user_id="u1",
        workspace_id="w1",
        app_id="a1",
        tool_key="demo_pending",
        admit_dispatch=ANY,
    )


@pytest.mark.parametrize("idle", [True, False])
async def test_examine_condition_after_admission_before_preparing_turn(
    monkeypatch, idle
):
    events = []

    async def admit(task):
        events.append("admit")
        return task, None

    async def examine(task):
        events.append("read")
        return idle

    async def prepare(task, *, condition_checked=False):
        assert condition_checked
        events.append("prepare")
        return None, None

    monkeypatch.setattr(scheduler, "_authorized_condition", admit)
    monkeypatch.setattr(scheduler, "_nothing_to_do", examine)
    monkeypatch.setattr(scheduler, "_prepare_scheduled_run", prepare)
    await scheduler._execute_run(TASK)
    assert events == (["admit", "read"] if idle else ["admit", "read", "prepare"])


async def test_condition_slot_uses_current_routine_admission(monkeypatch):
    from app.agentive.services import routine_state

    @asynccontextmanager
    async def locked(routine_id, *, principal_id):
        assert (routine_id, principal_id) == ("r1", "u1")
        yield TASK

    gate = AsyncMock(return_value="source App is unavailable")
    pause = AsyncMock()
    reader = AsyncMock()
    monkeypatch.setattr(routine_state, "locked_routine", locked)
    monkeypatch.setattr(scheduler, "_permission_gate", gate)
    monkeypatch.setattr(scheduler, "_auto_pause", pause)
    monkeypatch.setattr(scheduler, "_nothing_to_do", reader)
    await scheduler._execute_run(TASK)
    gate.assert_awaited_once_with(TASK, allow_pending_app_thread=True)
    pause.assert_awaited_once_with(TASK, reason="source App is unavailable")
    reader.assert_not_awaited()


async def test_no_condition_keeps_ordinary_preparation(monkeypatch):
    prepare = AsyncMock(return_value=(None, None))
    reader = AsyncMock()
    monkeypatch.setattr(scheduler, "_prepare_scheduled_run", prepare)
    monkeypatch.setattr(scheduler, "_nothing_to_do", reader)
    task = SimpleNamespace(**{**vars(TASK), "run_if_tool": ""})
    await scheduler._execute_run(task)
    prepare.assert_awaited_once_with(task)
    reader.assert_not_awaited()


@pytest.mark.parametrize("change", [None, "paused", "cancelled", "edited", "removed"])
async def test_final_routine_dispatch_after_app_tool_checks(monkeypatch, change):
    from app.agentive.services import routine_state
    from app.models.nodes import App
    from app.services import entitlements, permissions

    app = SimpleNamespace(
        workspace_id="w1", lifecycle_state="active", installed_package_slug="reports"
    )
    spec = {
        "_bundle_slug": "reports",
        "side_effects": "read_only",
        "handler_ref": "reports:pending_count",
        "agent_callable": True,
    }
    monkeypatch.setattr(App, "get", AsyncMock(return_value=app))
    role = AsyncMock(return_value="viewer")
    monkeypatch.setattr(permissions, "resolve_role", role)
    monkeypatch.setattr(entitlements, "require_installed_app_entitlement", AsyncMock())
    monkeypatch.setattr(workspace_tools, "lookup_workspace_tool", lambda *_: spec)
    locked_open = False
    current = TASK
    events = []

    async def check_access(**kwargs):
        nonlocal current
        events.append("check tool access")
        if change in ("paused", "cancelled"):
            current = SimpleNamespace(**{**vars(TASK), "status": change})
        elif change == "edited":
            current = SimpleNamespace(**{**vars(TASK), "instruction": "New report"})
        elif change == "removed":
            current = None

    @asynccontextmanager
    async def locked(routine_id, *, principal_id):
        nonlocal locked_open
        assert (routine_id, principal_id) == ("r1", "u1")
        events.append("check routine")
        locked_open = True
        try:
            yield current
        finally:
            locked_open = False

    access = AsyncMock(side_effect=check_access)
    monkeypatch.setattr(workspace_tools, "require_workspace_tool_access", access)
    monkeypatch.setattr(routine_state, "locked_routine", locked)

    async def run(selected, payload, ctx):
        events.append("read App report")
        assert not locked_open
        assert selected is spec
        assert payload == {}
        assert (ctx.user_id, ctx.workspace_id, ctx.app_id, ctx.read_only) == (
            "u1",
            "w1",
            "a1",
            True,
        )
        return {"count": 1}

    dispatch = AsyncMock(side_effect=run)
    monkeypatch.setattr(workspace_tools, "run_tool", dispatch)
    assert await scheduler._nothing_to_do(TASK) is (change is not None)
    role.assert_awaited_once_with("u1", "app", "a1")
    access.assert_awaited_once_with(user_id="u1", workspace_id="w1", spec=spec)
    assert events[:2] == ["check tool access", "check routine"]
    if change is None:
        assert events[2:] == ["read App report"]
        dispatch.assert_awaited_once()
    else:
        dispatch.assert_not_awaited()


async def test_condition_edit_defers_the_slot_without_preparing_new_chat(monkeypatch):
    from app.agentive.services import routine_state

    current = SimpleNamespace(
        **{**vars(TASK), "run_if_tool": "new_pending_count", "updated_at": "revision-2"}
    )

    @asynccontextmanager
    async def locked(*args, **kwargs):
        yield current

    monkeypatch.setattr(routine_state, "locked_routine", locked)
    assert await scheduler._prepare_scheduled_run(TASK, condition_checked=True) == (
        None,
        None,
    )


def test_condition_is_part_of_reviewed_run_identity():
    from app.agentive.services.routine_mandate import routine_mandate_fingerprint

    assert routine_mandate_fingerprint({}) == routine_mandate_fingerprint(
        {"run_if_tool": ""}
    )
    assert routine_mandate_fingerprint(
        {"run_if_tool": "pending_count"}
    ) != routine_mandate_fingerprint({"run_if_tool": "other_count"})
