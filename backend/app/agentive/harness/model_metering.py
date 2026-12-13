"""Content-free metering projections of Core's physical model request ledger.

Nothing here records a second model call or applies billing policy. This is an
internal projection of authorized observations, not a subscriber API.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Iterable

from pydantic import BaseModel, ConfigDict

from app.agentive.harness.contracts import PhysicalModelRequest
from app.agentive.harness.jvspatial_store import HarnessPersistenceError
from app.agentive.harness.model_observations import (
    list_run_model_request_observations,
    summarize_model_usage,
)


class MeteredModelCall(BaseModel):
    """One replaceable fact per physical request, including incomplete usage."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    version: int = 1
    call_key: str
    workspace_id: str
    provider: str
    model: str
    credential_source: str | None
    dispatched_at: datetime
    outcome: str
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    cost_source: str | None
    token_usage_complete: bool
    cost_complete: bool


def project_metered_calls(
    observations: Iterable[PhysicalModelRequest], *, workspace_id: str
) -> list[MeteredModelCall]:
    """Project already-authorized source facts, never model or visitor data."""
    if not workspace_id:
        raise HarnessPersistenceError("Model metering requires a workspace")
    groups: dict[str, list[PhysicalModelRequest]] = {}
    for item in observations:
        if item.scope.workspace_id != workspace_id:
            raise HarnessPersistenceError("Model metering crosses workspaces")
        identity = json.dumps(
            [workspace_id, item.scope.run_id, item.request_id],
            ensure_ascii=True,
            separators=(",", ":"),
        )
        key = hashlib.sha256(
            ("integral:model-metering:v1:" + identity).encode()
        ).hexdigest()
        groups.setdefault(key, []).append(item)

    rows = []
    for key, transitions in groups.items():
        if (
            len(
                {
                    (t.credential_source, t.credential_ref, t.attempt, t.dispatched_at)
                    for t in transitions
                }
            )
            != 1
        ):
            raise HarnessPersistenceError("Model metering request attribution changed")
        usage = summarize_model_usage(transitions)
        latest = max(
            transitions, key=lambda t: (t.observed_at or t.dispatched_at, t.outcome)
        )
        costed = max(
            (
                t
                for t in transitions
                if t.usage is not None and t.usage.provider_cost_usd is not None
            ),
            key=lambda t: (
                t.outcome == "responded" and bool(t.usage.complete),
                t.observed_at or t.dispatched_at,
                t.outcome == "responded",
            ),
            default=None,
        )
        rows.append(
            MeteredModelCall(
                call_key=key,
                workspace_id=workspace_id,
                provider=latest.provider,
                model=latest.model,
                credential_source=latest.credential_source,
                dispatched_at=latest.dispatched_at,
                outcome=(
                    "responded" if usage.completed_request_count else latest.outcome
                ),
                input_tokens=(
                    usage.reported_input_tokens
                    if usage.input_token_request_count
                    else None
                ),
                output_tokens=(
                    usage.reported_output_tokens
                    if usage.output_token_request_count
                    else None
                ),
                cost_usd=usage.provider_cost_usd,
                cost_source=costed.usage.cost_source if costed is not None else None,
                token_usage_complete=usage.token_usage_complete,
                cost_complete=usage.provider_cost_complete,
            )
        )
    return sorted(rows, key=lambda row: (row.dispatched_at, row.call_key))


async def load_metered_calls_for_authorized_run(
    *, run_id: str, principal_id: str, workspace_id: str, thread_id: str
) -> list[MeteredModelCall]:
    """Internal Core reader; caller must already have authorized this run."""
    observations = await list_run_model_request_observations(
        run_id=run_id,
        principal_id=principal_id,
        workspace_id=workspace_id,
        thread_id=thread_id,
    )
    return project_metered_calls(observations, workspace_id=workspace_id)
