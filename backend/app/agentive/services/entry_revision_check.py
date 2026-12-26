"""Opt-in internal admission for one deterministic, side-effect-free assessment."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import ValidationError

from app.agentive.services import work_execution, work_items
from app.agentive.work_models import WorkItem
from app.api.errors import InsufficientPermissionsError
from app.models.nodes import App, ApplicationDefinition
from app.schemas.agentive.entry_revision_check import AssessmentInput
from app.schemas.agentive.work import WorkError
from app.schemas.policy import Resource, Subject
from app.services.app_operations.transaction_scope import postgres_graph_transaction
from app.services.policy_engine import evaluate
from app.services.release_admission import release_admission
from app.services.resource_location import locate_resources

KIND = "entry_revision_check"
ORIGIN = "core_entry_revision_check.v1"
_FLAG = "INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK"
_DENIED = "Assessment binding or source unavailable"


def _require_opt_in() -> None:
    if os.getenv(_FLAG) != "1":
        raise WorkError("work.assessment_disabled", "Assessment is disabled")


def _parse_input(data: dict[str, Any]) -> AssessmentInput:
    try:
        spec = AssessmentInput.model_validate(data)
    except ValidationError:
        raise WorkError("work.assessment_invalid", "Invalid assessment input") from None
    if len({entry.entry_id for entry in spec.entries}) != len(spec.entries):
        raise WorkError("work.assessment_invalid", "Duplicate assessment inputs")
    return spec


async def _read_revisions(
    transaction: Any,
    *,
    principal_id: str,
    workspace_id: str,
    app_id: str,
    spec: AssessmentInput,
    definition_id: str | None = None,
) -> dict[str, int]:
    app = await transaction.lock_record("node", app_id, shared=True)
    fields = (app or {}).get("context") or {}
    if (
        (app or {}).get("entity") != App._entity_name()
        or fields.get("workspace_id") != workspace_id
        or fields.get("lifecycle_state") != "active"
        or not fields.get("active_definition_id")
        or (
            definition_id is not None
            and fields["active_definition_id"] != definition_id
        )
        or fields.get("installed_artifact_fingerprint") != spec.artifact
    ):
        raise WorkError("work.assessment_denied", _DENIED)
    definition = await transaction.lock_record(
        "node", fields["active_definition_id"], shared=True
    )
    active = (definition or {}).get("context") or {}
    if (
        (definition or {}).get("entity") != ApplicationDefinition._entity_name()
        or active.get("app_id") != app_id
        or active.get("workspace_id") != workspace_id
        or active.get("status") != "active"
    ):
        raise WorkError("work.assessment_denied", _DENIED)
    ids = sorted(entry.entry_id for entry in spec.entries)
    for entry_id in ids:
        await transaction.lock_record("node", entry_id, shared=True)
    records: dict[str, dict] = {}
    locations = await locate_resources(
        "entry", ids, workspace_hints=[workspace_id], records_out=records
    )
    revisions = {}
    subject = Subject(kind="human", id=principal_id)
    for entry_id in ids:
        location = locations.get(entry_id)
        if (
            location is None
            or location.workspace_id != workspace_id
            or location.app_id != app_id
            or entry_id not in records
        ):
            raise WorkError("work.assessment_denied", _DENIED)
        decision = await evaluate(
            subject=subject,
            action="entry.read",
            resource=Resource(
                kind="entry", id=entry_id, scope=f"track:{location.track_id}"
            ),
        )
        if not decision.allowed:
            raise WorkError("work.assessment_denied", _DENIED)
        revision = (records[entry_id].get("context") or {}).get("record_revision", 1)
        if type(revision) is not int or revision < 1:
            raise WorkError("work.assessment_denied", _DENIED)
        revisions[entry_id] = revision
    return revisions


async def enqueue_entry_revision_check(
    *,
    principal_id: str,
    workspace_id: str,
    app_id: str,
    request_id: str,
    expires_at: datetime,
    spec: AssessmentInput,
) -> WorkItem:
    """Admit one explicit internal request, not a routine or public command."""
    _require_opt_in()
    now = datetime.now(timezone.utc)
    if (
        not request_id
        or len(request_id) > 128
        or expires_at.tzinfo is None
        or not now < expires_at <= now + timedelta(hours=24)
    ):
        raise WorkError("work.assessment_invalid", "Invalid assessment lifetime")
    spec = _parse_input(spec.model_dump())
    payload = spec.model_dump()
    payload["entries"].sort(key=lambda entry: entry["entry_id"])
    # Deadline is part of the idempotency fingerprint, not merely scheduling.
    payload["expires_at"] = expires_at.astimezone(timezone.utc).isoformat()
    async with (
        postgres_graph_transaction() as transaction,
        release_admission(principal_id, workspace_id),
    ):
        await _read_revisions(
            transaction,
            principal_id=principal_id,
            workspace_id=workspace_id,
            app_id=app_id,
            spec=spec,
        )
        return await work_items.enqueue_work_item(
            kind=KIND,
            origin=ORIGIN,
            principal_id=principal_id,
            workspace_id=workspace_id,
            app_id=app_id,
            idempotency_key=request_id,
            input_payload=payload,
            deadline_at=payload["expires_at"],
            transaction=transaction,
        )


async def execute_entry_revision_check(item: WorkItem) -> WorkItem:
    """Commit private aggregate result and terminal state under the same lease."""
    _require_opt_in()
    from app.agentive.services.assessment_schedule_clock import (
        CLOCK_ORIGIN,
        verify_clock_work,
    )

    if (
        item.kind != KIND
        or item.origin not in {ORIGIN, CLOCK_ORIGIN}
        or item.thread_id
        or not item.app_id
    ):
        raise WorkError("work.assessment_denied", _DENIED)
    payload = dict(item.input_payload)
    clock = payload.pop("clock", None) if item.origin == CLOCK_ORIGIN else None
    if item.origin == CLOCK_ORIGIN and not isinstance(clock, dict):
        raise WorkError("work.assessment_denied", _DENIED)
    if payload.pop("expires_at", None) != item.deadline_at or not item.deadline_at:
        raise WorkError("work.assessment_denied", _DENIED)
    spec = _parse_input(payload)
    context = work_execution.build_work_execution_context(
        work_item=item, logical_step_key=f"{KIND}:0"
    )
    try:
        async with (
            postgres_graph_transaction() as transaction,
            release_admission(context.principal_id, context.workspace_id),
        ):
            if clock is not None:
                await verify_clock_work(transaction, item, clock)
            async with work_items.authorized_work_item_effect(context):
                if clock is not None:
                    current = await work_items._current_work_item(
                        item.work_item_id, database=transaction
                    )
                    if (
                        current is None
                        or current.kind != item.kind
                        or current.origin != item.origin
                        or current.input_payload != item.input_payload
                        or current.app_id != item.app_id
                        or current.definition_id != item.definition_id
                        or current.idempotency_key != item.idempotency_key
                    ):
                        raise WorkError("work.assessment_denied", _DENIED)
                revisions = await _read_revisions(
                    transaction,
                    principal_id=context.principal_id,
                    workspace_id=context.workspace_id,
                    app_id=item.app_id,
                    spec=spec,
                    definition_id=item.definition_id,
                )
                # This private result is omitted from generic work projections.
                changed = any(
                    revisions[entry.entry_id] != entry.record_revision
                    for entry in spec.entries
                )
                return await work_items.transition_leased(
                    context.work_item_id,
                    lease_token=context.lease_token,
                    lease_fence=context.lease_fence,
                    expected_status="running",
                    target="succeeded",
                    fields={"assessment_changed": changed},
                    transaction=transaction,
                )
    except InsufficientPermissionsError:
        raise WorkError("work.assessment_denied", _DENIED) from None
