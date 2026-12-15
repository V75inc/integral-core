"""Content-free metering projections of Core's physical model request ledger.

Nothing here records a second model call or applies billing policy. This is an
internal projection of authorized observations, not a subscriber API.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from app.agentive.harness.contracts import (
    PhysicalModelRequest,
    PublicWebChatMeteringScope,
)
from app.agentive.harness.jvspatial_store import HarnessPersistenceError
from app.agentive.harness.model_observations import (
    list_run_model_request_observations,
    list_web_chat_metering_page,
    load_web_chat_metering_transitions,
    summarize_model_usage,
)

_web_chat_scope: ContextVar[tuple[str, PublicWebChatMeteringScope] | None] = ContextVar(
    "public_web_chat_metering", default=None
)


@contextmanager
def bind_public_web_chat_metering(
    *,
    workspace_id: str,
    profile_key: str,
    provision_id: str,
    visitor_id: str,
    event_id: str,
    conversation_id: str = "",
) -> Iterator[PublicWebChatMeteringScope]:
    """Bind once at the admitted host, outside the plaintext model port."""

    def key(domain: str, *parts: str) -> str:
        data = json.dumps(
            [domain, workspace_id, profile_key, *parts],
            ensure_ascii=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(data.encode("utf-8")).hexdigest()

    # The authenticated Web Chat visitor ID is a random 256-bit token, never
    # an email, phone number, or IP address. Include the widget provision to
    # avoid linking visitors between separately configured surfaces.
    user_key = key("integral:webchat-user:v1", provision_id, visitor_id)
    scope = PublicWebChatMeteringScope(
        profile_key=profile_key,
        user_key=user_key,
        interaction_key=key(
            "integral:webchat-interaction:v1", user_key, conversation_id, event_id
        ),
    )
    token = _web_chat_scope.set((workspace_id, scope))
    try:
        yield scope
    finally:
        _web_chat_scope.reset(token)


def current_public_web_chat_metering(
    *, workspace_id: str, profile_key: str
) -> PublicWebChatMeteringScope | None:
    """Read only from an independently verified host route."""
    bound = _web_chat_scope.get()
    if bound is None:
        return None
    if bound[0] != workspace_id or bound[1].profile_key != profile_key:
        raise HarnessPersistenceError(
            "Web Chat metering scope does not match model route"
        )
    return bound[1]


class MeteredModelCall(BaseModel):
    """One replaceable fact per physical request, including incomplete usage."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    version: int = 1
    call_key: str
    workspace_id: str
    provider: str
    model: str
    credential_source: str | None
    web_chat: PublicWebChatMeteringScope | None = None
    dispatched_at: datetime
    outcome: str
    input_tokens: int | None
    cached_input_tokens: int | None = None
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
                    (
                        t.credential_source,
                        t.credential_ref,
                        t.attempt,
                        t.dispatched_at,
                        t.scope.public_web_chat_metering,
                    )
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
        # Cache hits are a subset of prompt tokens, never additional usage.
        # Take them from the same observation as the selected prompt count
        # rather than joining an old stream snapshot to a later final count.
        prompt_evidence = max(
            (
                t
                for t in transitions
                if t.usage is not None and t.usage.input_tokens is not None
            ),
            key=lambda t: (
                t.outcome == "responded" and bool(t.usage.complete),
                t.observed_at or t.dispatched_at,
                t.outcome == "responded",
            ),
            default=None,
        )
        cached = None
        if prompt_evidence is not None:
            measured = prompt_evidence.usage
            if (
                measured.cached_input_tokens is not None
                and measured.cached_input_tokens <= measured.input_tokens
            ):
                cached = measured.cached_input_tokens
        rows.append(
            MeteredModelCall(
                call_key=key,
                workspace_id=workspace_id,
                provider=latest.provider,
                model=latest.model,
                credential_source=latest.credential_source,
                web_chat=latest.scope.public_web_chat_metering,
                dispatched_at=latest.dispatched_at,
                outcome=(
                    "responded" if usage.completed_request_count else latest.outcome
                ),
                input_tokens=(
                    usage.reported_input_tokens
                    if usage.input_token_request_count
                    else None
                ),
                cached_input_tokens=cached,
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


async def replay_web_chat_metering(
    *,
    workspace_id: str,
    profile_key: str,
    since: datetime,
    until: datetime,
    after_id: str | None = None,
    limit: int = 200,
) -> tuple[list[MeteredModelCall], str | None]:
    """Internal per-profile subscriber source; authorize before invoking.

    Each changed call is returned with its current canonical evidence, never a
    partial page total. Incremental consumers replace the call-key fact and
    reconcile overlapping windows, so a terminal transition or replay does
    not create another contribution.
    """
    page, cursor = await list_web_chat_metering_page(
        workspace_id=workspace_id,
        profile_key=profile_key,
        since=since,
        until=until,
        after_id=after_id,
        limit=limit,
    )
    transitions = await load_web_chat_metering_transitions(
        page,
        workspace_id=workspace_id,
        profile_key=profile_key,
    )
    return project_metered_calls(transitions, workspace_id=workspace_id), cursor
