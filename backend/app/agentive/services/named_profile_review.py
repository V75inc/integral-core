"""Private exact-revision review contract for managed, signed-in staff profiles.

Only an authenticated host presenting a server-owned App draft may use this
contract. The actual review producer/UI is not yet wired. No model/SDK/public
route calls it, and no operation executor reads this record as authority.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

from jvspatial.core.context import get_default_context

from app.agentive.services.connection_profiles import ProfileDenied
from app.agentive.services.execution_runs import AgentRun
from app.agentive.services.profile_management import open_published_profile
from app.contracts.operations import canonical_request_hash
from app.middleware.permissions_cache import isolated_permissions_cache
from app.models.nodes import App, ChatThread, Entry, is_profile_user_id
from app.services.access_delegation import current_definition
from app.services.app_operations.dispatch import operation_declaration_fingerprint
from app.services.app_operations.registry import get_app_operation
from app.services.authority_facts import primary_node_record
from app.services.entitlements import require_installed_app_entitlement
from app.services.hooks.tool_dispatch import validate_input
from app.services.permissions import resolve_role
from app.services.resource_location import locate_resource
from app.utils.time import utc_now_iso


@dataclass(frozen=True)
class AppDraftForReview:
    """The App's current typed Entry draft, read by a trusted server-side producer.

    Not a client request schema. The producer is responsible for reading the
    exact draft under its normal access checks and rendering the same fields.
    Core binds its immutable revision and typed input, not chat text.
    """

    app_id: str
    operation_key: str
    draft_id: str
    draft_revision: int
    payload: dict[str, Any]


def _unavailable():
    return ProfileDenied("Named profile review unavailable")


async def _current_intent(
    run_id: str, authenticated_requester: str, draft: AppDraftForReview
) -> tuple[AgentRun, dict]:
    # The host supplies the current authenticated requester's canonical chat ID.
    # The Run is Core-owned. Its actor is never supplied by the caller.
    with isolated_permissions_cache():
        run = await AgentRun.find_one({"run_id": run_id})
        origin = run.named_profile_attribution if run else {}
        if (
            run is None
            or run.status != "succeeded"
            or run.provider_id != "integral_native"
            or run.user_id != authenticated_requester
            or not authenticated_requester
            or is_profile_user_id(authenticated_requester)
            or origin.get("version") != "named-staff-run-v1"
            or origin.get("requester_id") != authenticated_requester
            or origin.get("workspace_id") != run.workspace_id
            or origin.get("thread_id") != run.thread_id
            or origin.get("connection_id") != "native-chat"
            or origin.get("request_message_id") != run.metadata.get("chat_message_id")
            or not is_profile_user_id(origin.get("actor_id") or "")
        ):
            raise _unavailable()
        thread = await ChatThread.get(run.thread_id)
        if (
            thread is None
            or thread.user_id != authenticated_requester
            or thread.workspace_id != run.workspace_id
            or thread.provider_id != run.provider_id
            or thread.agent_profile_key != origin.get("profile_key")
            or not thread.agent_profile_key
        ):
            raise _unavailable()
        binding, _ = await open_published_profile(
            run.workspace_id,
            "native-chat",
            authenticated_requester,
            native_profile_key=thread.agent_profile_key,
        )
        grant = await binding.executor.current_grant(
            binding.connection_id, binding.principal_id, binding.session
        )
        if (
            grant.audience != "staff"
            or not grant.verified_staff
            or grant.service_principal_id != origin["actor_id"]
            or grant.profile_key
            != f"{thread.agent_profile_key}:{origin.get('published_revision')}"
        ):
            raise _unavailable()

        # Review is limited to an installed App's current declared operation,
        # visible to this requester. This is not a function/role/effect grant.
        # Do not prepare/invoke a handler or resolve targets as the requester.
        if (
            not draft.draft_id
            or type(draft.draft_revision) is not int
            or draft.draft_revision < 1
            or not isinstance(draft.payload, dict)
        ):
            raise _unavailable()
        app = await App.get(draft.app_id)
        if (
            app is None
            or app.workspace_id != run.workspace_id
            or app.lifecycle_state != "active"
            or await resolve_role(authenticated_requester, "app", app.id) is None
        ):
            raise _unavailable()
        await require_installed_app_entitlement(app)
        location = await locate_resource("entry", draft.draft_id)
        current_entry = await primary_node_record(
            get_default_context().database, Entry, draft.draft_id
        )
        if (
            location is None
            or location.workspace_id != run.workspace_id
            or location.app_id != app.id
            or current_entry is None
            or current_entry["context"].get("record_revision") != draft.draft_revision
            or await resolve_role(authenticated_requester, "entry", draft.draft_id)
            is None
        ):
            raise _unavailable()
        spec = get_app_operation(run.workspace_id, app.id, draft.operation_key)
        if (
            not spec
            or spec.get("kind") not in {"execute", "propose"}
            or not spec.get("authorization")
            or spec.get("idempotency_key") != "required"
            or not spec.get("input_schema")
        ):
            raise _unavailable()
        _, definition = await current_definition(app.id)
        if spec.get("_definition_fingerprint") != definition["context"].get(
            "manifest_fingerprint"
        ):
            raise _unavailable()
        payload = copy.deepcopy(draft.payload)
        try:
            # Match the canonical receipt's JSON input contract. Non-JSON
            # values are not silently stringified for a review.
            json.dumps(payload, sort_keys=True, allow_nan=False)
        except (ValueError, TypeError) as exc:
            raise _unavailable() from exc
        validate_input(payload, spec["input_schema"])
        # V1 supports an existing Entry draft as an explicitly declared
        # direct target, not an implicit record resolver or hidden API.
        if not any(
            target.get("kind") == "entry"
            and payload.get(target.get("input")) == draft.draft_id
            for target in spec["authorization"].get("targets", [])
        ):
            raise _unavailable()
        intent = {
            "version": "named-staff-review-v1",
            "run_id": run.run_id,
            "requester_id": authenticated_requester,
            "actor_id": grant.service_principal_id,
            "workspace_id": run.workspace_id,
            "thread_id": run.thread_id,
            "profile_key": thread.agent_profile_key,
            "published_revision": origin["published_revision"],
            "request_message_id": origin["request_message_id"],
            "connection_scope_key": origin["connection_scope_key"],
            "app_id": app.id,
            "operation_key": draft.operation_key,
            "draft_id": draft.draft_id,
            "draft_revision": draft.draft_revision,
            "request_hash": canonical_request_hash(payload),
            "declaration_fingerprint": operation_declaration_fingerprint(spec, app),
        }
        await binding.current()
        return run, intent


def _run_match(run: AgentRun, intent: dict) -> dict:
    return {
        "id": run.id,
        "entity": AgentRun._entity_name(),
        "context.run_id": run.run_id,
        "context.status": "succeeded",
        "context.user_id": intent["requester_id"],
        "context.workspace_id": intent["workspace_id"],
        "context.thread_id": intent["thread_id"],
        "context.named_profile_attribution.actor_id": intent["actor_id"],
        "context.named_profile_attribution.profile_key": intent["profile_key"],
        "context.named_profile_attribution.published_revision": intent[
            "published_revision"
        ],
    }


async def _read_exact(run: AgentRun, intent: dict, *, confirmed=False) -> dict:
    saved = await AgentRun.find_one({"run_id": run.run_id})
    review = saved.named_profile_review if saved else {}
    if (
        saved is None
        or saved.id != run.id
        or saved.status != "succeeded"
        or saved.user_id != intent["requester_id"]
        or saved.workspace_id != intent["workspace_id"]
        or saved.thread_id != intent["thread_id"]
        or review.get("intent") != intent
        or review.get("fingerprint") != canonical_request_hash(intent)
        or review.get("state") not in {"pending", "confirmed"}
        or (confirmed and review.get("state") != "confirmed")
    ):
        raise _unavailable()
    return review


async def prepare_named_staff_review(
    run_id: str, authenticated_requester: str, draft: AppDraftForReview
) -> dict:
    """Record one exact recap per admitted turn; no approval or effect yet.

    Called only by a trusted producer holding the server draft. Editing the
    draft requires a fresh recap/run, not replacement of a reviewed record.
    """
    run, intent = await _current_intent(run_id, authenticated_requester, draft)
    record = {
        "intent": intent,
        "fingerprint": canonical_request_hash(intent),
        "state": "pending",
    }
    db = get_default_context().database
    await db.find_one_and_update(
        "object",
        {
            **_run_match(run, intent),
            "context.named_profile_review.state": {"$exists": False},
        },
        {"$set": {"context.named_profile_review": record}},
    )
    return await _read_exact(run, intent)


async def confirm_named_staff_review(
    run_id: str,
    authenticated_requester: str,
    current_draft: AppDraftForReview,
    presented_fingerprint: str,
) -> dict:
    """Record the host's explicit Confirm action for the exact rendered recap.

    The caller must be the authenticated review control, not an agent or a
    text parser, and must reread the authoritative App draft. The fingerprint
    is an equality check, never a bearer credential. This historical decision
    does not allow any operation, even if confirmed.
    """
    run, intent = await _current_intent(run_id, authenticated_requester, current_draft)
    review = await _read_exact(run, intent)
    if presented_fingerprint != review["fingerprint"]:
        raise _unavailable()
    db = get_default_context().database
    await db.find_one_and_update(
        "object",
        {
            **_run_match(run, intent),
            "context.named_profile_review.fingerprint": presented_fingerprint,
            "context.named_profile_review.state": "pending",
        },
        {
            "$set": {
                "context.named_profile_review.state": "confirmed",
                "context.named_profile_review.confirmed_at": utc_now_iso(),
            }
        },
    )
    return await _read_exact(run, intent, confirmed=True)
