"""Bounded clock for explicitly activation-approved Core Entry observations."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from jvspatial.core.context import get_default_context
from pydantic import ValidationError

from app.agentive.services import work_items
from app.agentive.services.assessment_schedule_review import (
    _ACTIVATION_APPROVED,
    _REVIEW_ID,
    ACTIVATION_KIND,
    REVIEW_KIND,
    AssessmentScheduleReview,
    _revision_digest,
)
from app.agentive.services.entry_revision_check import (
    KIND,
    _read_revisions,
    _require_opt_in,
)
from app.agentive.services.routine_tasks import compute_next_run_at
from app.agentive.services.staging_execution import StagingExecutionRecord
from app.agentive.work_models import WorkItem
from app.api.errors import InsufficientPermissionsError
from app.schemas.agentive.assessment_schedule import AssessmentScheduleProposal
from app.schemas.agentive.work import TERMINAL_WORK_STATUSES, WorkError
from app.services.app_operations.transaction_scope import postgres_graph_transaction
from app.services.release_admission import release_admission

CLOCK_ORIGIN = "core_scheduled_entry_revision_check.v1"
_FLAG = "INTEGRAL_INTERNAL_ASSESSMENT_CLOCK"
_PAGE_SIZE = 24
_log = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def clock_enabled() -> bool:
    """Separate deployment opt-in, never a replacement for reviewed authority."""
    return os.getenv(_FLAG) == "1"


def _deny() -> WorkError:
    return WorkError(
        "work.assessment_denied", "Assessment schedule authority unavailable"
    )


async def _set_clock(transaction: Any, record_id: str, **fields: Any) -> None:
    await transaction.find_one_and_update(
        "object",
        {"id": record_id, "entity": AssessmentScheduleReview._entity_name()},
        {"$set": {f"context.{key}": value for key, value in fields.items()}},
    )


async def _load(
    transaction: Any, record_id: str, principal_id: str, workspace_id: str
) -> tuple[dict[str, Any], AssessmentScheduleProposal]:
    _require_opt_in()
    if not clock_enabled() or not _REVIEW_ID.fullmatch(record_id):
        raise _deny()
    row = await transaction.lock_record("object", record_id)
    data = (row or {}).get("context") or {}
    if (
        (row or {}).get("entity") != AssessmentScheduleReview._entity_name()
        or data.get("status") != _ACTIVATION_APPROVED
        or data.get("principal_id") != principal_id
        or data.get("workspace_id") != workspace_id
    ):
        raise _deny()
    try:
        revision = data["revision"]
        spec = AssessmentScheduleProposal.model_validate(revision)
        approved = _revision_digest(revision)
        app_id = data["app_id"]
        if spec.app_id != app_id or approved != data["activation_revision_digest"]:
            raise _deny()
        for ref, kind, expected in (
            (
                "approval_receipt_id",
                REVIEW_KIND,
                {"app_id": app_id, "workspace_id": workspace_id, "revision": revision},
            ),
            (
                "activation_receipt_id",
                ACTIVATION_KIND,
                {
                    "app_id": app_id,
                    "workspace_id": workspace_id,
                    "schedule_review_id": record_id,
                    "revision_digest": approved,
                },
            ),
        ):
            receipt = await transaction.get("object", data[ref])
            fact = (receipt or {}).get("context") or {}
            if (
                (receipt or {}).get("entity") != StagingExecutionRecord._entity_name()
                or fact.get("kind") != kind
                or fact.get("principal_id") != principal_id
                or fact.get("workspace_id") != workspace_id
                or fact.get("local_effect_state") != "applied"
                or fact.get("request_hash") != _revision_digest(expected)
            ):
                raise _deny()
        return data, spec
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise _deny() from exc


def _slot(
    spec: AssessmentScheduleProposal, cursor: datetime, now: datetime
) -> tuple[datetime, str]:
    """Select one canonical occurrence without walking a historical backlog."""
    if not spec.cron:
        return cursor, ""
    from zoneinfo import ZoneInfo

    from croniter import croniter

    base = (now + timedelta(microseconds=1)).astimezone(ZoneInfo(spec.timezone))
    due = croniter(spec.cron, base).get_prev(datetime).astimezone(timezone.utc)
    next_at = compute_next_run_at(spec.cron, spec.timezone, base_iso=now.isoformat())
    if due < cursor:
        raise _deny()
    expiry = spec.expires_at.astimezone(timezone.utc)
    return due, min(datetime.fromisoformat(next_at), expiry).isoformat()


def _slot_key(record_id: str, digest: str, due: str) -> str:
    return f"{record_id}:{due}:{digest}"


def _payload(
    spec: AssessmentScheduleProposal, data: dict[str, Any], record_id: str, due: str
) -> dict[str, Any]:
    deadline = min(
        spec.expires_at,
        datetime.fromisoformat(due) + timedelta(seconds=spec.slot_ttl_seconds),
    ).astimezone(timezone.utc)
    payload = spec.assessment.model_dump()
    payload["entries"].sort(key=lambda entry: entry["entry_id"])
    payload["expires_at"] = deadline.isoformat()
    payload["clock"] = {
        "review_id": record_id,
        "revision_digest": data["activation_revision_digest"],
        "activation_receipt_id": data["activation_receipt_id"],
        "due": due,
    }
    return payload


async def _admit_candidate(candidate: dict[str, Any], now: datetime) -> bool:
    record_id = candidate["id"]
    snapshot = candidate["context"]
    principal_id, workspace_id = snapshot["principal_id"], snapshot["workspace_id"]
    async with (
        postgres_graph_transaction() as transaction,
        release_admission(principal_id, workspace_id),
    ):
        data, spec = await _load(transaction, record_id, principal_id, workspace_id)
        if data.get("clock_terminal"):
            return False
        pending_id = data.get("clock_pending_work_id")
        if pending_id:
            pending = await work_items._current_work_item(
                pending_id, database=transaction
            )
            if (
                pending is None
                or pending.origin != CLOCK_ORIGIN
                or pending.kind != KIND
                or pending.principal_id != principal_id
                or pending.workspace_id != workspace_id
                or pending.app_id != spec.app_id
                or (pending.input_payload.get("clock") or {}).get("review_id")
                != record_id
            ):
                raise _deny()
            if pending.status not in TERMINAL_WORK_STATUSES:
                return False
            if not spec.cron:
                await _set_clock(
                    transaction,
                    record_id,
                    clock_terminal=pending.status,
                    clock_pending_work_id="",
                )
                return False
            await _set_clock(transaction, record_id, clock_pending_work_id="")
        if now >= spec.expires_at:
            await _set_clock(transaction, record_id, clock_terminal="expired")
            return False
        saved_cursor = data.get("clock_next_due_at")
        cursor = (
            datetime.fromisoformat(saved_cursor)
            if saved_cursor
            else spec.first_due_at.astimezone(timezone.utc)
        )
        if cursor > now:
            if not saved_cursor:
                await _set_clock(
                    transaction, record_id, clock_next_due_at=cursor.isoformat()
                )
            return False
        due, next_at = _slot(spec, cursor, now)
        payload = _payload(spec, data, record_id, due.isoformat())
        deadline = payload["expires_at"]
        if now >= datetime.fromisoformat(deadline):
            await _set_clock(
                transaction,
                record_id,
                clock_next_due_at=next_at,
                clock_terminal="" if next_at else "expired",
            )
            return False
        await _read_revisions(
            transaction,
            principal_id=principal_id,
            workspace_id=workspace_id,
            app_id=spec.app_id,
            spec=spec.assessment,
            definition_id=spec.definition_id,
        )
        work = await work_items.enqueue_work_item(
            kind=KIND,
            origin=CLOCK_ORIGIN,
            principal_id=principal_id,
            workspace_id=workspace_id,
            app_id=spec.app_id,
            definition_id=spec.definition_id,
            idempotency_key=_slot_key(
                record_id, data["activation_revision_digest"], due.isoformat()
            ),
            input_payload=payload,
            deadline_at=deadline,
            transaction=transaction,
        )
        await _set_clock(
            transaction,
            record_id,
            clock_pending_work_id=work.work_item_id,
            clock_next_due_at=next_at,
        )
        return True


async def run_assessment_clock_pass(
    *, now: datetime | None = None, after: str | None = None
) -> tuple[int, str | None]:
    """Admit at most one slot per reviewed schedule in one bounded page."""
    if (
        not clock_enabled()
        or os.getenv("INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK") != "1"
    ):
        return 0, None
    if now is not None and now.utcoffset() is None:
        raise ValueError("The assessment clock requires an absolute instant")
    now = (now or _utc_now()).astimezone(timezone.utc)
    rows, next_cursor = await get_default_context().find_page(
        "object",
        {
            "entity": AssessmentScheduleReview._entity_name(),
            "context.status": _ACTIVATION_APPROVED,
            "$and": [
                {
                    "$or": [
                        {"context.clock_terminal": {"$exists": False}},
                        {"context.clock_terminal": ""},
                    ]
                },
                {
                    "$or": [
                        {"context.clock_next_due_at": {"$exists": False}},
                        {"context.clock_next_due_at": {"$lte": now.isoformat()}},
                    ]
                },
            ],
        },
        sort=[("id", 1)],
        after=after,
        limit=_PAGE_SIZE,
    )
    count = 0
    for candidate in rows:
        try:
            count += int(await _admit_candidate(candidate, now))
        except (
            WorkError,
            InsufficientPermissionsError,
            KeyError,
            TypeError,
            ValueError,
        ):
            _log.info("Skipped a Core assessment schedule without current authority")
    return count, next_cursor


async def verify_clock_work(
    transaction: Any, item: WorkItem, clock: dict[str, Any]
) -> None:
    """Fence receipt commit against cancel or drift; caller holds release admission."""
    record_id = clock.get("review_id")
    if not isinstance(record_id, str):
        raise _deny()
    data, spec = await _load(
        transaction, record_id, item.principal_id, item.workspace_id
    )
    due = clock.get("due")
    if (
        not isinstance(due, str)
        or item.app_id != spec.app_id
        or item.definition_id != spec.definition_id
        or data.get("clock_pending_work_id") != item.work_item_id
        or data.get("clock_terminal")
    ):
        raise _deny()
    try:
        instant = datetime.fromisoformat(due)
        if (
            instant.utcoffset() != timedelta(0)
            or instant < spec.first_due_at
            or instant > _utc_now()
            or instant >= spec.expires_at
            or (not spec.cron and instant != spec.first_due_at)
        ):
            raise _deny()
        expected = _payload(spec, data, record_id, due)
    except ValueError:
        raise _deny() from None
    if (
        item.input_payload != expected
        or item.deadline_at != expected["expires_at"]
        or item.idempotency_key
        != _slot_key(record_id, data["activation_revision_digest"], due)
    ):
        raise _deny()
