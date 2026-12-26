"""Approve a typed schedule revision, without exposing any execution path."""

from __future__ import annotations

import hashlib
import json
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
ACTIVATION_KIND = "core_assessment_schedule_activation"
_NONRUNNABLE = "reviewed_not_enabled"
_ACTIVATION_APPROVED = "activation_approved_not_enabled"
_REVIEW_ID = re.compile(r"o\.AssessmentScheduleReview\.[a-f0-9]{64}")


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
    activation_receipt_id: str = ""
    activation_approved_at: str = ""
    activation_revision_digest: str = ""
    # Only the opt-in clock writes these; approval alone leaves them empty.
    clock_next_due_at: str = ""
    clock_pending_work_id: str = ""
    clock_terminal: str = ""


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


def _describe(spec: AssessmentScheduleProposal) -> str:
    entries = "\n".join(
        f"{entry.entry_id}: baseline {entry.record_revision}"
        for entry in spec.assessment.entries
    )
    return (
        f"App: {spec.app_id}\nDefinition: {spec.definition_id}\n"
        f"Installed artifact: {spec.assessment.artifact}\n"
        f"First due: {spec.first_due_at.isoformat()}\n"
        f"Cadence: {spec.cron or 'One time'} ({spec.timezone})\n"
        f"Expires: {spec.expires_at.isoformat()}\n"
        f"Maximum lateness: {spec.slot_ttl_seconds} seconds\n"
        f"Entries and baseline revisions:\n{entries}"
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
    return await create_staged_change(
        user_id=user_id,
        session_id=None,
        workspace_id=workspace_id,
        kind=REVIEW_KIND,
        summary="Review a private Entry revision schedule",
        diff_human=(
            "Record this schedule for later configuration. Approval does not enable it.\n"
            + _describe(spec)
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


def _revision_digest(revision: Any) -> str:
    body = json.dumps(revision, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(body.encode()).hexdigest()


async def _review_for_activation(
    transaction: Any, *, user_id: str, workspace_id: str, record_id: str
) -> dict[str, Any]:
    if not _REVIEW_ID.fullmatch(record_id):
        raise ResourceNotFoundError(message="Schedule review not available")
    row = await transaction.lock_record("object", record_id)
    data = (row or {}).get("context") or {}
    if (
        (row or {}).get("entity") != AssessmentScheduleReview._entity_name()
        or data.get("principal_id") != user_id
        or data.get("workspace_id") != workspace_id
        or data.get("status") != _NONRUNNABLE
        or not data.get("approval_receipt_id")
        or data.get("activation_receipt_id")
    ):
        raise ResourceNotFoundError(message="Schedule review not available")
    return data


async def propose_activation(
    *, user_id: str, workspace_id: str, record_id: str
) -> StagedChange:
    """Offer a separate approval tied to a still-disabled reviewed revision."""
    async with (
        postgres_graph_transaction() as transaction,
        release_admission(user_id, workspace_id),
    ):
        review = await _review_for_activation(
            transaction, user_id=user_id, workspace_id=workspace_id, record_id=record_id
        )
        spec = AssessmentScheduleProposal.model_validate(review["revision"])
        await _validate(
            transaction, user_id=user_id, workspace_id=workspace_id, spec=spec
        )
        revision_digest = _revision_digest(review["revision"])
    payload = {
        "workspace_id": workspace_id,
        "app_id": spec.app_id,
        "schedule_review_id": record_id,
        "revision_digest": revision_digest,
    }
    return await create_staged_change(
        user_id=user_id,
        session_id=None,
        workspace_id=workspace_id,
        kind=ACTIVATION_KIND,
        summary="Approve future activation of this exact Entry assessment schedule",
        diff_human=(
            "Record permission to activate this exact schedule once the Core scheduler "
            "is qualified and explicitly enabled. It will not start after this approval.\n"
            + _describe(spec)
        ),
        diff_machine={"op": ACTIVATION_KIND, **payload},
        payload=payload,
    )


async def apply_activation(
    user_id: str, payload: dict[str, Any], *, token: str
) -> dict[str, Any]:
    """Persist a pinned activation decision, never a runnable schedule."""
    from app.services.agent_scope import active_workspace_id

    workspace_id = active_workspace_id()
    if (
        not token
        or not workspace_id
        or payload.get("workspace_id") != workspace_id
        or set(payload)
        != {"workspace_id", "app_id", "schedule_review_id", "revision_digest"}
        or not isinstance(payload["schedule_review_id"], str)
    ):
        raise StagingError("approval_unavailable", "Exact activation review required")
    record_id = payload["schedule_review_id"]
    async with (
        postgres_graph_transaction() as transaction,
        release_admission(user_id, workspace_id),
        staged_command_effect(
            user_id=user_id,
            workspace_id=workspace_id,
            kind=ACTIVATION_KIND,
            targets=payload,
            required_decision_source="card",
        ) as complete,
    ):
        if complete is None:
            raise StagingError(
                "approval_unavailable", "Exact activation review required"
            )
        review = await _review_for_activation(
            transaction, user_id=user_id, workspace_id=workspace_id, record_id=record_id
        )
        expected_digest = _revision_digest(review["revision"])
        spec = AssessmentScheduleProposal.model_validate(review["revision"])
        if (
            expected_digest != payload["revision_digest"]
            or spec.app_id != payload["app_id"]
            or spec.app_id != review["app_id"]
        ):
            raise StagingError("approval_unavailable", "The reviewed schedule changed")
        await _validate(
            transaction, user_id=user_id, workspace_id=workspace_id, spec=spec
        )
        await transaction.find_one_and_update(
            "object",
            {"id": record_id, "entity": AssessmentScheduleReview._entity_name()},
            {
                "$set": {
                    "context.status": _ACTIVATION_APPROVED,
                    "context.activation_receipt_id": execution_record_id(token),
                    "context.activation_approved_at": datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "context.activation_revision_digest": expected_digest,
                }
            },
        )
        result = {"schedule_review_id": record_id, "status": _ACTIVATION_APPROVED}
        await complete(result)
        return result


async def cancel(*, user_id: str, record_id: str) -> dict[str, str]:
    """Permit only the original reviewer to cancel; never rewrite the revision."""
    if not _REVIEW_ID.fullmatch(record_id):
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
            or data.get("status")
            not in {_NONRUNNABLE, _ACTIVATION_APPROVED, "cancelled"}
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
