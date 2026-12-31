"""Negative tests for model-driven discovery independent of a topic or domain."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.synergy_discovery import (
    Assessment,
    Audit,
    Excerpt,
    Output,
    grounded,
    packet,
)
from app.services import synergy_discovery as d
from app.services import synergy_observer as observer
from tests.fixtures.synergy_discovery import STORIES, clearance

RECORDS = tuple(
    Excerpt(str(i), "revision", "track", title, body)
    for i, (title, body) in enumerate(STORIES["archive"][2][:2])
)
PAIR = {
    "first": 0,
    "second": 1,
    "title": "A baseline",
    "reason": "A possible comparison, verify both accounts.",
    "quote_first": "1925 diary",
    "quote_second": "1890 plan",
}


def test_no_mixed_disclosure(monkeypatch):
    """Disjoint packets must not authorize a mixed packet."""
    a = clearance(STORIES["archive"][2])
    b = clearance(STORIES["guyana"][2])
    for raw in ("", "{}", "null", '["*"]', json.dumps(a.excerpts + b.excerpts)):
        monkeypatch.setenv(d.ENV, raw)
        assert not d.permitted(a)
    monkeypatch.setenv(d.ENV, json.dumps([a.excerpts, b.excerpts]))
    assert d.permitted(a) and d.permitted(b)
    assert not d.permitted(
        clearance([STORIES["archive"][2][0], STORIES["guyana"][2][0]])
    )
    assert not RECORDS[0].allowed(b)
    assert set(packet("Identify patterns", RECORDS)["entries"][0]) == {
        "title",
        "body",
        "id",
    }


@pytest.mark.parametrize(
    "patch",
    [
        {"first": 2},
        {"second": 0},
        {"quote_first": "invented"},
        {"quote_second": "1925 diary"},
        {"title": "<script>"},
        {"reason": "Visit https://example.org to discuss."},
    ],
)
def test_no_unsupported_links(patch):
    """Withhold ungrounded identifiers, unsafe output and inaccurate quotes."""
    assert not grounded(Output(links=[{**PAIR, **patch}]), RECORDS)


def test_review_requires_exact_coverage():
    """Require one complete decision per candidate."""
    decision = Assessment(
        index=0,
        assessment="Direct connection",
        purpose_fit="direct",
        support="usable",
        grounded=True,
    )
    for changes in (
        {"support": "withdrawn"},
        {"purpose_fit": "tangential"},
        {"grounded": False},
    ):
        assert not Audit(decisions=[decision.model_copy(update=changes)]).accepted(
            [PAIR]
        )
    for decisions in ([decision], [decision, decision]):
        with pytest.raises(ValueError, match="Incomplete"):
            Audit(decisions=decisions).accepted([PAIR, PAIR])


@pytest.mark.asyncio
async def test_authority_expires_between_passes(monkeypatch):
    """Losing authority prevents further disclosure or promotion."""
    grant = SimpleNamespace(policy=SimpleNamespace(intent="Test intent"), epoch="1")
    monkeypatch.setattr(observer, "active", AsyncMock(side_effect=["1", None]))
    monkeypatch.setattr(d, "sources", AsyncMock(return_value=RECORDS))
    complete = AsyncMock(return_value=Output(links=[PAIR]))
    monkeypatch.setattr(d.provider, "_complete", complete)
    assert await d.infer(grant, RECORDS) == ("stale", [], False, 1, 1)
    complete.assert_awaited_once()


def test_bad_neighbor_cannot_be_published_or_block_a_valid_lead():
    """Check candidates separately and always require grounding and full review."""
    bad = {**PAIR, "reason": "x" * 281}
    result = Output.model_validate_json(json.dumps({"links": [bad, PAIR]}))
    assert len(result.links) == len(grounded(result, RECORDS)) == 1
    assert result.links[0].title == PAIR["title"]
    for links in ([bad], [bad, bad], [bad, PAIR, PAIR, PAIR, PAIR]):
        with pytest.raises(ValueError):
            Output.model_validate_json(json.dumps({"links": links}))


def test_watch_scope_authorizes_one_signed_installation(monkeypatch):
    """Host clearance for one installation does not open another or a fixed excerpt."""
    scope = d.SourceDiscovery(mode="sources", calls=8, model=d.provider.MODEL)
    excerpt = Excerpt("42", "1", "Track", "", "An ordinary post with no title.")
    assert excerpt.allowed(scope)
    assert not Excerpt("42", "2", "Track", "", "  ").allowed(scope)
    assert not Excerpt("42", "3", "Track", "Update", "x" * 641).allowed(scope)
    monkeypatch.delenv(d.SOURCE_ENV, raising=False)
    monkeypatch.setenv(d.ENV, json.dumps([excerpt.digest()]))
    assert not d.permitted(scope, "a" * 64)
    monkeypatch.setenv(d.SOURCE_ENV, json.dumps(["a" * 64]))
    assert d.permitted(scope, "a" * 64)
    assert not d.permitted(scope, "b" * 64)
    assert not d.permitted(scope)
