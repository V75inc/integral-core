"""Presentation hints never grant replay or effect authority."""

from types import SimpleNamespace

import pytest

from app.agentive.services.execution_runs import RunStep
from app.agentive.work_models import WorkApproval
from app.services.chat_providers.pydantic_ai_provider import (
    _terminal_relational_read_skill,
)


@pytest.mark.asyncio
async def test_fresh_relational_nomination_rejects_uncertain_or_mixed_receipts(
    monkeypatch,
):
    """Match a scoped terminal read receipt only, never pending or mixed work."""
    scope = SimpleNamespace(principal_id="p", workspace_id="w", thread_id="t")
    previous = SimpleNamespace(
        status="failed",
        user_id="p",
        workspace_id="w",
        thread_id="t",
        provider_id="integral_native",
        work_item_id="old",
        run_id="prior",
        capability_snapshot={
            "capabilities": [
                {"name": "integral_recall_relationships", "op_class": "read"}
            ]
        },
    )
    current = SimpleNamespace(work_item_id="fresh", run_id="fresh-run")
    receipt = SimpleNamespace(
        capability_key="integral_recall_relationships",
        principal_id="p",
        workspace_id="w",
        work_item_id="old",
        capability_op_class="read",
        capability_source="core",
        status="succeeded",
        approval_ref=None,
    )
    rows = [receipt]
    pending = []

    async def steps(query):
        assert query == {"run_id": "prior"}
        return rows

    async def approvals(query):
        assert query == {"context.run_id": "prior", "context.status": "pending"}
        return pending

    monkeypatch.setattr(RunStep, "find", steps)
    monkeypatch.setattr(WorkApproval, "find", approvals)
    assert (
        await _terminal_relational_read_skill(scope, previous, current)
        == "integral-relational-recall"
    )
    assert await _terminal_relational_read_skill(scope, previous, previous) is None
    previous.status = "running"
    assert await _terminal_relational_read_skill(scope, previous, current) is None
    previous.status = "failed"
    receipt.status = "running"
    assert await _terminal_relational_read_skill(scope, previous, current) is None
    receipt.status = "succeeded"
    receipt.workspace_id = "other"
    assert await _terminal_relational_read_skill(scope, previous, current) is None
    receipt.workspace_id = "w"
    receipt.capability_op_class = "propose"
    assert await _terminal_relational_read_skill(scope, previous, current) is None
    receipt.capability_op_class = "read"
    pending.append(object())
    assert await _terminal_relational_read_skill(scope, previous, current) is None
    pending.clear()
    rows.append(
        SimpleNamespace(
            **{
                **vars(receipt),
                "capability_key": "integral_update_entry",
                "capability_op_class": "propose",
            }
        )
    )
    assert await _terminal_relational_read_skill(scope, previous, current) is None
