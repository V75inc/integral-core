"""Scoped decision contract for staged chat writes.

Presentation surfaces are adapters. They may identify the proposal and the
user's choice, but they cannot supply authority: this module re-loads the
server-held staged change and binds it to its principal, workspace, and
conversation before delegating to the existing staging executor.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict

from app.agentive.services.approval_policy import ApprovalEffectClass, effect_class
from app.agentive.services.staging_apply import bless_and_execute
from app.agentive.staging import StagingError, get_token, revoke_token

Decision = Literal["approve", "reject"]
DecisionSource = Literal[
    "chat", "card", "channel", "inbox", "voice", "resident_permission"
]


class StagedWriteProposal(BaseModel):
    """Immutable public decision contract built from a server-held proposal."""

    model_config = ConfigDict(frozen=True)

    proposal_id: str
    principal_id: str
    workspace_id: str
    conversation_id: Optional[str]
    target_id: Optional[str]
    effect_kind: str
    effect_class: ApprovalEffectClass
    summary: str
    human_diff: str
    idempotency_key: Optional[str]
    expires_at: str
    policy_version: str = "integral-staged-write-v1"


def proposal_from_staged(staged: Any) -> StagedWriteProposal:
    """Project the actionable review details without exposing executor payload."""
    payload = getattr(staged, "payload", {}) or {}
    target_id = next(
        (
            str(payload[key])
            for key in (
                "entry_id",
                "track_id",
                "app_id",
                "attachment_id",
                "connector_id",
                "routine_id",
                "resource_id",
            )
            if payload.get(key)
        ),
        None,
    )
    expires = getattr(staged, "expires_at", None)
    return StagedWriteProposal(
        proposal_id=str(staged.token),
        principal_id=str(staged.user_id),
        workspace_id=str(getattr(staged, "workspace_id", "") or ""),
        conversation_id=getattr(staged, "session_id", None),
        target_id=target_id,
        effect_kind=str(staged.kind),
        effect_class=effect_class(str(staged.kind), payload),
        summary=str(staged.summary),
        human_diff=str(staged.diff_human),
        idempotency_key=getattr(staged, "idempotency_key", None),
        expires_at=expires.isoformat() if expires is not None else "",
    )


async def decide_staged_write(
    *,
    principal_id: str,
    proposal_id: str,
    decision: Decision,
    source: DecisionSource,
    workspace_id: Optional[str] = None,
    conversation_id: Optional[str] = None,
    thread_id: Optional[str] = None,
    request: Optional[Any] = None,
    strong_confirmation: bool = False,
    require_current_review: bool = False,
) -> dict[str, Any]:
    """Resolve one current staged proposal through the canonical decision path.

    High-impact/destructive decisions require the explicit card control. A
    model or external text adapter cannot silently turn a natural-language
    approval into that stronger confirmation.
    """
    staged = await get_token(proposal_id)
    if staged is None:
        raise StagingError(
            "unknown_token", "The proposed change is no longer available."
        )
    if staged.user_id != principal_id:
        raise StagingError(
            "wrong_user", "The proposed change is not available to this user."
        )
    if workspace_id is not None and staged.workspace_id != workspace_id:
        raise StagingError(
            "pending_item_changed", "The proposed change is no longer available."
        )
    if conversation_id is not None and staged.session_id != conversation_id:
        raise StagingError(
            "pending_item_changed", "The proposed change is no longer available."
        )
    if require_current_review:
        from app.agentive.staging import get_pending_for_user
        from app.contracts.confirmation import sole_staged_offer
        from app.models.nodes import ChatThread
        from app.services.prompt_queue import get_queue

        thread = await ChatThread.find_one({"id": thread_id}) if thread_id else None
        offer = sole_staged_offer(get_queue(thread)) if thread is not None else None
        if (
            thread is None
            or thread_id != conversation_id
            or thread.user_id != principal_id
            or thread.workspace_id != workspace_id
            or getattr(thread, "pending_question", None)
            or offer is None
            or offer.proposal_id != proposal_id
            or staged.state != "pending"
            or staged.is_expired()
        ):
            raise StagingError(
                "pending_item_changed", "Review the current proposal to decide."
            )
        current = [
            item.token
            for item in await get_pending_for_user(principal_id)
            if item.session_id == conversation_id and item.workspace_id == workspace_id
        ]
        if current != [proposal_id]:
            raise StagingError(
                "pending_item_changed", "Select the exact proposal to review."
            )
    # Explicit card retry resumes the already-approved failed execution through
    # its existing claim/progress cursor; it does not grant a new proposal.
    retry_failed_card = (
        source == "card"
        and staged.state == "blessed"
        and bool(getattr(staged, "last_error", None))
    )
    if decision == "approve" and staged.state != "pending" and not retry_failed_card:
        raise StagingError(
            "pending_item_changed",
            "The proposed change is no longer awaiting a decision.",
        )
    if decision == "reject" and staged.state not in {"pending", "blessed"}:
        raise StagingError(
            "pending_item_changed",
            "The proposed change is no longer awaiting a decision.",
        )

    proposal = proposal_from_staged(staged)
    from app.services.voice_approval_contract import (
        permits_voice_deletion,
        permits_voice_review,
    )

    if (
        staged.kind
        in {"core_assessment_schedule_review", "core_assessment_schedule_activation"}
        and decision == "approve"
        and source != "card"
    ):
        raise StagingError(
            "strong_confirmation_required", "Review this exact assessment on its card."
        )
    if source == "resident_permission":
        from app.services.resident_permissions import holds_permission

        if decision != "approve" or not holds_permission(staged):
            raise StagingError(
                "strong_confirmation_required", "This change needs review."
            )
    if source == "voice" and not permits_voice_review(staged, proposal):
        raise StagingError(
            "strong_confirmation_required", "This change needs its approval card."
        )
    if decision == "approve":
        if proposal.effect_class is ApprovalEffectClass.DESTRUCTIVE_SECURITY and (
            not strong_confirmation
            or (
                source != "card"
                and not (source == "voice" and permits_voice_deletion(staged))
            )
        ):
            raise StagingError(
                "strong_confirmation_required",
                "Open the change details and explicitly confirm this high-impact action.",
            )
        result = await bless_and_execute(
            user_id=principal_id,
            token=proposal_id,
            request=request,
            decision_source=source,
        )
        state = (result.get("staged_change") or {}).get("state", "")
        success = bool(result.get("consumed")) or state == "blessed"
        payload = result
    else:
        rejected = await revoke_token(
            user_id=principal_id, token=proposal_id, decision_source=source
        )
        state = rejected.state
        success = True
        payload = {"ok": True, "staged_change": rejected.to_dict()}

    if success and thread_id:
        from app.models.nodes import ChatThread
        from app.services.prompt_queue import mark_write_item

        thread = await ChatThread.get(thread_id)
        if thread is not None and getattr(thread, "user_id", "") == principal_id:
            await mark_write_item(
                user_id=principal_id,
                thread=thread,
                token=proposal_id,
                status="approved" if decision == "approve" else "rejected",
            )

    return {
        "ok": success,
        "decision": decision,
        "state": state,
        "proposal": proposal.model_dump(mode="json"),
        **payload,
    }


async def respond_to_chat_review(
    *, principal: str, workspace: str, thread, proposal_id: str, text: str, request
):
    """Accept a directly addressed human reply without admitting another resident turn."""
    from app.contracts.confirmation import (
        decision_receipt_state,
        requested_field_change,
        sole_staged_offer,
        typed_review_intent,
    )
    from app.services.prompt_queue import get_queue

    intent = typed_review_intent(text)
    change = requested_field_change(text) if intent == "unclear" else None
    if intent == "unclear" and change is None:
        return {"handled": False}
    offer = sole_staged_offer(get_queue(thread))
    if thread.user_id != principal or thread.workspace_id != workspace:
        raise StagingError(
            "pending_item_changed", "Review this proposal in its original conversation."
        )
    if (
        offer is None
        or offer.proposal_id != proposal_id
        or getattr(thread, "pending_question", None)
    ):
        from app.agentive.staging_store import load_decision_state

        previous = await load_decision_state(
            proposal_id, principal, workspace_id=workspace, conversation_id=thread.id
        )
        if previous is not None:
            return {
                "handled": True,
                "state": previous["state"],
                "already_resolved": True,
                "message": "This proposal already has a closed receipt. No further decision was submitted.",
            }
        return {
            "handled": True,
            "error_code": "pending_item_changed",
            "message": "The review changed. Check the current proposal before deciding.",
        }
    if change:
        from app.agentive.services.entry_proposal_revision import revise_field_from_chat

        try:
            await revise_field_from_chat(
                token=proposal_id,
                user_id=principal,
                workspace_id=workspace,
                thread_id=thread.id,
                label=change[0],
                value=change[1],
            )
        except StagingError as exc:
            return {"handled": True, "message": str(exc), "error_code": exc.code}
        return {
            "handled": True,
            "message": "The revised proposal is ready for your review.",
        }
    if intent == "defer":
        return {"handled": True, "message": "I’ll leave the decision for later."}
    try:
        resolved = await decide_staged_write(
            principal_id=principal,
            workspace_id=workspace,
            thread_id=thread.id,
            conversation_id=thread.id,
            proposal_id=proposal_id,
            decision=intent,
            source="chat",
            request=request,
            require_current_review=True,
        )
    except StagingError as exc:
        return {"handled": True, "message": str(exc), "error_code": exc.code}
    receipt = decision_receipt_state(
        resolved,
        proposal_id=proposal_id,
        principal_id=principal,
        workspace_id=workspace,
        conversation_id=thread.id,
        choice=intent,
    )
    if receipt is None:
        return {
            "handled": True,
            "error_code": "decision_unverified",
            "message": "I could not verify the decision. Check the proposal’s current status.",
        }
    messages = {
        "rejected": "The proposal was rejected.",
        "approved": "Approval was recorded. Application is still unverified.",
        "consumed": "The proposal was approved and applied.",
    }
    return {"handled": True, "state": resolved["state"], "message": messages[receipt]}
