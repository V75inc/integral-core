"""Pure checks, no workspace mutations or inference."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.modules.synergy import Policy
from app.modules.synergy_discovery import purposes, reviewed_words


def test_optional_goal_guidance_is_bound_by_outcome():
    p = Policy(
        purpose="discover.v1",
        intent="Reduce cost",
        measure="Per trip",
        parallel_goals=("Improve shelf life", "Prevent delays"),
    )
    base = p.model_dump()
    assert "parallel_guidance" not in base
    note = {
        "outcome": "Prevent delays",
        "priorities": "Keep the same shift",
        "measure": "Late arrivals",
    }
    policy = Policy.model_validate({**base, "parallel_guidance": [note]})
    assert Policy.model_validate(policy.model_dump()) == policy
    assert purposes(policy) == [
        {"index": 0, "outcome": "Reduce cost", "measure": "Per trip"},
        {"index": 1, "outcome": "Improve shelf life"},
        {"index": 2, **note},
    ]
    for rows in (
        [note, note],
        [{**note, "outcome": "Wrong goal"}],
        [{**note, "execute": True}],
        [{**note, "priorities": "two\nlines"}],
    ):
        with pytest.raises(ValidationError):
            Policy.model_validate({**base, "parallel_guidance": rows})


def test_observations_survive_without_inferred_failure_or_cause():
    records = [
        SimpleNamespace(public=lambda: {"text": "The test suspended the air curtain."})
    ]
    quotes = ["before loading", "during the test"]
    title, reason = reviewed_words(
        {
            "title": "Test caused loss",
            "reason": "The air curtain failed during the test.",
        },
        records,
        quotes,
    )
    assert "caused" not in title and "failed" not in reason
    assert all(word in reason for word in quotes)
    plain = "The tallies might indicate a timing issue."
    assert (
        reviewed_words(
            {"title": "A timing question", "reason": plain}, records, quotes
        )[1]
        == plain
    )


def test_hedging_cannot_exclude_a_competing_explanation():
    records = [
        SimpleNamespace(public=lambda: {"body": "The upload queue was empty."}),
        SimpleNamespace(public=lambda: {"body": "The job finished after midnight."}),
    ]
    link = {
        "title": "Slow upload",
        "reason": "The network, not the database, might explain the delay.",
    }
    quotes = ["queue was empty", "finished after midnight"]
    _, text = reviewed_words(link, records, quotes)
    assert "not the database" not in text and all(q in text for q in quotes)
    assert link["reason"].startswith("The network, not the database,")


def test_reviewed_clock_order_never_invents_a_date():
    from app.modules.synergy_discovery import reviewed_countercheck

    for text in (
        "If 18:25 came before 17:15, reconsider.",
        "If 17:15 came after 18:25, reconsider.",
    ):
        result = reviewed_countercheck(text)
        assert "verify the dates" in result and "18:25" in result and "17:15" in result
    for text in (
        "If 17:15 came before 18:25, reconsider.",
        "If the shipment never arrived, reconsider.",
    ):
        assert reviewed_countercheck(text) == text
