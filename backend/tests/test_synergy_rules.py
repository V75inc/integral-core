"""Purpose and authority controls checked without any runtime registration."""

from dataclasses import replace

import pytest

from app.modules.synergy import PURPOSES, Evidence, Policy, action, choose_channel, fits


def test_pairs():
    """Use the same evaluator on separate dispatch and volunteer data."""
    for purpose, goal, kind in [
        ("operations.v1", "D7", "barcode reader"),
        ("workshop.v1", "HTML", "HTML mentor"),
    ]:
        assert PURPOSES[purpose].offers != PURPOSES[purpose].needs
        a = Evidence("a", "1", "need", goal, kind, 2)
        b = Evidence("b", "1", "offer", goal, kind, 3)
        outcomes = [
            fits(a, x)
            for x in [
                b,
                replace(b, units=2),
                replace(b, units=1),
                replace(b, goal="elsewhere"),
                replace(b, resource="other"),
                replace(b, role="interest"),
                replace(b, role="like"),
                replace(b, units=True),
                replace(b, id="a"),
                replace(b, revision=""),
                None,
                replace(b, goal=goal + " "),
            ]
        ]
        assert outcomes == [True, True] + [False] * 10
        assert not fits(a, b, 2) and fits(a, b, 1)


def test_intervention():
    """Exercise independent read, suggest, interrupt and execute choices."""
    active = {
        "enabled": True,
        "needs": True,
        "offers": True,
        "suggest": True,
        "inbox": True,
    }
    grants = frozenset(["inbox", "flag"])
    assert choose_channel(Policy(), grants) is None
    assert choose_channel(Policy(**active), grants) == "inbox"
    both = Policy(**active, chat=True)
    assert choose_channel(both, grants | {"chat"}) == "chat"
    assert choose_channel(both, grants | {"chat"}, uncertain=True) is None
    assert (
        choose_channel(Policy(**active, chat=True, first="inbox"), grants | {"chat"})
        == "inbox"
    )
    for reason in ("uncertain", "claimed"):
        assert choose_channel(Policy(**active), grants, **{reason: True}) is None
    assert choose_channel(Policy(**active), frozenset()) is None
    for bad in (
        {"chat": True, "enabled": False},
        {"external": True},
        {"offers": False},
        {"spare": -1},
        {"spare": True},
        {"identity": "other"},
        {"outbound": "any"},
    ):
        with pytest.raises(ValueError):
            Policy(**{**active, **bad})
    assert action(Policy(**active, operation="flag"), grants) == "denied"
    assert action(Policy(**active, operation="flag", execute=True), grants) == "preview"
    assert (
        action(Policy(**active, operation="flag", execute=True, dry_run=False), grants)
        == "flag"
    )
    assert (
        action(
            Policy(**active, operation="reserve", execute=True, dry_run=False), grants
        )
        == "denied"
    )
