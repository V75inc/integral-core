"""Append-only encrypted storage for physical model request observations."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from app.agentive.harness.contracts import (
    HarnessExecutionScope,
    ModelRouteIdentity,
    PhysicalModelRequest,
    ResolvedModelRoute,
    RunUsageSummary,
)
from app.agentive.harness.jvspatial_store import HarnessPersistenceError
from app.models.harness_records import HarnessModelRequestRecord
from app.schemas.agentive.work import WorkExecutionContext
from app.services.credential_crypto import (
    CIPHER_PREFIX_V1,
    decrypt_secret_from_storage,
    encrypt_secret_for_storage,
)


def _scope_key(scope: HarnessExecutionScope) -> str:
    identity = "\0".join(
        (scope.tenant_id, scope.principal_id, scope.thread_id, scope.session_id)
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def web_chat_metering_bucket(workspace_id: str, profile_key: str) -> str:
    """Derive a stable reporting bucket for one workspace and public profile."""
    return hashlib.sha256(
        json.dumps(
            ["integral:webchat-metering:v1", workspace_id, profile_key],
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def _record_id(scope_key: str, request_id: str, outcome: str) -> str:
    key = f"{scope_key}:model-request:{request_id}:{outcome}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return f"o.HarnessModelRequestRecord.{digest}"


def _encode(observation: PhysicalModelRequest, *, record_id: str) -> str:
    payload = observation.model_dump(mode="json")
    try:
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return encrypt_secret_for_storage(serialized, aad=record_id)
    except RuntimeError as exc:
        raise HarnessPersistenceError(
            "Model request observations require configured storage encryption"
        ) from exc


def _decode(record: HarnessModelRequestRecord) -> PhysicalModelRequest:
    try:
        stored = record.payload_ciphertext
        if not stored.startswith(CIPHER_PREFIX_V1):
            raise ValueError("model observation is not encrypted")
        raw = decrypt_secret_from_storage(stored, aad=record.id)
        if not raw:
            raise ValueError("model observation decryption returned no content")
        return PhysicalModelRequest.model_validate_json(raw)
    except Exception as exc:
        raise HarnessPersistenceError(
            "Model request observation could not be authenticated or decoded"
        ) from exc


async def persist_model_request_observation(
    observation: PhysicalModelRequest,
    *,
    work_execution_context: WorkExecutionContext | None = None,
) -> None:
    """Append one dispatch/outcome transition idempotently.

    A dispatch intent is persisted before the LiteLLM call. Its terminal or
    uncertain observation uses a different deterministic ID, preserving both
    facts without rewriting history. A failed storage write propagates so the
    adapter can stop before model dispatch.
    """

    async def persist() -> None:
        scope_key = _scope_key(observation.scope)
        transition_key = f"{observation.request_id}:{observation.outcome}"
        record_id = _record_id(scope_key, observation.request_id, observation.outcome)
        encoded = _encode(observation, record_id=record_id)
        reporting = observation.scope.public_web_chat_metering
        bucket = (
            web_chat_metering_bucket(
                observation.scope.workspace_id, reporting.profile_key
            )
            if reporting is not None
            else ""
        )
        stored, created = await HarnessModelRequestRecord.create_if_absent(
            id=record_id,
            scope_key=scope_key,
            run_key=observation.scope.run_id,
            web_chat_metering_key=bucket,
            request_key=observation.request_id,
            transition_key=transition_key,
            occurred_at=(
                observation.observed_at or datetime.now(timezone.utc)
            ).isoformat(),
            outcome=observation.outcome,
            payload_ciphertext=encoded,
        )
        if not created and _decode(stored) != observation:
            raise HarnessPersistenceError(
                "Model request transition ID is already bound to different evidence"
            )

    if work_execution_context is not None and observation.outcome != "dispatch_intent":
        # Accounting evidence describes an already-authorized dispatch. It must
        # remain appendable after Stop/lease loss; this grants no tool, output,
        # checkpoint, or additional model-dispatch authority. Bind it to the
        # encrypted original intent, rather than accepting a new scoped fact.
        intent_id = _record_id(
            _scope_key(observation.scope), observation.request_id, "dispatch_intent"
        )
        intent_record = await HarnessModelRequestRecord.get(intent_id)
        intent = _decode(intent_record) if intent_record is not None else None
        if intent is None or (
            intent.scope != observation.scope
            or intent.provider != observation.provider
            or intent.model != observation.model
            or intent.credential_source != observation.credential_source
            or intent.credential_ref != observation.credential_ref
            or intent.attempt != observation.attempt
            or intent.dispatched_at != observation.dispatched_at
            or observation.scope.principal_id != work_execution_context.principal_id
            or observation.scope.workspace_id != work_execution_context.workspace_id
            or observation.scope.thread_id != work_execution_context.thread_id
            or observation.scope.run_id != work_execution_context.run_id
        ):
            raise HarnessPersistenceError(
                "Model outcome does not match an authorized dispatch intent"
            )
        await persist()
    elif work_execution_context is None:
        await persist()
    else:
        from app.agentive.services.work_items import authorized_work_item_effect

        async with authorized_work_item_effect(work_execution_context):
            await persist()


async def load_bound_model_request_observation(
    *,
    scope: HarnessExecutionScope,
    request_id: str,
    outcome: str,
    expected_route: ResolvedModelRoute | ModelRouteIdentity,
) -> PhysicalModelRequest:
    """Read exact encrypted intent/outcome evidence for a host-selected route.

    The caller must authorize the owning run. This is evidence lookup, not
    dispatch authority or a cost settlement: source cost may still be unknown
    or estimated. Historical records lacking credential attribution cannot
    establish an exact reviewed billing route. No latest-session substitution
    or caller-supplied cost/receipt payload is accepted.
    """
    if (
        not request_id
        or request_id != request_id.strip()
        or outcome not in {"responded", "failed", "cancelled", "outcome_unknown"}
        or not expected_route.credential_ref
    ):
        raise HarnessPersistenceError("Exact model request route evidence required")
    scope_key = _scope_key(scope)
    observations = []
    for transition in ("dispatch_intent", outcome):
        record_id = _record_id(scope_key, request_id, transition)
        record = await HarnessModelRequestRecord.get(record_id)
        if record is None:
            raise HarnessPersistenceError("Model request receipt is incomplete")
        observation = _decode(record)
        if (
            record.id != record_id
            or record.scope_key != scope_key
            or record.run_key != scope.run_id
            or record.request_key != request_id
            or record.transition_key != f"{request_id}:{transition}"
            or record.outcome != transition
            or observation.scope != scope
            or observation.request_id != request_id
            or observation.outcome != transition
            or observation.provider != expected_route.provider
            or observation.model != expected_route.model
            or observation.credential_source != expected_route.credential_source
            or observation.credential_ref != expected_route.credential_ref
        ):
            raise HarnessPersistenceError("Model request receipt route mismatch")
        observations.append(observation)
    intent, terminal = observations
    if (
        intent.attempt != terminal.attempt
        or intent.dispatched_at != terminal.dispatched_at
        or intent.dispatched_at.utcoffset() is None
        or terminal.observed_at is None
        or terminal.observed_at.utcoffset() is None
        or terminal.observed_at < intent.dispatched_at
    ):
        raise HarnessPersistenceError("Model outcome does not match dispatch intent")
    return terminal


async def list_model_request_observations(
    *, scope: HarnessExecutionScope
) -> list[PhysicalModelRequest]:
    """Load one execution scope's request transitions for reconciliation."""
    records = await HarnessModelRequestRecord.find(
        {"scope_key": _scope_key(scope), "run_key": scope.run_id}
    )
    observations = [_decode(record) for record in records]
    return sorted(
        observations,
        key=lambda item: (
            item.observed_at or item.dispatched_at,
            item.request_id,
            item.outcome,
        ),
    )


async def list_run_model_request_observations(
    *, run_id: str, principal_id: str, workspace_id: str, thread_id: str
) -> list[PhysicalModelRequest]:
    """Load accounting for an already-authorized Core run, including late facts.

    The caller must authorize the owning run first. Validate its immutable
    identity against every encrypted observation before projecting any data;
    never resolve through the thread's possibly newer active session.
    """
    records = await HarnessModelRequestRecord.find({"run_key": run_id})
    observations = [_decode(record) for record in records]
    for item in observations:
        if (
            item.scope.run_id != run_id
            or item.scope.principal_id != principal_id
            or item.scope.workspace_id != workspace_id
            or item.scope.thread_id != thread_id
        ):
            raise HarnessPersistenceError("Model accounting does not match its run")
    return observations


async def list_web_chat_metering_page(
    *,
    workspace_id: str,
    profile_key: str,
    since: datetime,
    until: datetime,
    after_id: str | None = None,
    limit: int = 200,
) -> tuple[list[PhysicalModelRequest], str | None]:
    """Bounded, replayable source page. Internal authorized subscribers only.

    The time window selects observation time, including late outcomes. Replay
    consumers must overlap windows and idempotently upsert by call key rather
    than treating this ID cursor as a global ordering or a billing watermark.
    """
    from jvspatial.core.context import get_default_context

    if (
        not workspace_id
        or not profile_key
        or since.tzinfo is None
        or until.tzinfo is None
        or since >= until
        or until - since > timedelta(days=7)
        or not 1 <= limit <= 500
        or (
            after_id is not None
            and not after_id.startswith("o.HarnessModelRequestRecord.")
        )
    ):
        raise ValueError("Invalid metering replay window")
    bucket = web_chat_metering_bucket(workspace_id, profile_key)
    query = {
        "entity": "HarnessModelRequestRecord",
        "context.web_chat_metering_key": bucket,
        "context.occurred_at": {
            "$gte": since.astimezone(timezone.utc).isoformat(),
            "$lt": until.astimezone(timezone.utc).isoformat(),
        },
    }
    if after_id is not None:
        query["id"] = {"$gt": after_id}
    rows = await get_default_context().database.find(
        "object",
        query,
        sort=[("id", 1)],
        limit=limit + 1,
    )
    observations = []
    for row in rows[:limit]:
        record = HarnessModelRequestRecord.model_validate(
            {
                "id": row["id"],
                **row["context"],
            }
        )
        item = _decode(record)
        reporting = item.scope.public_web_chat_metering
        if (
            item.scope.workspace_id != workspace_id
            or reporting is None
            or reporting.profile_key != profile_key
            or record.run_key != item.scope.run_id
            or record.request_key != item.request_id
            or record.outcome != item.outcome
            or record.id
            != _record_id(_scope_key(item.scope), item.request_id, item.outcome)
        ):
            raise HarnessPersistenceError("Model metering replay scope mismatch")
        observations.append(item)
    return observations, rows[limit - 1]["id"] if len(rows) > limit else None


async def load_web_chat_metering_transitions(
    observations: list[PhysicalModelRequest],
    *,
    workspace_id: str,
    profile_key: str,
) -> list[PhysicalModelRequest]:
    """Materialize touched calls from their exact keys, including earlier intent."""
    from jvspatial.core.context import get_default_context

    if len(observations) > 500:
        raise ValueError("Model metering batch exceeds replay limit")
    expected = {}
    for item in observations:
        scope = item.scope
        if (
            scope.workspace_id != workspace_id
            or scope.public_web_chat_metering is None
            or scope.public_web_chat_metering.profile_key != profile_key
        ):
            raise HarnessPersistenceError("Model metering replay scope mismatch")
        for outcome in (
            "dispatch_intent",
            "responded",
            "failed",
            "cancelled",
            "outcome_unknown",
        ):
            key = _record_id(_scope_key(scope), item.request_id, outcome)
            expected[key] = (scope, item.request_id, outcome)
    if not expected:
        return []
    rows = await get_default_context().database.find(
        "object",
        {"entity": "HarnessModelRequestRecord", "id": {"$in": list(expected)}},
        limit=len(expected),
    )
    transitions = []
    for row in rows:
        record = HarnessModelRequestRecord.model_validate(
            {
                **row["context"],
                "id": row["id"],
            }
        )
        item = _decode(record)
        if expected.get(record.id) != (item.scope, item.request_id, item.outcome):
            raise HarnessPersistenceError("Model metering transition was rebound")
        transitions.append(item)
    return transitions


def unsettled_model_request_ids(
    observations: list[PhysicalModelRequest],
) -> list[str]:
    """Identify physical requests without a known terminal provider outcome."""
    grouped: dict[str, list[PhysicalModelRequest]] = {}
    for item in observations:
        grouped.setdefault(item.request_id, []).append(item)

    unsettled = []
    for request_id, transitions in grouped.items():
        latest = max(
            transitions,
            key=lambda item: (
                item.observed_at or item.dispatched_at,
                # Persisted timestamps may have coarse precision. If two
                # transitions cannot be ordered, uncertainty wins so recovery
                # never treats an ambiguous response as proof of settlement.
                {
                    "dispatch_intent": 0,
                    "responded": 1,
                    "failed": 1,
                    "cancelled": 1,
                    "outcome_unknown": 2,
                }[item.outcome],
            ),
        )
        if latest.outcome in {"dispatch_intent", "outcome_unknown"}:
            unsettled.append(request_id)
    return sorted(unsettled)


def summarize_model_context(
    observations: list[PhysicalModelRequest],
) -> list[dict[str, Any]]:
    """Content-free diagnostics for unique physical attempts, including late facts.

    Repeated schema characters are serialized input, not estimated billed
    tokens. Provider cache counts and cost remain nullable source observations.
    This does not create billable requests or infer a missing provider outcome.
    """
    grouped: dict[str, list[PhysicalModelRequest]] = {}
    for item in observations:
        grouped.setdefault(item.request_id, []).append(item)
    seen_schemas: set[str] = set()
    rows = []
    for request_id, transitions in sorted(
        grouped.items(), key=lambda pair: (pair[1][0].dispatched_at, pair[0])
    ):
        ordered = sorted(
            transitions, key=lambda item: item.observed_at or item.dispatched_at
        )
        latest = ordered[-1]
        context = next(
            (
                item.request_context
                for item in reversed(ordered)
                if item.request_context is not None
            ),
            None,
        )
        usage: dict[str, Any] = {}
        for item in ordered:
            if item.usage is not None:
                usage.update(item.usage.model_dump(mode="json", exclude_none=True))
        row = {
            "request_id": request_id,
            "model": latest.model,
            "attempt": latest.attempt,
            "outcome": latest.outcome,
            "elapsed_ms": (
                max(
                    0,
                    round(
                        (latest.observed_at - latest.dispatched_at).total_seconds()
                        * 1000
                    ),
                )
                if latest.observed_at is not None
                else None
            ),
            "usage": usage or None,
            **(context.model_dump(mode="json") if context is not None else {}),
        }
        fingerprint = context.tool_schema_fingerprint if context is not None else None
        row["repeated_tool_schema_chars"] = (
            context.tool_schema_chars
            if context is not None and fingerprint in seen_schemas
            else 0
        )
        if fingerprint:
            seen_schemas.add(fingerprint)
        rows.append(row)
    return rows


def summarize_model_usage(
    observations: list[PhysicalModelRequest],
) -> RunUsageSummary:
    """Aggregate unique model requests while retaining uncertainty explicitly."""
    grouped: dict[str, list[PhysicalModelRequest]] = {}
    for item in observations:
        grouped.setdefault(item.request_id, []).append(item)

    completed = 0
    unresolved = 0
    input_tokens = 0
    output_tokens = 0
    input_token_request_count = 0
    output_token_request_count = 0
    token_complete = True
    cost_complete = True
    known_costs: list[Decimal] = []

    for request_id, transitions in grouped.items():
        routes = {(item.provider, item.model) for item in transitions}
        scopes = {item.scope.model_dump_json() for item in transitions}
        if len(routes) != 1 or len(scopes) != 1:
            raise HarnessPersistenceError(
                f"Model request {request_id!r} changed route or execution scope"
            )

        responses = [item for item in transitions if item.outcome == "responded"]
        response = max(
            responses,
            key=lambda item: item.observed_at or item.dispatched_at,
            default=None,
        )
        if response is None:
            unresolved += 1
            token_complete = False
            cost_complete = False
        else:
            completed += 1

        # Observations are cumulative facts about ONE physical request, not
        # independently billable calls. Prefer a complete response, otherwise
        # the latest known value for each field. A close/cancel observation
        # without usage must not erase earlier provider facts.
        usage_observations = sorted(
            (item for item in transitions if item.usage is not None),
            key=lambda item: (
                item.outcome == "responded" and bool(item.usage.complete),
                item.observed_at or item.dispatched_at,
                item.outcome == "responded",
            ),
            reverse=True,
        )

        def known(field, observations=usage_observations):
            return next(
                (
                    getattr(item.usage, field)
                    for item in observations
                    if getattr(item.usage, field) is not None
                ),
                None,
            )

        known_input = known("input_tokens")
        known_output = known("output_tokens")
        known_cost = known("provider_cost_usd")
        if known_input is not None:
            input_tokens += known_input
            input_token_request_count += 1
        if known_output is not None:
            output_tokens += known_output
            output_token_request_count += 1
        if (
            response is None
            or response.usage is None
            or not response.usage.complete
            or known_input is None
            or known_output is None
        ):
            token_complete = False
        if known_cost is None:
            cost_complete = False
        else:
            known_costs.append(known_cost)
            cost_evidence = next(
                item
                for item in usage_observations
                if item.usage.provider_cost_usd is not None
            )
            if cost_evidence.outcome != "responded" or not cost_evidence.usage.complete:
                cost_complete = False

    if unresolved:
        token_complete = False
        cost_complete = False
    if not grouped:
        token_complete = False
        cost_complete = False
    return RunUsageSummary(
        request_count=len(grouped),
        completed_request_count=completed,
        unresolved_request_count=unresolved,
        reported_input_tokens=input_tokens,
        reported_output_tokens=output_tokens,
        input_token_request_count=input_token_request_count,
        output_token_request_count=output_token_request_count,
        provider_cost_usd=(sum(known_costs, Decimal("0")) if known_costs else None),
        token_usage_complete=token_complete,
        provider_cost_complete=cost_complete,
    )
