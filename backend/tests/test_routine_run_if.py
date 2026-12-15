"""A schedule with ``run_if_tool`` starts no agent turn when the tool reports no work."""

from types import SimpleNamespace

import pytest

import app.api  # noqa: F401 - the app's own import order; workspace_tools alone is circular
from app.services import routine_task_scheduler as scheduler
from app.services import workspace_tools

TASK = SimpleNamespace(
    id="r1", user_id="u1", workspace_id="w1", run_if_tool="demo_pending"
)


def answer(monkeypatch, result):
    calls = []

    async def invoke(**kwargs):
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(workspace_tools, "invoke_workspace_tool", invoke)
    return calls


@pytest.mark.parametrize(
    "result,idle",
    [
        ({"count": 0}, True),
        ({"count": 2}, False),
        (RuntimeError("no"), True),
        ({}, True),
    ],
)
async def test_the_tool_decides(monkeypatch, result, idle):
    calls = answer(monkeypatch, result)
    assert await scheduler._nothing_to_do(TASK) is idle
    assert calls[0]["tool_key"] == "demo_pending" and calls[0]["user_id"] == "u1"


async def test_without_a_check_it_always_runs(monkeypatch):
    calls = answer(monkeypatch, {"count": 0})
    task = SimpleNamespace(**{**vars(TASK), "run_if_tool": ""})
    assert await scheduler._nothing_to_do(task) is False and not calls


async def test_an_idle_slot_never_reaches_the_thread_or_the_agent(monkeypatch):
    answer(monkeypatch, {"count": 0})

    async def must_not_run(task):
        raise AssertionError("a turn was prepared")

    monkeypatch.setattr(scheduler, "_prepare_scheduled_run", must_not_run)
    await scheduler._execute_run(TASK)
