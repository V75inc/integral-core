"""Approve a typed schedule revision, without exposing any execution path."""

from __future__ import annotations

import hashlib
import re
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from jvspatial.core import Object
from pydantic import Field

from app.agentive.services.entry_revision_check import _read_revisions, _require_opt_in
from app.agentive.services.staging_execution import (
    execution_record_id,
    staged_command_effect,
)
from app.agentive.staging import StagedChange, StagingError, create_staged_change
from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    ResourceNotFoundError,
)
from app.schemas.agentive.assessment_schedule import AssessmentScheduleProposal
from app.services.app_operations.transaction_scope import postgres_graph_transaction
from app.services.identity_admission import identity_admission
from app.services.release_admission import release_admission

REVIEW_KIND = "core_assessment_schedule_review"
_NONRUNNABLE = "reviewed_not_enabled"


class AssessmentScheduleReview(Object):
    """Private approval evidence. No cursor, trigger, or runnable state."""

    principal_id: str = ""
    workspace_id: str = ""
    app_id: str = ""
    status: str = _NONRUNNABLE
    revision: dict[str, Any] = Field(default_factory=dict)
    approved_at: str = ""
    approval_receipt_id: str = ""
    cancelled_at: str = ""


def _timing(spec: AssessmentScheduleProposal, *, now: datetime) -> None:
    from croniter import croniter

    try:
        zone = ZoneInfo(spec.timezone)
        if (
            spec.first_due_at.tzinfo is None
            or spec.expires_at.tzinfo is None
            or not now < spec.first_due_at < spec.expires_at <= now + timedelta(days=30)
            or spec.first_due_at.second
            or spec.first_due_at.microsecond
        ):
            raise ValueError
        if spec.cron and (
            len(spec.cron.split()) != 5
            or not croniter.is_valid(spec.cron)
            or not croniter.match(spec.cron, spec.first_due_at.astimezone(zone))
        ):
            raise ValueError
        if len({entry.entry_id for entry in spec.assessment.entries}) != len(
            spec.assessment.entries
        ):
            raise ValueError
    except (ValueError, OverflowError, KeyError) as exc:
        raise BadRequestError(message="Invalid bounded assessment schedule") from exc


async def _validate(
    database: Any,
    *,
    user_id: str,
    workspace_id: str,
    spec: AssessmentScheduleProposal,
) -> None:
    _require_opt_in()
    _timing(spec, now=datetime.now(timezone.utc))
    await _read_revisions(
        database,
        principal_id=user_id,
        workspace_id=workspace_id,
        app_id=spec.app_id,
        spec=spec.assessment,
        definition_id=spec.definition_id,
    )


async def propose(
    *, user_id: str, workspace_id: str, spec: AssessmentScheduleProposal
) -> StagedChange:
    """Show the exact revision and timing, but grant no authority."""
    async with (
        postgres_graph_transaction() as transaction,
        release_admission(user_id, workspace_id),
    ):
        await _validate(
            transaction, user_id=user_id, workspace_id=workspace_id, spec=spec
        )
    reviewed = spec.model_dump(mode="json")
    reviewed["assessment"]["entries"].sort(key=lambda entry: entry["entry_id"])
    entries = "\n".join(
        f"{entry['entry_id']}: baseline {entry['record_revision']}"
        for entry in reviewed["assessment"]["entries"]
    )
    return await create_staged_change(
        user_id=user_id,
        session_id=None,
        workspace_id=workspace_id,
        kind=REVIEW_KIND,
        summary="Review a private Entry revision schedule",
        diff_human=(
            "Record this schedule for later configuration. Approval does not enable it.\n"
            f"App: {spec.app_id}\nDefinition: {spec.definition_id}\n"
            f"Installed artifact: {spec.assessment.artifact}\n"
            f"First due: {spec.first_due_at.isoformat()}\n"
            f"Cadence: {spec.cron or 'One time'} ({spec.timezone})\n"
            f"Expires: {spec.expires_at.isoformat()}\n"
            f"Maximum lateness: {spec.slot_ttl_seconds} seconds\n"
            f"Entries and baseline revisions:\n{entries}"
        ),
        diff_machine={"op": REVIEW_KIND, "workspace_id": workspace_id, **reviewed},
        payload={
            "workspace_id": workspace_id,
            "app_id": spec.app_id,
            "revision": reviewed,
        },
    )


async def apply_review(
    user_id: str, payload: dict[str, Any], *, token: str
) -> dict[str, Any]:
    """Store the typed revision only from the matching human card decision."""
    from app.services.agent_scope import active_workspace_id

    workspace_id = active_workspace_id()
    if (
        not token
        or not workspace_id
        or payload.get("workspace_id") != workspace_id
        or set(payload) != {"workspace_id", "app_id", "revision"}
    ):
        raise StagingError("approval_unavailable", "Exact assessment review required")
    spec = AssessmentScheduleProposal.model_validate(payload["revision"])
    if spec.app_id != payload["app_id"]:
        raise StagingError("approval_unavailable", "Exact assessment review required")
    receipt_id = execution_record_id(token)
    record_id = (
        "o.AssessmentScheduleReview." + hashlib.sha256(receipt_id.encode()).hexdigest()
    )
    async with (
        postgres_graph_transaction() as transaction,
        release_admission(user_id, workspace_id),
        staged_command_effect(
            user_id=user_id,
            workspace_id=workspace_id,
            kind=REVIEW_KIND,
            targets=payload,
            required_decision_source="card",
        ) as complete,
    ):
        if complete is None:
            raise StagingError(
                "approval_unavailable", "Exact assessment review required"
            )
        await _validate(
            transaction, user_id=user_id, workspace_id=workspace_id, spec=spec
        )
        await AssessmentScheduleReview.create(
            id=record_id,
            principal_id=user_id,
            workspace_id=workspace_id,
            app_id=spec.app_id,
            revision=spec.model_dump(mode="json"),
            approved_at=datetime.now(timezone.utc).isoformat(),
            approval_receipt_id=receipt_id,
        )
        result = {"schedule_review_id": record_id, "status": _NONRUNNABLE}
        await complete(result)
        return result


async def cancel(*, user_id: str, record_id: str) -> dict[str, str]:
    """Permit only the original reviewer to cancel; never rewrite the revision."""
    if not re.fullmatch(r"o\.AssessmentScheduleReview\.[a-f0-9]{64}", record_id):
        raise ResourceNotFoundError(message="Schedule review not found")
    async with (
        postgres_graph_transaction() as transaction,
        identity_admission((user_id,), shared=True),
    ):
        row = await transaction.lock_record("object", record_id)
        data = (row or {}).get("context") or {}
        if (
            (row or {}).get("entity") != AssessmentScheduleReview._entity_name()
            or data.get("principal_id") != user_id
            or data.get("status") not in {_NONRUNNABLE, "cancelled"}
        ):
            raise ResourceNotFoundError(message="Schedule review not found")
        if data["status"] != "cancelled":
            await transaction.find_one_and_update(
                "object",
                {"id": record_id, "entity": AssessmentScheduleReview._entity_name()},
                {
                    "$set": {
                        "context.status": "cancelled",
                        "context.cancelled_at": datetime.now(timezone.utc).isoformat(),
                    }
                },
            )
        return {"schedule_review_id": record_id, "status": "cancelled"}


async def readback(
    sc: StagedChange, workspace_id: str, evidence: dict[str, Any]
) -> dict[str, Any]:
    """Recover an approval result without reapplying or exposing the spec."""
    result = {"ok": True, "applied": True, "result_access": "withheld"}
    record_id = evidence.get("schedule_review_id")
    if not isinstance(record_id, str):
        return result
    with suppress(InsufficientPermissionsError):
        async with release_admission(sc.user_id, workspace_id):
            row = await AssessmentScheduleReview.get(record_id)
            if (
                row
                and row.principal_id == sc.user_id
                and row.workspace_id == workspace_id
            ):
                return {
                    **result,
                    "result_access": "current",
                    "schedule_review_id": record_id,
                    "status": row.status,
                }
    return result
