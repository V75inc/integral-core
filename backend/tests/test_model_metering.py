"""Unit proofs for the Core model-metering consumer contract."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.agentive.harness.contracts import (
    HarnessExecutionScope,
    ModelUsageObservation,
    PhysicalModelRequest,
)
from app.agentive.harness.jvspatial_store import HarnessPersistenceError
from app.agentive.harness.model_metering import project_metered_calls

pytestmark = pytest.mark.unit


def intent():
    return PhysicalModelRequest(
        request_id="request",
        scope=HarnessExecutionScope(
            tenant_id="ws",
            workspace_id="ws",
            principal_id="private-principal",
            thread_id="private-conversation",
            session_id="private-session",
            run_id="run",
            permission_revision="1",
            capability_version="1",
        ),
        provider="provider",
        model="model",
        attempt=1,
        credential_source="platform",
        credential_ref="private-credential-ref",
        outcome="dispatch_intent",
        dispatched_at=datetime(2026, 12, 13, tzinfo=UTC),
    )


def test_replay_and_late_usage_replace_same_call_without_private_fields():
    dispatch = intent()
    [pending] = project_metered_calls([dispatch], workspace_id="ws")
    assert pending.input_tokens is pending.cost_usd is None
    assert not pending.cost_complete
    reply = dispatch.model_copy(
        update={
            "outcome": "responded",
            "observed_at": dispatch.dispatched_at + timedelta(seconds=1),
            "usage": ModelUsageObservation(
                input_tokens=22,
                output_tokens=0,
                provider_cost_usd=Decimal("0.002"),
                cost_source="litellm_calculated",
                complete=True,
            ),
        }
    )
    [resolved] = project_metered_calls([reply, dispatch, reply], workspace_id="ws")
    assert resolved.call_key == pending.call_key
    assert (resolved.input_tokens, resolved.output_tokens) == (22, 0)
    assert resolved.cost_usd == Decimal("0.002")
    assert resolved.cost_source == "litellm_calculated"
    assert resolved.token_usage_complete and resolved.cost_complete
    assert "private-" not in resolved.model_dump_json()


def test_projection_rejects_wrong_workspace_or_changed_credential_attribution():
    dispatch = intent()
    with pytest.raises(HarnessPersistenceError):
        project_metered_calls([dispatch], workspace_id="another-workspace")
    conflicting = dispatch.model_copy(update={"credential_ref": "different"})
    with pytest.raises(HarnessPersistenceError):
        project_metered_calls([dispatch, conflicting], workspace_id="ws")


def test_failed_request_with_usage_retains_cost_but_stays_incomplete():
    dispatch = intent()
    failed = dispatch.model_copy(
        update={
            "outcome": "failed",
            "observed_at": dispatch.dispatched_at + timedelta(seconds=1),
            "usage": ModelUsageObservation(
                input_tokens=22,
                provider_cost_usd=Decimal("0.001"),
                cost_source="provider_response",
                complete=False,
            ),
        }
    )
    [fact] = project_metered_calls([failed, dispatch], workspace_id="ws")
    assert fact.outcome == "failed"
    assert fact.cost_usd == Decimal("0.001")
    assert fact.output_tokens is None and not fact.cost_complete


def test_cached_prompt_tokens_are_a_subset_of_the_final_snapshot():
    dispatch = intent()
    early = dispatch.model_copy(
        update={
            "outcome": "outcome_unknown",
            "observed_at": dispatch.dispatched_at + timedelta(seconds=1),
            "usage": ModelUsageObservation(
                input_tokens=900,
                cached_input_tokens=700,
                cost_source="unavailable",
                complete=False,
            ),
        }
    )
    final = dispatch.model_copy(
        update={
            "outcome": "responded",
            "observed_at": dispatch.dispatched_at + timedelta(seconds=2),
            "usage": ModelUsageObservation(
                input_tokens=1_000,
                cached_input_tokens=800,
                output_tokens=200,
                cost_source="unavailable",
                complete=True,
            ),
        }
    )
    [fact] = project_metered_calls([early, final, dispatch, final], workspace_id="ws")
    assert (fact.input_tokens, fact.cached_input_tokens, fact.output_tokens) == (
        1_000,
        800,
        200,
    )
    assert fact.cost_usd is None and not fact.cost_complete

    impossible = final.model_copy(
        update={"usage": final.usage.model_copy(update={"cached_input_tokens": 1_001})}
    )
    [fact] = project_metered_calls([early, impossible, dispatch], workspace_id="ws")
    assert fact.input_tokens == 1_000 and fact.cached_input_tokens is None


def test_web_chat_attribution_is_bound_to_route_and_excludes_raw_identifiers():
    from app.agentive.harness.model_metering import (
        bind_public_web_chat_metering,
        current_public_web_chat_metering,
    )

    def scope(event="private-event", provision="private-provision"):
        return bind_public_web_chat_metering(
            workspace_id="ws",
            profile_key="tris",
            provision_id=provision,
            visitor_id="private-visitor",
            event_id=event,
        )

    def current():
        return current_public_web_chat_metering(workspace_id="ws", profile_key="tris")

    assert current() is None
    with scope():
        original = current()
        with pytest.raises(HarnessPersistenceError):
            current_public_web_chat_metering(workspace_id="other", profile_key="tris")
        with pytest.raises(HarnessPersistenceError):
            current_public_web_chat_metering(workspace_id="ws", profile_key="other")
        with scope("next-event"):
            assert original.user_key == current().user_key
            assert original.interaction_key != current().interaction_key
        assert current() == original
        with scope(provision="another-widget"):
            assert original.user_key != current().user_key
        dispatch = intent()
        attributed_scope = HarnessExecutionScope.model_validate(
            {
                **dispatch.scope.model_dump(),
                "connection_audience": "public",
                "connection_scope_key": "a" * 64,
                "public_web_chat_metering": original,
            }
        )
        dispatch = dispatch.model_copy(update={"scope": attributed_scope})
        [row] = project_metered_calls([dispatch, dispatch], workspace_id="ws")
        assert row.web_chat == original
        assert "private-" not in row.model_dump_json()
    assert current() is None
    with scope():
        assert current() == original
