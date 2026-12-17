from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agentive.harness.model_metering import MeteredModelCall
from app.agentive.services import agent_usage_comparison as report

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)
SINCE = NOW - timedelta(hours=24)


def call(key="call", cost=None, web_chat=None):
    return MeteredModelCall(
        call_key=key,
        workspace_id="workspace",
        provider="provider",
        model="model",
        credential_source=None,
        dispatched_at=NOW - timedelta(minutes=1),
        outcome="responded",
        input_tokens=180,
        output_tokens=20,
        cost_usd=cost,
        cost_source="provider_response" if cost is not None else None,
        token_usage_complete=True,
        cost_complete=cost is not None,
        web_chat=web_chat,
    )


def test_real_zero_price_is_distinct_from_incomplete_pricing():
    priced = call(cost=Decimal(0))
    assert report._usage([priced, priced]) == {
        "model_calls": 1,
        "token_covered_calls": 1,
        "input_tokens": 180,
        "output_tokens": 20,
        "price_covered_calls": 1,
        "estimated_cost_usd": "0",
    }
    mixed = report._usage([priced, call("other")])
    assert mixed["estimated_cost_usd"] is None
    assert mixed["price_covered_calls"] == 1
    assert mixed["model_calls"] == 2
    assert report._usage([])["input_tokens"] is None


def projection(run, thread, message="same-message"):
    return {
        "context.run_id": run,
        "context.thread_id": thread,
        "context.status": "succeeded",
        "context.metadata.chat_message_id": message,
    }


@pytest.mark.asyncio
async def test_staff_separates_profiles_deduplicates_admission_and_rejects_foreign_threads(
    monkeypatch,
):
    records = [
        projection("run-one", "mine"),
        projection("run-one", "mine"),
        projection("run-retry", "mine"),
        projection("run-named", "named"),
        projection("private", "foreign"),
        projection("no-message", "mine", ""),
    ]
    db = SimpleNamespace(find_projected=AsyncMock(return_value=records))
    own = dict(workspace_id="workspace", user_id="owner", provider_id="integral_native")

    async def get(thread):
        if thread == "named":
            return SimpleNamespace(**own, agent_profile_key="specialist")
        if thread == "foreign":
            return SimpleNamespace(**{**own, "user_id": "other"}, agent_profile_key="")
        return SimpleNamespace(**own, agent_profile_key="")

    monkeypatch.setattr(report.ChatThread, "get", get)
    loader = AsyncMock(side_effect=lambda **kwargs: [call(kwargs["run_id"])])
    monkeypatch.setattr(report, "load_metered_calls_for_authorized_run", loader)
    rows = await report._staff(db, "workspace", "owner", SINCE, NOW)
    lookup = {r["profile_key"]: r for r in rows}
    assert lookup["workspace-assistant"]["completed_staff_runs"] == 1
    assert lookup["workspace-assistant"]["model_calls"] == 2
    assert lookup["specialist"]["model_calls"] == 1
    assert all(
        r["public_visitors"] is None and r["public_exchanges"] is None for r in rows
    )
    assert all(
        r["channel"] == "signed_in_chat" and r["estimated_cost_usd"] is None
        for r in rows
    )
    assert {c.kwargs["run_id"] for c in loader.await_args_list} == {
        "run-one",
        "run-retry",
        "run-named",
    }
    query = db.find_projected.await_args.args[1]
    assert (
        query["context.user_id"] == "owner"
        and query["context.workspace_id"] == "workspace"
    )


@pytest.mark.asyncio
async def test_public_duplicate_pages_count_one_exchange_and_never_a_staff_run(
    monkeypatch,
):
    from app.agentive.harness.contracts import PublicWebChatMeteringScope

    web = PublicWebChatMeteringScope(
        profile_key="tris", user_key="a" * 64, interaction_key="b" * 64
    )
    fact = call(web_chat=web)
    receipt = SimpleNamespace(
        workspace_id="workspace", web_chat=web, server_ms=800, runtime_ms=550
    )
    monkeypatch.setattr(
        report,
        "replay_web_chat_metering",
        AsyncMock(side_effect=[([fact], "next"), ([fact], None)]),
    )
    monkeypatch.setattr(
        report,
        "replay_completed_interactions",
        AsyncMock(side_effect=[([receipt], "next"), ([receipt], None)]),
    )
    row = await report._public(object(), "workspace", "tris", SINCE, NOW)
    assert (row["public_visitors"], row["public_exchanges"], row["model_calls"]) == (
        1,
        1,
        1,
    )
    assert row["completed_staff_runs"] is None
    assert row["median_server_ms"] == 800 and row["median_runtime_ms"] == 550
    assert row["models"][0]["model_calls"] == 1
    assert row["models"][0]["model"] == "model"


@pytest.mark.asyncio
async def test_report_fails_closed_rather_than_presenting_partial_staff_totals():
    db = SimpleNamespace(
        find_projected=AsyncMock(return_value=[{}] * (report._MAX_RUNS + 1))
    )
    with pytest.raises(report.ComparisonBudgetExceeded):
        await report._staff(db, "workspace", "owner", SINCE, NOW)
