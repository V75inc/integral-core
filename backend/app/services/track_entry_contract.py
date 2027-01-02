"""Server-side type constraints for managed Tracks, independent of observer state."""

from jvspatial.core.context import get_default_context

from app.api.errors import BadRequestError, ResourceConflictError


async def restricted_types(track_ids: set[str]) -> dict[str, str]:
    """Use the immutable installation binding, never a title, a View or a grant.

    The optional Synergy installation owns exactly one Goals Track. Other
    Tracks keep normal Integral semantics. No match is an ordinary Track.
    Malformed or ambiguous bindings fail closed. A binding is not a read grant.
    """
    ids = sorted(track_ids)
    result = {}
    for start in range(0, len(ids), 64):
        batch = ids[start : start + 64]
        rows = await get_default_context().database.find(
            "object",
            {
                "entity": "SynergyRecords",
                "$or": [
                    {"context.tracks.goal": {"$in": batch}},
                    {"context.tracks.outcome": {"$in": batch}},
                ],
            },
            limit=len(batch) + 1,
        )
        for row in rows:
            record = row["context"]
            role = "outcome" if "outcome" in record["tracks"] else "goal"
            track = record["tracks"][role]
            kind = record.get("types", {}).get(role)
            if (
                track not in batch
                or track in result
                or not isinstance(kind, str)
                or not kind
            ):
                raise ResourceConflictError(message="Invalid Goals configuration")
            result[track] = kind
    return result


async def required_type(track_id: str) -> str | None:
    """Return the only allowed EntryType ID, when this Track is managed."""
    return (await restricted_types({track_id})).get(track_id)


async def require_entry_type(track_id: str, type_id: str | None) -> None:
    """Never infer a Goal from a missing type, or silently convert another record."""
    required = await required_type(track_id)
    if required and required != type_id:
        raise BadRequestError(message="Only outcomes can be added to this track.")


def check_goal_status(form_schema: dict) -> None:
    """Protect the required state machine, including the supported legacy upgrade."""
    from app.modules.synergy_records import native_goal_schema, schema

    def stages(model):
        return [
            (field.get("type"), field.get("required"), field.get("enum"))
            for field in (model.get("fields") or [])
            if isinstance(field, dict) and field.get("key") == "stage"
        ]

    if stages(form_schema) not in (
        stages(native_goal_schema()),
        stages(schema("goal")),
    ):
        raise BadRequestError(message="Outcomes require a valid status field.")
