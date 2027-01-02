"""Parallel review never mixes evidence, goals, or review decisions."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.modules.synergy import Policy
from app.modules.synergy_discovery import CheckedAudit, Excerpt, Output, grounded
from app.services import synergy_discovery as d
from app.services import synergy_observer as o
from tests.test_synergy_four_tracks import grant
from tests.test_synergy_inquiry import audit


def test_opt_in_and_binding():
    policy = grant("Lower delays").policy
    base = policy.model_dump()
    assert "parallel_goals" not in base
    for values in (
        [policy.intent.upper()],
        ["One more", "one more"],
        ["\nline break"],
        ["too"],
    ):
        with pytest.raises(ValidationError):
            Policy.model_validate({**base, "parallel_goals": values})
    for extra in ("inbox", "chat", "execute"):
        with pytest.raises(ValidationError):
            Policy.model_validate(
                {**base, "parallel_goals": ["Other goal"], extra: True}
            )
    body = {
        **base,
        "parallel_goals": [
            "Improve quality",
            "Minimize costs",
            "Protect product shelf life",
            "Raise availability",
        ],
    }
    saved = Policy.model_validate(body)
    assert (
        saved.model_dump() == body
        and Policy.model_validate_json(saved.model_dump_json()) == saved
    )


@pytest.mark.asyncio
async def test_same_batch_distinct_goals(monkeypatch):
    g = grant("Prevent delays")
    g = replace(
        g,
        focus_goal=None,
        policy=Policy.model_validate(
            {
                **g.policy.model_dump(),
                "measure": "One delay",
                "parallel_goals": ["Improve product quality", "Minimize costs"],
            }
        ),
    )
    records = tuple(
        Excerpt(str(i), "r", "t", f"Item {i}", value)
        for i, value in enumerate(
            [
                "Ambient air rose",
                "Product turned soft",
                "Routes overlap",
                "One truck empty",
            ]
        )
    )

    def pair(i, index):
        return dict(
            first=i,
            second=i + 1,
            goal_index=index,
            title="Check overlap",
            reason="These observations may overlap.",
            uncertainty="The times need verifying.",
            next_decision="Do times coincide?",
            quote_first=records[i].body,
            quote_second=records[i + 1].body,
        )

    output = Output(links=[pair(0, 1), pair(2, 2)])
    assert not grounded(output, records)
    assert not grounded(output, records, goal_count=1)
    assert not grounded(
        Output(links=[{**pair(0, 1), "goal_index": None}]), records, goal_count=3
    )
    decisions = [
        audit().decisions[0],
        audit("contradicted").decisions[0].model_copy(update={"index": 1}),
    ]
    model = AsyncMock(side_effect=[output, CheckedAudit(decisions=decisions)])
    monkeypatch.setattr(o, "active", AsyncMock(return_value=g.epoch))
    monkeypatch.setattr(d, "recheck", AsyncMock(return_value=records))
    monkeypatch.setattr(d.provider, "_complete", model)
    state, found, ok, calls, count = await d.infer(g, records)
    assert (state, ok, calls, count) == ("suggested", True, 2, 2)
    assert [p["goal_index"] for p in found] == [1]
    data, review = [c.args[1] for c in model.await_args_list]
    assert [x["must_directly_advance"] for x in review["candidates"]] == data[
        "purpose"
    ][1:]
    assert "measure" in data["purpose"][0] and "measure" not in data["purpose"][1]
    assert len(data["entries"]) == 4


def test_unlimited_requires_dual_opt_in():
    policy = grant("Fewer delays").policy
    with pytest.raises(ValidationError):
        d.SourceDiscovery(mode="sources", model=d.provider.MODEL)
    finite = d.SourceDiscovery(mode="sources", model=d.provider.MODEL, calls=4)
    unbounded = d.SourceDiscovery(mode="sources", model=d.provider.MODEL, calls=None)

    def choose(limit):
        return Policy.model_validate({**policy.model_dump(), "daily_reviews": limit})

    assert d.review_limit(finite, policy, True) == 2
    assert d.review_limit(unbounded, policy, True) == 0
    assert d.review_limit(unbounded, choose("unlimited"), False) == 0
    assert d.review_limit(finite, choose("unlimited"), True) == 0
    assert d.review_limit(finite, choose(3), True) == 0
    assert d.review_limit(finite, choose(1), True) == 1
    assert d.review_limit(unbounded, choose(4), True) == 4
    assert d.review_limit(unbounded, choose("unlimited"), True) is None


def test_extra_outcome_retrieval_and_bounds():
    outcomes = ["reliability", "compliance", "packaging", "freshness", "return costs"]
    assert d.matches(
        {"goal_index": 4, "title": "shared route"}, "route COSTS", outcomes
    )
    assert not d.matches({"goal_index": 2, "title": "shared route"}, "costs", outcomes)
    for invalid in (-1, 5, None, True):
        assert not d.matches({"goal_index": invalid}, "costs", outcomes)
