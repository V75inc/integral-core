"""Transport-neutral, read-only confirmation engagement planning.

Engagement describes presentation, never an approval, a proof of human consent,
or a grant. A canonical batch is one queue item; independent proposals remain
independent items. Adapters must obtain current, authorized review details from
Core before showing or speaking an item.
"""

from __future__ import annotations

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
