"""Transport-neutral, read-only confirmation engagement planning.

Engagement describes presentation, never an approval, a proof of human consent,
or a grant. A canonical batch is one queue item; independent proposals remain
independent items. Adapters must obtain current, authorized review details from
Core before showing or speaking an item.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Mapping

Modality = Literal["chat", "voice"]
Presentation = Literal["modal", "spoken", "visual_review_required"]


@dataclass(frozen=True)
class ConfirmationOffer:
    """Identity of a pending item, not evidence that it can be decided."""

    family: str
    item_id: str | None
    proposal_id: str | None
    effect_kind: str | None


@dataclass(frozen=True)
class ConfirmationEngagement:
    """Ordered presentation inventory from a single canonical queue snapshot."""

    offers: tuple[ConfirmationOffer, ...]

    @property
    def count(self) -> int:
        return len(self.offers)

    @property
    def current_offer(self) -> ConfirmationOffer | None:
        """Next presentation in canonical order, never a decision credential."""
        return self.offers[0] if self.offers else None


def plan_confirmation_engagement(
    queue: Mapping[str, Any],
) -> ConfirmationEngagement:
    """Keep canonical queue order and identity; do not interpret decisions."""
    if queue.get("status") != "open":
        return ConfirmationEngagement(())
    offers = []
    for item in queue.get("items") or []:
        if not isinstance(item, Mapping) or item.get("status") != "pending":
            continue
        family = item.get("kind")
        if not isinstance(family, str) or not family:
            continue
        offers.append(
            ConfirmationOffer(
                family=family,
                item_id=item.get("id"),
                proposal_id=item.get("token") if family == "staged_write" else None,
                effect_kind=(
                    item.get("write_kind") if family == "staged_write" else None
                ),
            )
        )
    return ConfirmationEngagement(tuple(offers))


def sole_staged_offer(queue: Mapping[str, Any]) -> ConfirmationOffer | None:
    """A conversational reply can address exactly one outstanding review."""
    offers = plan_confirmation_engagement(queue).offers
    if len(offers) != 1 or not offers[0].proposal_id:
        return None
    # Unknown pending items cannot silently make a competing review disappear.
    if (
        sum(
            1
            for item in queue.get("items", ())
            if not isinstance(item, Mapping) or item.get("status") == "pending"
        )
        != 1
    ):
        return None
    return offers[0]


ReplyIntent = Literal["approve", "reject", "defer", "unclear"]


# These are assistant-origin observations. Only the direct reply endpoint
# accepts a human decision. Keep the resident acknowledgement closed-vocabulary.
VOICE_REVIEW_OBSERVATIONS = {
    "approve": "The voice agent interpreted the reply as yes.",
    "reject": "The voice agent interpreted the reply as no.",
    "defer": "The voice agent interpreted the reply as not yet.",
    "dismiss": "The voice agent understood that you wanted to move on from this question.",
}


def voice_observation_receipt(text: str) -> str:
    """Acknowledge a bounded spoken interpretation without recording a decision."""
    replies = {
        "approve": "Confirm on screen to apply the change.",
        "reject": "To decline it, reply no on screen.",
        "defer": "We can come back to it later.",
        "dismiss": "Sure, let’s move on.",
    }
    for decision, observation in VOICE_REVIEW_OBSERVATIONS.items():
        if text == observation:
            return replies[decision]
    raise ValueError("Unknown voice review interpretation")


def requested_field_change(text: str) -> tuple[str, str] | None:
    """A literal replacement request, independent of the App's field vocabulary."""
    match = re.fullmatch(
        r"(?:yes,? but )?(?:please )?(?:change|set|update) (?:the )?([\w][\w -]{0,60}?) to "
        r'(?:"([^"\n]{1,500})"|“([^”\n]{1,500})”|([^.,!?;\n]{1,120}))[.!]?',
        text.strip(),
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    label, quoted, typographic, plain = match.groups()
    if plain and re.search(
        r"\b(?:if|unless|and|but|instead of)\b", plain, flags=re.IGNORECASE
    ):
        return None
    return label.strip(), (quoted or typographic or plain).strip()


def typed_review_intent(text: str) -> ReplyIntent:
    """Read the complete, directly addressed user reply; preserve questions and conditions."""
    if not isinstance(text, str) or not 0 < len(text) <= 180:
        return "unclear"
    words = " ".join(text.casefold().strip().rstrip(".!").split())
    if re.fullmatch(
        r"(?:not (?:now|yet)|maybe later|later|wait|hold (?:on|off)|defer)(?: please)?",
        words,
    ):
        return "defer"
    target = r"(?:(?: this| that| the) (?:change|proposal|request)| it)?"
    if re.fullmatch(
        rf"(?:yes(?:,? please)?|please do|go for it|(?:yes,? )?(?:go ahead|please proceed)|(?:yes,? )?(?:i |please )?(?:approve|confirm){target})",
        words,
    ):
        return "approve"
    if re.fullmatch(
        rf"(?:no(?:,? thanks)?|(?:no,? )?(?:i |please )?(?:reject|decline){target})",
        words,
    ):
        return "reject"
    return "unclear"


def confirmation_presentation(
    *, modality: Modality, spoken_projection_available: bool
) -> Presentation:
    """Choose presentation from modality and a server-qualified projection.

    A missing spoken projection is not permission to infer or summarize details
    that the review contract cannot represent.
    """
    if modality == "chat":
        return "modal"
    if modality == "voice" and spoken_projection_available:
        return "spoken"
    return "visual_review_required"


def decision_receipt_state(
    resolved, *, proposal_id, principal_id, workspace_id, conversation_id, choice
):
    """Read only the result of the canonical decision for this exact offer."""
    if not isinstance(resolved, Mapping):
        return None
    proposal = resolved.get("proposal")
    if (
        not isinstance(proposal, dict)
        or resolved.get("decision") != choice
        or proposal.get("proposal_id") != proposal_id
        or proposal.get("principal_id") != principal_id
        or proposal.get("workspace_id") != workspace_id
        or proposal.get("conversation_id") != conversation_id
    ):
        return None
    state = resolved.get("state")
    if choice == "reject" and resolved.get("ok") is True and state == "revoked":
        return "rejected"
    if choice == "approve":
        if (
            resolved.get("ok") is True
            and state == "consumed"
            and resolved.get("consumed") is True
        ):
            return "consumed"
        if state == "blessed" and resolved.get("ok") is True:
            return "approved"
    return None
