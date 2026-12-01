"""Ordinary modality and presentation planning without approval effects."""

from app.contracts.confirmation import (
    confirmation_presentation,
    plan_confirmation_engagement,
)


def test_chat_and_voice_choose_adapters_for_the_same_review():
    assert (
        confirmation_presentation(modality="chat", spoken_projection_available=True)
        == "modal"
    )
    assert (
        confirmation_presentation(modality="voice", spoken_projection_available=True)
        == "spoken"
    )
    assert (
        confirmation_presentation(modality="voice", spoken_projection_available=False)
        == "visual_review_required"
    )


def test_engagement_keeps_ordered_independent_offers_and_canonical_batch():
    plan = plan_confirmation_engagement(
        {
            "status": "open",
            "items": [
                {
                    "id": "a",
                    "kind": "staged_write",
                    "status": "pending",
                    "token": "proposal-a",
                    "write_kind": "create_entry",
                },
                {
                    "id": "b",
                    "kind": "staged_write",
                    "status": "pending",
                    "token": "proposal-b",
                    "write_kind": "update_app",
                },
                {
                    "id": "c",
                    "kind": "staged_write",
                    "status": "approved",
                    "token": "proposal-c",
                    "write_kind": "create_entry",
                },
                {
                    "id": "d",
                    "kind": "staged_write",
                    "status": "pending",
                    "token": "proposal-d",
                    "write_kind": "batch",
                },
            ],
        }
    )
    assert plan.count == 3
    assert [offer.proposal_id for offer in plan.offers] == [
        "proposal-a",
        "proposal-b",
        "proposal-d",
    ]
    assert [offer.effect_kind for offer in plan.offers] == [
        "create_entry",
        "update_app",
        "batch",
    ]


def test_engagement_preserves_clarification_without_making_it_an_approval():
    plan = plan_confirmation_engagement(
        {
            "status": "open",
            "items": [{"id": "q", "kind": "question", "status": "pending"}],
        }
    )
    assert plan.count == 1
    assert plan.offers[0].family == "question"
    assert plan.offers[0].proposal_id is None
    assert not plan_confirmation_engagement({"status": "closed", "items": []}).offers


def test_next_offer_is_derived_from_fresh_canonical_queue_after_receipt():
    queue = {
        "status": "open",
        "items": [
            {
                "kind": "staged_write",
                "status": "pending",
                "token": "a",
                "write_kind": "create_entry",
            },
            {
                "kind": "staged_write",
                "status": "pending",
                "token": "b",
                "write_kind": "update_app",
            },
        ],
    }
    initial = plan_confirmation_engagement(queue)
    assert initial.current_offer.proposal_id == "a"
    # A modality change affects presentation only, not the current offer.
    assert (
        confirmation_presentation(modality="voice", spoken_projection_available=True)
        == "spoken"
    )
    assert (
        confirmation_presentation(modality="chat", spoken_projection_available=True)
        == "modal"
    )
    assert plan_confirmation_engagement(queue) == initial
    # This is a supplied canonical receipt state, not an action by the planner.
    queue["items"][0]["status"] = "approved"
    updated = plan_confirmation_engagement(queue)
    assert updated.current_offer.proposal_id == "b"
    assert initial.current_offer.proposal_id == "a"


def test_complete_direct_reply_distinguishes_decisions_and_deferrals():
    from app.contracts.confirmation import typed_review_intent

    for text, expected in [
        ("Yes, go ahead.", "approve"),
        ("Please approve this change.", "approve"),
        ("No, thanks.", "reject"),
        ("Reject the proposal.", "reject"),
        ("Not yet.", "defer"),
        ("Maybe later", "defer"),
        ("Yes?", "unclear"),
        ("Yes, after I speak with Sam", "unclear"),
        ("Could you explain?", "unclear"),
    ]:
        assert typed_review_intent(text) == expected


def test_conversational_correction_preserves_a_literal_and_is_never_approval():
    from app.contracts.confirmation import requested_field_change, typed_review_intent

    for label, value in [
        ("Title", "Test Task Two"),
        ("Priority", "High"),
        ("Venue", "East Hall"),
    ]:
        reply = f'Please change the {label} to "{value}".'
        assert requested_field_change(reply) == (label, value)
        assert typed_review_intent(reply) == "unclear"
    assert requested_field_change("Yes, but set Status to Open") == ("Status", "Open")
    assert typed_review_intent("Yes, but set Status to Open") == "unclear"
    for discussion in (
        "Yes, but change the title first.",
        "Could we change it?",
        "Set Title to North and Status to Open",
    ):
        assert requested_field_change(discussion) is None
        assert typed_review_intent(discussion) == "unclear"
