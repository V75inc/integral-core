"""Exclude private bookkeeping from activity only, independent of worker uptime."""

from jvspatial.core.context import get_default_context


async def internal_tracks(workspace_ids: set[str], app_id: str | None = None):
    """Resolve durable catalogue bindings. Display names and input grants are irrelevant.

    This is a subtraction from an independently authorised query. Never return
    installation IDs or the excluded IDs to the caller. No inference or registry
    state is needed, including while the feature is paused or its grant expires.
    """
    scopes = sorted(w for w in workspace_ids if w)
    hidden = set()
    for offset in range(0, len(scopes), 64):
        query = {
            "entity": "SynergyRecords",
            "context.workspace": {"$in": scopes[offset : offset + 64]},
        }
        if app_id:
            query["context.app"] = app_id
        while True:
            rows = await get_default_context().database.find(
                "object", query, limit=64, sort=[("id", 1)]
            )
            for row in rows:
                hidden.update(row["context"]["tracks"].values())
                hidden.update(row["context"].get("retained_tracks", {}).values())
            if len(rows) < 64:
                break
            query["id"] = {"$gt": rows[-1]["id"]}
    return frozenset(hidden)


async def feed_criteria(user_id, workspace_id, app_id, tags):
    """Apply exclusions before pagination, ID hydration and the total query."""
    from app.services.permissions import get_user_accessible_tracks

    scopes = (
        {workspace_id}
        if workspace_id
        else {t.workspace_id for t in await get_user_accessible_tracks(user_id)}
    )
    omit = await internal_tracks(scopes, app_id)
    if not omit:
        return tags
    return [*tags, {"field": "track_id", "op": "not_in", "value": sorted(omit)}]
