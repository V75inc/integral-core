"""Bounded read of Web Chat timing metadata, not conversation history."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median

from jvspatial.db import get_database_manager
from jvspatial.db.postgres import PostgresDB

from app.agentive.connectors.web_chat_turn import WebChatTiming
from app.agentive.harness.contracts import PublicWebChatMeteringScope
from app.agentive.harness.model_observations import web_chat_metering_bucket

_MAX_ROWS = 500
_FIELDS = [
    "context.analytics_profile_key",
    "context.analytics_server_ms",
    "context.analytics_runtime_ms",
]


async def recent_completed_timings(database: PostgresDB, workspace_id: str) -> dict:
    """Summarize only the last 24 hours of durably measured successes."""
    if not isinstance(database, PostgresDB) or not workspace_id:
        return {"items": [], "coverage": "unavailable"}
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(
        timespec="microseconds"
    )
    records = await database.find_projected(
        "object",
        {
            "entity": "WebChatTurnReceipt",
            "context.analytics_workspace_id": workspace_id,
            "context.history_completed_at": {"$gte": since},
        },
        fields=_FIELDS,
        limit=_MAX_ROWS + 1,
    )
    if len(records) > _MAX_ROWS:
        return {"items": [], "coverage": "over_limit"}
    profiles = defaultdict(list)
    for row in records:
        key = row.get(_FIELDS[0])
        if not isinstance(key, str) or not key:
            return {"items": [], "coverage": "unavailable"}
        try:
            timing = WebChatTiming(row.get(_FIELDS[1]), row.get(_FIELDS[2]))
        except ValueError:
            return {"items": [], "coverage": "unavailable"}
        profiles[key].append(timing)
    return {
        "items": [
            {
                "profile_key": key,
                "turns": len(timings),
                "server_ms": median(t.server_ms for t in timings),
                "runtime_ms": median(t.profile_ms for t in timings),
            }
            for key, timings in sorted(profiles.items())
        ],
        "coverage": "measured_successes" if profiles else "no_measurements",
    }


async def workspace_completed_timings(workspace_id: str) -> dict:
    """Use the configured PostgreSQL adapter without opening a second pool."""
    database = get_database_manager().get_prime_database()
    while hasattr(database, "inner"):
        database = database.inner
    report = await recent_completed_timings(database, workspace_id)
    if report["items"]:
        from app.agentive.services.profile_management import record

        config = await record(workspace_id)
        profiles = config.profiles if config else {}
        for row in report["items"]:
            profile = profiles.get(row["profile_key"]) or {}
            published = profile.get("published") or {}
            label = published.get("name")
            row["title"] = (
                label if isinstance(label, str) and label else row["profile_key"]
            )
    return report


@dataclass(frozen=True)
class WebChatCompletedInteraction:
    """One durably committed human and agent exchange, without message text."""

    workspace_id: str
    web_chat: PublicWebChatMeteringScope
    completed_at: datetime
    server_ms: int
    runtime_ms: int


async def replay_completed_interactions(
    database: PostgresDB,
    *,
    workspace_id: str,
    profile_key: str,
    since: datetime,
    until: datetime,
    after_id: str | None = None,
    limit: int = 200,
) -> tuple[list[WebChatCompletedInteraction], str | None]:
    """Internal authorized profile feed. Never project encrypted chat payloads."""
    if (
        not isinstance(database, PostgresDB)
        or not workspace_id
        or not profile_key
        or since.tzinfo is None
        or until.tzinfo is None
        or since >= until
        or until - since > timedelta(days=7)
        or not 1 <= limit <= 500
        or (after_id is not None and not after_id.startswith("o.WebChatTurnReceipt."))
    ):
        raise ValueError("Invalid completed interaction replay window")
    query = {
        "entity": "WebChatTurnReceipt",
        "context.analytics_bucket": web_chat_metering_bucket(workspace_id, profile_key),
        "context.analytics_workspace_id": workspace_id,
        "context.analytics_profile_key": profile_key,
        "context.history_completed_at": {
            "$gte": since.astimezone(timezone.utc).isoformat(timespec="microseconds"),
            "$lt": until.astimezone(timezone.utc).isoformat(timespec="microseconds"),
        },
    }
    if after_id is not None:
        query["id"] = {"$gt": after_id}
    rows = await database.find_projected(
        "object",
        query,
        fields=[
            "id",
            "context.history_completed_at",
            "context.analytics_user_key",
            "context.analytics_interaction_key",
            "context.analytics_server_ms",
            "context.analytics_runtime_ms",
        ],
        limit=limit + 1,
        sort=[("id", 1)],
    )
    result = []
    for row in rows[:limit]:
        scope = PublicWebChatMeteringScope(
            profile_key=profile_key,
            user_key=row["context.analytics_user_key"],
            interaction_key=row["context.analytics_interaction_key"],
        )
        timing = WebChatTiming(
            row["context.analytics_server_ms"],
            row["context.analytics_runtime_ms"],
        )
        result.append(
            WebChatCompletedInteraction(
                workspace_id,
                scope,
                datetime.fromisoformat(row["context.history_completed_at"]),
                timing.server_ms,
                timing.profile_ms,
            )
        )
    return result, rows[limit - 1]["id"] if len(rows) > limit else None
