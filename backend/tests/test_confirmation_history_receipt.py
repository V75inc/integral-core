"""Read-only reconciliation of a normally resolved proposal."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.agentive import staging_store


@pytest.mark.asyncio
async def test_current_conversation_receives_terminal_state_without_effect_details(
    monkeypatch,
):
    now = datetime.now(timezone.utc)
    record = SimpleNamespace(
        user_id="principal",
        workspace_id="workspace",
        conversation_id="conversation",
        state="revoked",
        kind="create_entry",
        retained_until=(now + timedelta(hours=1)).isoformat(),
        created_at=now.isoformat(),
        expires_at=now.isoformat(),
        resolved_at=now.isoformat(),
        superseded_by=None,
    )

    async def get(_identifier):
        return record

    monkeypatch.setattr(staging_store.StagingDecisionRecord, "get", get)
    monkeypatch.setattr(
        "app.services.app_operations.transaction_scope.graph_transaction_available",
        lambda: False,
    )
    receipt = await staging_store.load_decision_state(
        "proposal",
        "principal",
        workspace_id="workspace",
        conversation_id="conversation",
    )
    assert receipt["state"] == "revoked"
    assert receipt["decision_state_only"] is True
    assert "payload" not in receipt
    assert "execute_result" not in receipt
