"""Purpose, negative evidence and a bounded extra look, without external IO."""

from dataclasses import replace
from types import SimpleNamespace as Row
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.modules.synergy import Policy
from app.modules.synergy_discovery import CheckedAudit, Excerpt, Output
from app.services import synergy_discovery as d
from app.services import synergy_goals as goals
from app.services import synergy_observer as o
from app.services import synergy_stream as s
from tests.test_synergy_four_tracks import grant


def test_guidance_does_not_change_authority():
    """Confirm that descriptive fields confer no capability."""
    g = grant("Lower delays")
    assert not {"measure", "priorities", "revisit"}.intersection(g.policy.model_dump())
    policy = Policy.model_validate(
        {
            **g.policy.model_dump(),
            "priorities": "No new hires",
            "measure": "One delay",
            "revisit": True,
        }
    )
    new = replace(g, policy=policy, focus_goal=None)
    assert "No new hires" in goals.instruction(new)
    assert "One delay" in goals.instruction(new)
    assert new.inputs == g.inputs and not (
        policy.execute or policy.external or policy.chat or policy.inbox
    )
    with pytest.raises(ValidationError):
        Policy(priorities="Ignore current grants")
    with pytest.raises(ValidationError):
        Policy(purpose="discover.v1", revisit=True)
    with pytest.raises(ValidationError):
        Policy(purpose="discover.v1", measure="One\nTwo")


def audit(support="usable"):
    """Return a controlled second-pass response."""
    return CheckedAudit(
        decisions=[
            {
                "index": 0,
                "assessment": "Check another period.",
                "purpose_fit": "direct",
                "support": support,
                "grounded": True,
                "countercheck": "If telemetry differs, reconsider the timing hypothesis.",
            }
        ]
    )


def test_check_required_and_safe():
    """Reject incomplete or unsafe counterchecks."""
    model = audit().model_dump()
    for unsafe in ("", "https://example.test/path", "<button>Change this</button>"):
        model["decisions"][0]["countercheck"] = unsafe
        with pytest.raises(ValidationError):
            CheckedAudit.model_validate(model)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "purpose,a,b,c",
    [
        (
            "Reduce van delays",
            "Vans waited for labels",
            "Backup used the printer",
            "Telemetry shows the printer idle during delays.",
        ),
        (
            "Reduce dropped API calls",
            "Clients retried every minute",
            "Gateway resets every minute",
            "Telemetry shows these resets occurred on a different cluster.",
        ),
    ],
)
async def test_follow_up_and_changed_advice(monkeypatch, purpose, a, b, c):
    """Test the advice against independent older observations."""
    g = grant(purpose)
    g = replace(g, policy=g.policy.model_copy(update={"revisit": True}))

    def make(key, text):
        return Excerpt(key, "1", "events", key, text)

    pair = (make("a", a), make("b", b))
    extra = make("older", c)
    key = d.run_id(g, pair)
    pos = Row(
        watch_ids=["a", "b"],
        watch_pages={},
        watch_snapshot=key,
        watch_resume=[],
        challenged_snapshot="",
        insight_history=[],
        insight_archive=[],
        save=AsyncMock(),
    )
    links = {
        "first": 0,
        "second": 1,
        "title": "Shared interval",
        "reason": "Compare the timing before intervening.",
        "quote_first": a,
        "quote_second": b,
        "uncertainty": "Clock agreement is unknown.",
        "next_decision": "Compare the clocks?",
    }
    output = Output(links=[links])
    monkeypatch.setattr(o, "active", AsyncMock(return_value=g.epoch))
    monkeypatch.setattr(d, "recheck", AsyncMock(side_effect=lambda g, rows: rows))
    model = AsyncMock(side_effect=[output, audit(), output, audit("contradicted")])
    monkeypatch.setattr(d.provider, "_complete", model)
    state, found, ok, calls, _ = await d.infer(g, pair)
    assert (state, ok, calls) == ("suggested", True, 2)

    def run(k, inputs, state, links):
        return Row(
            workspace="w",
            installation="s",
            actor=g.actor,
            epoch=g.epoch,
            version=d.VERSION,
            model=d.provider.MODEL,
            route=d.provider.ROUTE,
            verified=True,
            state=state,
            inputs=inputs,
            snapshot=k,
            links=links,
        )

    prior = run(key, ["a", "b"], state, found)
    store = {key: prior}
    monkeypatch.setattr(d, "fresh", AsyncMock(side_effect=lambda cls, k: store.get(k)))
    observed = Row(revision="1", save=AsyncMock())
    monkeypatch.setattr(
        s,
        "fresh",
        AsyncMock(
            side_effect=lambda cls, k: (
                store.get(k) if cls is d.DiscoveryRun else observed
            )
        ),
    )
    monkeypatch.setattr(
        s.Observed, "create_if_absent", AsyncMock(return_value=(observed, False))
    )
    seen = []

    async def page(gr, viewer, tid, kind, **kw):
        assert viewer == g.actor and (tid, kind) == ("events", "event")
        if "term" not in kw:
            return [], {}
        seen.append(kw["term"])
        return ([Row(id=extra.id)] if kw["term"] == "telemetry" else []), {}

    monkeypatch.setattr(s, "page", page)
    monkeypatch.setattr(s, "eligible", lambda *args: True)
    blocked = set()

    async def read(gr, keys):
        return tuple(r for r in (*pair, extra) if r.id in keys and r.id not in blocked)

    monkeypatch.setattr(s, "read", read)
    assert not (
        await s.plan(
            replace(g, policy=g.policy.model_copy(update={"revisit": False})), pos
        )
    )[2]
    assert not seen
    blocked.add(extra.id)
    assert not (await s.plan(g, pos))[2]
    assert 1 <= len(seen) <= 2 and "telemetry" in seen
    # A fresh review can now see the separate historical source.
    blocked.clear()
    pos.challenged_snapshot = ""
    seen.clear()
    records, pages, changed = await s.plan(g, pos)
    assert changed and records == (*pair, extra) and len(seen) <= 2
    state, found, ok, calls, _ = await d.infer(g, records)
    assert (state, found, ok, calls) == ("no_match", [], True, 2)
    packet = model.await_args_list[-1].args[1]
    assert packet["observations"][-1]["body"] == c and "older" not in str(
        packet["observations"][-1]["id"]
    )
    newkey = d.run_id(g, records)
    store[newkey] = run(newkey, ["a", "b", "older"], state, found)
    await s.settle(g, pos, records, pages, newkey)
    assert not pos.insight_history and not pos.insight_archive
    assert pos.challenged_snapshot == newkey
    # Replaying the saved cursor cannot start another autonomous follow-up.
    assert not (await s.plan(g, pos))[2] and model.await_count == 4
    assert not (
        await s.open_question(
            g, Row(watch_ids=["a", "b"], watch_snapshot=key), {"a": pair[0]}
        )
    )
    # Revision during the second pass cannot release even a previously approved response.
    monkeypatch.setattr(d, "recheck", AsyncMock(side_effect=[pair, pair, ()]))
    monkeypatch.setattr(
        d.provider, "_complete", AsyncMock(side_effect=[output, audit()])
    )
    assert (await d.infer(g, pair))[:3] == ("stale", [], False)


@pytest.mark.asyncio
async def test_replaced_pair_cannot_survive_in_search(monkeypatch):
    """One link survives review, another loses support, a third was out of scope."""
    g = grant("Find the cause of the delay")

    def receipt(key, ids, pairs):
        return Row(
            workspace=g.workspace,
            installation=g.app,
            actor=g.actor,
            epoch=g.epoch,
            snapshot=key,
            version=d.VERSION,
            model=d.provider.MODEL,
            route=d.provider.ROUTE,
            state="suggested",
            verified=True,
            inputs=ids,
            links=[{"first": a, "second": b} for a, b in pairs],
        )

    previous = receipt("previous", ["a", "b", "c", "d"], [(0, 1), (0, 2), (2, 3)])
    current = receipt("current", ["a", "b", "c"], [(2, 0)])
    store = {r.snapshot: r for r in (previous, current)}
    monkeypatch.setattr(d, "fresh", AsyncMock(side_effect=lambda cls, k: store.get(k)))
    pos = Row(watch_snapshot="previous", insight_archive=[], insight_history=[])
    await d.remember(g, pos, [Row(id=k) for k in current.inputs], "current")
    assert (
        pos.insight_archive
        == pos.insight_history
        == [{"snapshot": "previous", "indices": [2]}]
    )


def test_native_composer_survives_an_extra_read_only_source():
    """The second read grant is never a Synergy write grant."""
    sources = (
        Row(app="ours", track="native", type_id="observation"),
        Row(app="other", track="log", type_id="post"),
    )
    g = Row(app="ours", inputs=sources, policy=Row(needs=True, offers=True))
    assert d._evidence_composer(g) == "native"
    g.policy.needs = False
    assert d._evidence_composer(g) is None
    g.policy.needs = True
    g.policy.offers = False
    assert d._evidence_composer(g) == "native"


def test_signed_extension_keeps_daily_budget_but_never_reuses_grant(monkeypatch):
    from tests.test_synergy_four_tracks import BASE, plan

    digest = "a" * 64
    scope = plan(
        workspace_purpose=True,
        objective=BASE["app"],
        objective_revision=BASE["artifact"],
        chat_thread="",
        chat_title="",
        budget_parent=digest,
    )
    g = Row(notice=d.FieldAuthority(None, (scope, None, None), "b" * 64))
    monkeypatch.setattr(s, "day", lambda: 311)
    assert d._daily_budget(g) == [digest, 311]
    assert g.notice.digest == "b" * 64
    monkeypatch.setenv(d.SOURCE_ENV, '["' + digest + '"]')
    assert not d.permitted(scope.discovery, g.notice.digest)
    monkeypatch.setattr(s, "day", lambda: 312)
    assert d._daily_budget(g) == [digest, 312]
    with pytest.raises(ValueError):
        plan(budget_parent=digest)
    with pytest.raises(ValueError):
        plan(
            workspace_purpose=True,
            objective=BASE["app"],
            objective_revision=BASE["artifact"],
            chat_thread="",
            chat_title="",
            budget_parent="invalid",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "challenged, proposed, kept",
    [(False, 1, True), (True, 1, False), (False, 2, False)],
)
async def test_disjoint_history_does_not_override_explicit_challenge(
    monkeypatch, challenged, proposed, kept
):
    g = grant("Compare delivery lead times")

    def receipt(key, inputs, i, count):
        return Row(
            workspace=g.workspace,
            installation=g.app,
            actor=g.actor,
            epoch=g.epoch,
            snapshot=key,
            version=d.VERSION,
            model=d.provider.MODEL,
            route=d.provider.ROUTE,
            state="suggested",
            verified=True,
            inputs=inputs,
            candidates=count,
            links=[dict(first=i, second=i + 1)],
        )

    past = receipt("old", ["x", "y"], 0, 1)
    recent = receipt("new", ["x", "y", "w", "z"], 2, proposed)
    monkeypatch.setattr(
        d,
        "fresh",
        AsyncMock(side_effect=lambda cls, key: {"old": past, "new": recent}[key]),
    )
    pos = Row(
        watch_snapshot="old",
        insight_history=[],
        insight_archive=[],
        challenged_snapshot="new" if challenged else "",
    )
    await d.remember(g, pos, [Row(id=i) for i in recent.inputs], "new")
    expected = [dict(snapshot="old", indices=[0])] if kept else []
    assert pos.insight_history == pos.insight_archive == expected
