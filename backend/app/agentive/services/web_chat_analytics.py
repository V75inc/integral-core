"""Bounded read of Web Chat timing metadata, not conversation history."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

from jvspatial.db import get_database_manager
from jvspatial.db.postgres import PostgresDB

from app.agentive.connectors.web_chat_turn import WebChatTiming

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
