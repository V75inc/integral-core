"""A revision-bound index into the private native Outcome. No copied text or grants."""

from datetime import datetime, timezone

from jvspatial.core import Node

from app.api.errors import BadRequestError
from app.models.edges import HAS_GUARDRAIL
from app.modules.synergy_outcomes import CONTEXT, RULES, Outcome, authorized_context


class Guardrail(Node):
    """Opaque index only. Consult the current authorized parent Entry for any content."""

    outcome_id: str
    local_id: str
    outcome_revision: int


def installed(entry_type):
    """Identify the native Outcome field by both its stable key and field ID."""
    return any(
        f.get("key") == CONTEXT and f.get("id") == "synergy-" + CONTEXT
        for f in ((getattr(entry_type, "form_schema", {}) or {}).get("fields") or [])
    )


async def validate(track, entry_type, values, actor, title):
    """Validate each Outcome and check current source access before activation."""
    if not installed(entry_type):
        return
    from app.services.track_entry_contract import required_type

    if await required_type(track.id) != entry_type.id:
        return
    from app.services.synergy_stream import inputs_current
    from app.services.workspace_features import _registry

    host = _registry.get((track.workspace_id, "synergy"))
    grant = getattr(host, "bound", None)
    try:
        model = Outcome.parse(values)
    except ValueError as exc:
        raise BadRequestError(message=str(exc)) from exc
    if values.get("stage") != "Active":
        return
    title = (title or "").strip()
    if not title.isprintable() or not 5 <= len(title) <= 180:
        raise BadRequestError(
            message="Describe your outcome in one line of 5 to 180 characters."
        )
    if values.get("review"):
        try:
            due = datetime.fromisoformat(values["review"]).date()
        except (TypeError, ValueError) as e:
            raise BadRequestError(message="Check the review date.") from e
        if due < datetime.now(timezone.utc).date():
            raise BadRequestError(
                message="Choose a current or future review date, or pause this outcome."
            )
    if not (
        grant
        and grant.principal == actor
        and grant.policy.goal_track == track.id
        and authorized_context(grant, model)
        and await inputs_current(grant)
    ):
        raise BadRequestError(
            message="Choose only currently authorized context, or save as a draft."
        )
    measure = values.get("target") or ""
    if not isinstance(measure, str) or not measure.isprintable() or len(measure) > 180:
        raise BadRequestError(
            message="Use one line of up to 180 characters for the success measure."
        )


async def index_guardrails(entry):
    """Called within the same native create/update transaction. Old revisions
    remain historical and are never a source of present-tense instructions."""
    if not (entry.custom_fields or {}).get(RULES):
        return
    from app.services.track_entry_contract import required_type

    if not entry.type_id or await required_type(entry.track_id) != entry.type_id:
        return
    for rule in Outcome.parse(entry.custom_fields).guardrails:
        child = await Guardrail.create(
            outcome_id=entry.id,
            local_id=rule.id,
            outcome_revision=entry.record_revision,
        )
        await entry.connect(child, edge=HAS_GUARDRAIL)
