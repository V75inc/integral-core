"""Bounded, content-free agent comparison for a private Analytics installation."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from statistics import median
from types import SimpleNamespace

from jvspatial.db import get_database_manager
from jvspatial.db.postgres import PostgresDB

from app.agentive.harness.model_metering import (
    MeteredModelCall,
    load_metered_calls_for_authorized_run,
    replay_web_chat_metering,
)
from app.agentive.services.execution_runs import AgentRun
from app.agentive.services.web_chat_analytics import replay_completed_interactions
from app.agentive.services.web_chat_metering_subscription import require_subscription
from app.models.nodes import ChatThread

_MAX_RUNS = 200
_MAX_PAGES = 12
_PAGE_SIZE = 100
_WINDOW = timedelta(hours=24)
_NATIVE = "integral_native"
_ORIGINS = {"chat", "http", "interactive_chat"}
_WORKSPACE_AGENT = "workspace-assistant"


class ComparisonBudgetExceeded(RuntimeError):
    """Never report a silently truncated total."""


def _stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _usage(calls: list[MeteredModelCall]) -> dict:
    calls = list({call.call_key: call for call in calls}.values())
    token_rows = [
        c
        for c in calls
        if c.token_usage_complete
        and c.input_tokens is not None
        and c.output_tokens is not None
    ]
    price_rows = [c for c in calls if c.cost_complete and c.cost_usd is not None]
    return {
        "model_calls": len(calls),
        "token_covered_calls": len(token_rows),
        "input_tokens": sum(c.input_tokens for c in token_rows) if token_rows else None,
        "output_tokens": (
            sum(c.output_tokens for c in token_rows) if token_rows else None
        ),
        "price_covered_calls": len(price_rows),
        "estimated_cost_usd": (
            str(sum((c.cost_usd for c in price_rows), Decimal(0)))
            if calls and len(price_rows) == len(calls)
            else None
        ),
    }


def _models(calls: list[MeteredModelCall]) -> list[dict]:
    groups = defaultdict(list)
    for call in {call.call_key: call for call in calls}.values():
        groups[(call.provider, call.model)].append(call)
    return [
        {"provider": provider, "model": model, **_usage(rows)}
        for (provider, model), rows in sorted(groups.items())
    ]


async def _public(db, workspace, profile, since, until):
    calls, turns = {}, {}
    for alternating_target, load in (
        (calls, replay_web_chat_metering),
        (turns, lambda **kwargs: replay_completed_interactions(db, **kwargs)),
    ):
        cursor = None
        for _ in range(_MAX_PAGES):
            rows, next_cursor = await load(
                workspace_id=workspace,
                profile_key=profile,
                since=since,
                until=until,
                after_id=cursor,
                limit=_PAGE_SIZE,
            )
            for row in rows:
                if row.workspace_id != workspace or row.web_chat.profile_key != profile:
                    raise PermissionError("Mismatched public reporting attribution")
                key = (
                    row.call_key
                    if alternating_target is calls
                    else row.web_chat.interaction_key
                )
                if alternating_target is turns or since <= row.dispatched_at < until:
                    alternating_target[key] = row
            if not next_cursor:
                break
            if next_cursor == cursor:
                raise ComparisonBudgetExceeded
            cursor = next_cursor
        else:
            raise ComparisonBudgetExceeded
    return {
        "profile_key": profile,
        "channel": "public_web_chat",
        "public_visitors": len({r.web_chat.user_key for r in turns.values()}),
        "public_exchanges": len(turns),
        "completed_staff_runs": None,
        "median_server_ms": (
            median([row.server_ms for row in turns.values()]) if turns else None
        ),
        "median_runtime_ms": (
            median([row.runtime_ms for row in turns.values()]) if turns else None
        ),
        "models": _models(list(calls.values())),
        **_usage(list(calls.values())),
    }


async def _staff(db, workspace, actor, since, until):
    # Read only the signed-in requester's native chat runs. An Analytics role
    # does not grant ownership of other staff members' private conversations.
    fields = ["run_id", "thread_id", "status", "metadata.chat_message_id"]
    prefix = "context."
    records = await db.find_projected(
        "object",
        {
            "entity": AgentRun._entity_name(),
            "context.workspace_id": workspace,
            "context.user_id": actor,
            "context.provider_id": _NATIVE,
            "context.origin": {"$in": sorted(_ORIGINS)},
            "context.started_at": {"$gte": _stamp(since), "$lt": _stamp(until)},
        },
        fields=[prefix + field for field in fields],
        limit=_MAX_RUNS + 1,
    )
    if len(records) > _MAX_RUNS:
        raise ComparisonBudgetExceeded
    groups = defaultdict(lambda: {"successful": set(), "calls": []})
    threads = {}
    seen = set()
    for row in records:
        run_id, thread_id, status, message = (
            row.get(prefix + field) for field in fields
        )
        if not run_id or not thread_id or not message or run_id in seen:
            continue
        seen.add(run_id)
        if thread_id not in threads:
            threads[thread_id] = await ChatThread.get(thread_id)
        thread = threads[thread_id]
        if not thread or (thread.workspace_id, thread.user_id, thread.provider_id) != (
            workspace,
            actor,
            _NATIVE,
        ):
            continue
        profile = thread.agent_profile_key or _WORKSPACE_AGENT
        calls = await load_metered_calls_for_authorized_run(
            run_id=run_id,
            principal_id=actor,
            workspace_id=workspace,
            thread_id=thread_id,
        )
        measures = groups[profile]
        if status == "succeeded":
            measures["successful"].add((thread_id, message))
        measures["calls"].extend(
            c for c in calls if c.web_chat is None and since <= c.dispatched_at < until
        )
    return [
        {
            "profile_key": profile,
            "channel": "signed_in_chat",
            "public_visitors": None,
            "public_exchanges": None,
            "completed_staff_runs": len(value["successful"]),
            "models": _models(value["calls"]),
            **_usage(value["calls"]),
        }
        for profile, value in sorted(groups.items())
    ]


async def read_agent_usage_comparison(
    *, app_id: str, workspace_id: str, user_id: str
) -> dict:
    """Release totals only through the signed Analytics entitlement."""
    context = SimpleNamespace(
        actor_kind="human",
        bundle_slug="agent-analytics",
        read_only=True,
        operation_key="web_chat_metering_overview",
        app_id=app_id,
        workspace_id=workspace_id,
        user_id=user_id,
    )
    from app.middleware.permissions_cache import isolated_permissions_cache

    async def fresh_lease():
        with isolated_permissions_cache():
            return await require_subscription(context, summary_only=True)

    lease = await fresh_lease()
    db = get_database_manager().get_prime_database()
    while hasattr(db, "inner"):
        db = db.inner
    if not isinstance(db, PostgresDB):
        raise ComparisonBudgetExceeded
    until = datetime.now(timezone.utc)
    since = until - _WINDOW
    public = await _public(db, workspace_id, lease.profile_key, since, until)
    staff = await _staff(db, workspace_id, user_id, since, until)
    from app.agentive.services.profile_management import (
        record,
        thread_profile_identities,
    )

    labels = await thread_profile_identities(
        workspace_id, {row["profile_key"] for row in [public, *staff]}
    )
    profiles = await record(workspace_id)
    published = (
        profiles.profiles.get(lease.profile_key, {}).get("published")
        if profiles
        else None
    )
    if published and isinstance(published.get("name"), str):
        labels[lease.profile_key] = {"name": published["name"]}
    if await fresh_lease() != lease:
        raise PermissionError("Analytics scope changed during read")
    return {
        "from_utc": _stamp(since),
        "through_utc": _stamp(until),
        "rows": [
            {
                **row,
                "agent_name": labels.get(row["profile_key"], {}).get("name")
                or (
                    "Workspace Agent"
                    if row["profile_key"] == _WORKSPACE_AGENT
                    else (
                        "Configured public agent"
                        if row is public
                        else "Named workspace agent"
                    )
                ),
            }
            for row in [public, *staff]
        ],
    }
