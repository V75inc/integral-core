"""Exact selected-route model evidence in the real disposable PostgreSQL store.

No real provider call, credential or invoice is used by this storage contract.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from jvspatial.core.context import (
    GraphContext,
    get_default_context,
    set_default_context,
)

from app.agentive.harness.contracts import (
    HarnessExecutionScope,
    PhysicalModelRequest,
    ResolvedModelRoute,
)
from app.agentive.harness.model_metering import load_metered_calls_for_authorized_run
from app.agentive.harness.model_observations import (
    _record_id,
    _scope_key,
    load_bound_model_request_observation,
    persist_model_request_observation,
)
from app.agentive.services.work_outbox import _active_database
from tests.fixtures.encryption import encrypted_model_storage

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]


@pytest.mark.parametrize("source", ["workspace_byok", "platform", "local"])
async def test_model_receipt_is_encrypted_deduplicated_and_read_from_fresh_context(
    source,
):
    identity = uuid4().hex
    scope = HarnessExecutionScope(
        tenant_id=f"receipt-ws-{identity}",
        principal_id=f"receipt-user-{identity}",
        workspace_id=f"receipt-ws-{identity}",
        thread_id=f"receipt-thread-{identity}",
        session_id=f"receipt-session-{identity}",
        run_id=f"receipt-run-{identity}",
        permission_revision="synthetic-permissions-1",
        capability_version="synthetic-tools-1",
    )
    route = ResolvedModelRoute(
        provider="ollama_chat" if source == "local" else "anthropic",
        model="synthetic-model",
        credential_source=source,
        credential_ref=f"synthetic-credential-{identity}",
        api_key="synthetic-test-key" if source == "workspace_byok" else None,
    )
    now = datetime.now(timezone.utc)
    intent = PhysicalModelRequest(
        request_id=f"receipt-request-{identity}",
        scope=scope,
        provider=route.provider,
        model=route.model,
        credential_source=route.credential_source,
        credential_ref=route.credential_ref,
        attempt=1,
        dispatched_at=now,
        observed_at=now,
        outcome="dispatch_intent",
    )
    terminal = intent.model_copy(
        update={"outcome": "responded", "observed_at": datetime.now(timezone.utc)}
    )
    await asyncio.gather(*(persist_model_request_observation(intent) for _ in range(3)))
    await asyncio.gather(
        *(persist_model_request_observation(terminal) for _ in range(3))
    )
    db = _active_database()
    for outcome in ("dispatch_intent", "responded"):
        document = await db.get(
            "object", _record_id(_scope_key(scope), intent.request_id, outcome)
        )
        assert document is not None
        assert document["context"]["payload_ciphertext"].startswith("v1:")
        assert "synthetic-test-key" not in str(document)
        assert route.credential_ref not in document["context"]["payload_ciphertext"]

    original = get_default_context()
    set_default_context(GraphContext(database=original.database))
    try:
        restored = await load_bound_model_request_observation(
            scope=scope,
            request_id=intent.request_id,
            outcome="responded",
            expected_route=route,
        )
        assert restored == terminal
        assert restored.usage is None
        [fact] = await load_metered_calls_for_authorized_run(
            run_id=scope.run_id,
            principal_id=scope.principal_id,
            workspace_id=scope.workspace_id,
            thread_id=scope.thread_id,
        )
        assert (fact.outcome, fact.model, fact.credential_source) == (
            "responded",
            route.model,
            source,
        )
        assert fact.cost_usd is None and fact.input_tokens is None
        assert route.credential_ref not in fact.model_dump_json()
        with pytest.raises(RuntimeError, match="does not match its run"):
            await load_metered_calls_for_authorized_run(
                run_id=scope.run_id,
                principal_id=scope.principal_id,
                workspace_id="another-workspace",
                thread_id=scope.thread_id,
            )
        with pytest.raises(RuntimeError, match="route mismatch"):
            await load_bound_model_request_observation(
                scope=scope,
                request_id=intent.request_id,
                outcome="responded",
                expected_route=route.model_copy(
                    update={"credential_ref": "other-credential"}
                ),
            )
        with pytest.raises(RuntimeError, match="already bound to different evidence"):
            await persist_model_request_observation(
                terminal.model_copy(update={"credential_ref": "other-credential"})
            )
        assert (
            await load_bound_model_request_observation(
                scope=scope,
                request_id=intent.request_id,
                outcome="responded",
                expected_route=route,
            )
            == terminal
        )
    finally:
        set_default_context(original)


async def test_public_web_chat_replay_is_paged_and_workspace_profile_scoped():
    from datetime import timedelta

    from app.agentive.harness.contracts import PublicWebChatMeteringScope
    from app.agentive.harness.model_metering import (
        project_metered_calls,
        replay_web_chat_metering,
    )
    from app.agentive.harness.model_observations import list_web_chat_metering_page

    now = datetime.now(timezone.utc)
    ws = f"webchat-metering-{uuid4().hex}"
    public = PublicWebChatMeteringScope(
        profile_key="tris",
        user_key="a" * 64,
        interaction_key="b" * 64,
    )
    scope = HarnessExecutionScope(
        tenant_id=ws,
        workspace_id=ws,
        principal_id="actor",
        thread_id="thread",
        session_id="session",
        run_id="run",
        permission_revision="policy",
        capability_version="v1",
        connection_scope_key="c" * 64,
        connection_audience="public",
        public_web_chat_metering=public,
    )
    dispatch = PhysicalModelRequest(
        request_id="call",
        scope=scope,
        provider="provider",
        model="model",
        attempt=1,
        outcome="dispatch_intent",
        dispatched_at=now,
        observed_at=now,
    )
    reply = dispatch.model_copy(update={"outcome": "responded"})
    for evidence in [dispatch, reply, reply]:
        await persist_model_request_observation(evidence)
    window = {"since": now - timedelta(seconds=1), "until": now + timedelta(seconds=1)}
    kwargs = {"workspace_id": ws, "profile_key": "tris", **window}
    first, cursor = await list_web_chat_metering_page(**kwargs, limit=1)
    later, final_cursor = await list_web_chat_metering_page(
        **kwargs, limit=1, after_id=cursor
    )
    assert len(first) == len(later) == 1 and cursor and final_cursor is None
    [fully_resolved], first_cursor = await replay_web_chat_metering(**kwargs, limit=1)
    [retried], end_cursor = await replay_web_chat_metering(
        **kwargs,
        limit=1,
        after_id=first_cursor,
    )
    assert first_cursor and end_cursor is None
    assert fully_resolved == retried and retried.outcome == "responded"
    [fact] = project_metered_calls(first + later + later, workspace_id=ws)
    assert fact.web_chat == public and fact.outcome == "responded"
    assert await list_web_chat_metering_page(
        **{**kwargs, "profile_key": "another"}
    ) == ([], None)
    assert await list_web_chat_metering_page(
        **{**kwargs, "workspace_id": "another"}
    ) == ([], None)
