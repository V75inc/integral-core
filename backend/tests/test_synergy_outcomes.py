"""Independent Outcome scope and Guardrails. No workspace data or model calls."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace as Row
from unittest.mock import AsyncMock

import pytest

from app.modules.synergy_discovery import Excerpt, Output
from app.modules.synergy_outcomes import Outcome, authorized_context, outcome_schema
from app.services import synergy_discovery as d
from app.services import synergy_observer as o
from app.services import synergy_stream as stream
from tests.test_synergy_inquiry import audit
from tests.test_synergy_native_goals import native

CONTEXT = "n.Track.dispatch"
OTHER = "n.Track.notes"
RULE = {
    "id": "00000000-0000-4000-8000-000000000001",
    "rule": "Never infer a driver from a schedule.",
}
ACTIVE = {"stage": "Active", "synergy_context": [CONTEXT], "guardrails": [RULE]}


def scope(key="a", version="1"):
    g = native()
    row = dict(
        id="n.Entry." + key,
        version=version,
        title="Trace the van",
        focus="",
        target="",
        path="/van",
        context=(CONTEXT,),
        guardrails=(RULE["rule"],),
    )
    return replace(
        g,
        policy=g.policy.model_copy(update={"offers": True}),
        inputs=tuple(
            Row(track=t, type_id="event", app="source") for t in (OTHER, CONTEXT)
        ),
        goal_snapshot=(row,),
    )


def test_shape_and_ownership():
    assert [f["key"] for f in outcome_schema()["fields"]] == [
        "target",
        "synergy_context",
        "guardrails",
        "stage",
        "review",
    ]
    assert not Outcome.parse({"stage": "Draft"}).context
    model = Outcome.parse(ACTIVE)
    assert authorized_context(scope(), model)
    assert not authorized_context(scope(), replace(model, context=("n.Track.foreign",)))
    assert stream.selected(scope()) == [(CONTEXT, "event")]
    assert (
        stream.selected(
            replace(scope(), policy=scope().policy.model_copy(update={"offers": False}))
        )
        == []
    )


@pytest.mark.parametrize(
    "invalid",
    [
        {"synergy_context": []},
        {"synergy_context": [CONTEXT, CONTEXT]},
        {"synergy_context": "all"},
        {"guardrails": []},
        {"guardrails": [dict(RULE, rule=" ")]},
        {"guardrails": [RULE, dict(RULE, rule="Something different")]},
        {"guardrails": [dict(RULE, id="not an id")]},
        {"guardrails": [dict(RULE, owner="another outcome")]},
    ],
)
def test_ambiguous_or_empty_configuration_refused(invalid):
    with pytest.raises(ValueError):
        Outcome.parse({**ACTIVE, **invalid})


def test_distinct_even_with_same_title_and_evidence():
    rows = [scope(), scope("b"), scope(version="2")]
    assert len({d.position_key(g) for g in rows}) == 3
    assert len({stream.mark_id(g, "input") for g in rows}) == 3
    assert len({d.run_id(g, ()) for g in rows}) == 3


@pytest.mark.asyncio
async def test_fair_context_rotation(monkeypatch):
    a, b = scope(), scope("b")
    monkeypatch.setattr(d, "fresh", AsyncMock(side_effect=[Row(last=90), Row(last=70)]))
    result = await d.next_outcome(
        replace(a, goal_snapshot=None), a.goal_snapshot + b.goal_snapshot
    )
    assert result.goal_snapshot == b.goal_snapshot


@pytest.mark.asyncio
@pytest.mark.parametrize("withdraw", [False, True])
async def test_scope_on_both_calls_and_withdrawal_during_challenge(
    monkeypatch, withdraw
):
    g = scope()
    records = (
        Excerpt("a", "r", CONTEXT, "Manifest", "Vehicle 3 arrived"),
        Excerpt("b", "r", CONTEXT, "Register", "Gate 7 was offline"),
    )
    found = Output(
        links=[
            dict(
                first=0,
                second=1,
                title="Trace the arrival",
                reason="The gate may have missed it.",
                uncertainty="We need the time.",
                next_decision="Do the times overlap?",
                quote_first=records[0].body,
                quote_second=records[1].body,
            )
        ]
    )
    active = g.epoch
    blocked, release = asyncio.Event(), asyncio.Event()

    async def current(*args):
        return active

    calls = []

    async def model(prompt, body, *args):
        calls.append(body)
        if len(calls) == 1:
            return found
        blocked.set()
        await release.wait()
        return audit()

    monkeypatch.setattr(o, "active", current)
    monkeypatch.setattr(d, "recheck", AsyncMock(return_value=records))
    monkeypatch.setattr(d.provider, "_complete", model)
    task = asyncio.create_task(d.infer(g, records))
    try:
        await asyncio.wait_for(blocked.wait(), 1)
        if withdraw:
            active = None
    finally:
        release.set()
    state, links, verified, count, _ = await task
    assert count == 2
    assert (
        calls[0]["purpose"]
        == calls[1]["purpose"]
        == calls[1]["candidates"][0]["must_directly_advance"]
    )
    assert calls[0]["purpose"]["guardrails"] == [RULE["rule"]]
    assert calls[1]["observations"] == calls[0]["entries"]
    assert (state, len(links), verified) == (
        ("stale", 0, False) if withdraw else ("suggested", 1, True)
    )


@pytest.mark.asyncio
async def test_one_shared_pair_two_independent_assessments(monkeypatch):
    a, b = scope(), scope("b")
    rows = a.goal_snapshot + b.goal_snapshot

    def result(*args):
        return dict(
            goal={"discovery": "suggested"}, proposal={"request": "r", "offer": "s"}
        )

    monkeypatch.setattr(
        "app.services.permissions.can_view_track", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(d, "fresh", AsyncMock(return_value=Row(title="Dispatch")))
    monkeypatch.setattr(d, "active_outcomes", AsyncMock(return_value=rows))
    monkeypatch.setattr(d, "_landscape", AsyncMock(side_effect=result))
    monkeypatch.setattr(o, "active", AsyncMock(return_value=a.epoch))
    merged = await d.outcome_landscape(
        replace(a, goal_snapshot=None), "owner", rows, None, False, ""
    )
    assert [v["outcomeId"] for v in [merged["proposal"], *merged["others"]]] == [
        "n.Entry.a",
        "n.Entry.b",
    ]


@pytest.mark.asyncio
async def test_full_window_reopens_only_selected_sources(monkeypatch):
    g = scope()
    prior = [str(i) for i in range(stream.WINDOW)]
    pos = Row(watch_ids=prior, watch_snapshot="previous")
    current = {k: Excerpt(k, "1", CONTEXT, "Prior", "Scheduled run") for k in prior}
    current["arrival"] = Excerpt(
        "arrival", "1", CONTEXT, "Arrival", "Vehicle arrived at gate"
    )
    monkeypatch.setattr(stream, "open_question", AsyncMock(return_value=set()))
    monkeypatch.setattr(stream, "page", AsyncMock(return_value=([], None)))
    assert await stream.context(g, pos, current, ["arrival"]) == ()
    calls = stream.page.await_args_list
    assert 1 <= len(calls) <= 3
    assert {call.args[2] for call in calls} == {CONTEXT}


@pytest.mark.asyncio
async def test_field_reads_share_only_identically_scoped_data_within_one_response(
    monkeypatch,
):
    g = scope()
    other = replace(g, goal_snapshot=({**g.goal_snapshot[0], "context": (OTHER,)},))
    sample = Excerpt("one", "1", CONTEXT, "Event", "First version")
    calls = AsyncMock(side_effect=[(sample,), (), ()])
    monkeypatch.setattr(stream, "read", calls)
    view = d._FieldRead()
    assert await view.read(g, ["one"]) == (sample,)
    assert await view.read(scope("b"), ["one"]) == (sample,)
    assert await view.read(other, ["one"]) == ()
    assert await d._FieldRead().read(g, ["one"]) == ()
    assert calls.await_count == 3
    changed = AsyncMock(return_value=())
    monkeypatch.setattr(d, "recheck", changed)
    view.depend(g, [(sample,), (sample,)], None)
    assert not await view.current()
    changed.assert_awaited_once_with(g, (sample,))


@pytest.mark.asyncio
async def test_field_rechecks_in_bounded_pages_and_rejects_rotating_history(
    monkeypatch,
):
    g = scope()
    view = d._FieldRead()
    rows = tuple(
        Excerpt(str(i), "r", CONTEXT, "Event", "Observation") for i in range(51)
    )
    pos = Row(id="pos", watch_snapshot="old", insight_history=[], insight_archive=[])
    view.depend(g, [rows], pos)
    check = AsyncMock(side_effect=lambda s, b: b)
    monkeypatch.setattr(d, "recheck", check)
    monkeypatch.setattr(
        d,
        "fresh",
        AsyncMock(return_value=Row(**{**vars(pos), "watch_snapshot": "new"})),
    )
    assert not await view.current()
    assert [len(c.args[1]) for c in check.await_args_list] == [24, 24, 3]


@pytest.mark.asyncio
async def test_last_check_uses_only_current_outcome_positions(monkeypatch):
    from app.services import synergy_decisions, synergy_goals

    a, b = scope(), scope("b")
    rows = a.goal_snapshot + b.goal_snapshot
    monkeypatch.setattr(synergy_goals, "active_outcomes", AsyncMock(return_value=rows))
    stale = d.position_key(replace(a, goal_snapshot=None))
    stamps = {d.position_key(a): 100, d.position_key(b): 200, stale: 900}

    async def lookup(cls, key):
        return (
            Row(
                last=stamps[key], sweep=1, last_route="test", discovery_status="waiting"
            )
            if key in stamps
            else None
        )

    monkeypatch.setattr(synergy_decisions, "fresh", lookup)
    assert (await o.runtime(replace(a, goal_snapshot=None)))["last"] == 200
    assert (await o.runtime(a))["last"] == 100
    assert await o.runtime(scope(version="edited")) is None
    synergy_goals.active_outcomes.return_value = ()
    assert await o.runtime(replace(a, goal_snapshot=None)) is None
