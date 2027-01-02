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
    "uncertainty": "The original reference levels may differ.",
    "next_decision": "Can both observations be compared?",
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
        {"uncertainty": "www.example.org"},
        {"next_decision": "Contact <private> now."},
        {"reason": "Visit https://example.org to discuss."},
    ],
)
def test_no_unsupported_links(patch):
    """Withhold ungrounded identifiers, unsafe output and inaccurate quotes."""
    assert not grounded(Output(links=[{**PAIR, **patch}]), RECORDS)


@pytest.mark.parametrize("missing", ["uncertainty", "next_decision"])
def test_new_proposals_must_explain_limits_and_a_human_decision(missing):
    """Withhold incomplete model responses while allowing old reviewed receipts to render."""
    with pytest.raises(ValueError):
        Output(links=[{k: v for k, v in PAIR.items() if k != missing}])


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


@pytest.mark.asyncio
async def test_insight_index_is_bounded_and_scoped(monkeypatch):
    """Newest proof wins. An old pair cannot override a later negative review."""
    grant = SimpleNamespace(workspace="w", app="s", epoch="current", actor="a")
    pos = SimpleNamespace(watch_snapshot="", insight_history=[])
    rows = {}

    async def lookup(cls, key):
        assert cls is d.DiscoveryRun
        return rows.get(key)

    monkeypatch.setattr(d, "fresh", lookup)

    async def review(key, ids, matched=True):
        rows[key] = SimpleNamespace(
            workspace="w",
            installation="s",
            epoch="current",
            actor="a",
            model=d.provider.MODEL,
            route=d.provider.ROUTE,
            snapshot=key,
            version=d.VERSION,
            verified=True,
            state="suggested" if matched else "no_match",
            inputs=ids,
            links=(
                [{"first": n, "second": n + 1} for n in range(0, len(ids), 2)]
                if matched
                else []
            ),
        )
        await d.remember(grant, pos, [SimpleNamespace(id=i) for i in ids], key)
        pos.watch_snapshot = key
        return [(r["snapshot"], r["indices"]) for r in pos.insight_history]

    assert await review("a", "12") == []
    assert await review("b", "34") == [("a", [0])]
    assert await review("c", "21") == [("b", [0])]
    assert await review("d", "34", matched=False) == [("c", [0])]
    rows["c"].epoch = "different"
    assert await review("e", "56") == []
    await review("f", "78")
    await review("g", "90")
    await review("h", "abcdef")
    assert await review("i", "gh") == [("h", [0, 1, 2]), ("g", [0])]
    assert await review("j", "ij") == [("i", [0]), ("h", [0, 1, 2])]
    assert await review("k", "kl") == [("j", [0]), ("i", [0]), ("h", [0, 1])]
    assert await review("l", "mn") == [("k", [0]), ("j", [0]), ("i", [0])]
    assert "f" in [ref["snapshot"] for ref in pos.insight_archive]
    await review("m", "87", matched=False)
    assert "f" not in [ref["snapshot"] for ref in pos.insight_archive]
    for i in range(32):
        await review(str(i), [str(i) + suffix for suffix in "abcd"])
    assert len(pos.insight_archive) == d.ARCHIVE_BATCHES
    assert sum(len(r["indices"]) for r in pos.insight_archive) == d.ARCHIVE_LINKS
    assert all(set(r) == {"snapshot", "indices"} for r in pos.insight_archive)
