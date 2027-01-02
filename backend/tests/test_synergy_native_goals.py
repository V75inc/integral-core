"""The Goals track is the workspace purpose. It never grants additional authority."""

from dataclasses import replace
from types import SimpleNamespace as Row
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.modules.synergy import Policy
from app.modules.synergy_discovery import purposes
from app.modules.synergy_records import native_goal_schema
from app.services import synergy_discovery as discovery
from app.services import synergy_goals as goals
from app.services import synergy_observer as observer
from tests.test_synergy_four_tracks import goal, grant


def native():
    base = grant("Previous outcome")
    policy = Policy.model_validate(
        {**base.policy.model_dump(), "intent": "", "goal_track": "n.Track.goals"}
    )
    return replace(
        base,
        policy=policy,
        workspace_purpose=True,
        objective="",
        objective_revision="",
        focus_goal=None,
    )


def entry(title="Reduce dispatch delays", key="one"):
    e = goal(title)
    e.id = "n.Entry." + key
    e.track_id = "n.Track.goals"
    e.created_at = "today"
    e.author_id = "owner"
    e.provenance = Row(source="human")
    e.custom_fields["stage"] = "Active"
    return e


def test_no_second_settings_list_or_grants():
    g = native()
    stage = next(x for x in native_goal_schema()["fields"] if x["key"] == "stage")
    assert stage["required"] and stage["enum"] == [
        "Draft",
        "Active",
        "Paused",
        "Retired",
    ]
    for change in [
        {"intent": "Another goal"},
        {"parallel_goals": ["More"]},
        {"inbox": True},
        {"chat": True},
        {"execute": True},
        {"goal_track": "n.Entry.id"},
    ]:
        with pytest.raises(ValidationError):
            Policy.model_validate({**g.policy.model_dump(), **change})
    assert goals.describe(goal("Saved note"), native=True) is None
    assert goals.describe(entry()) is None


@pytest.mark.parametrize(
    "change",
    [
        dict(stage="Paused"),
        dict(stage="Retired"),
        dict(stage="Draft"),
        dict(review="2021-01-01"),
        dict(review="bad-date"),
        dict(focus="long" * 100),
    ],
)
def test_excluded_from_automatic_review(change):
    e = entry()
    e.custom_fields.update(change)
    assert goals.describe(e, native=True) is None


def test_revision_bound_prompt_and_cache():
    g = native()
    e = entry()
    first = goals.describe(e, native=True)
    e2 = entry("Control inventory loss", "two")
    e2.custom_fields["target"] = "Lower spoilage"
    second = goals.describe(e2, native=True)
    active = replace(g, goal_snapshot=(first, second))
    packet = purposes(goals.discovery_policy(active))
    assert [row["outcome"] for row in packet] == [e.title, e2.title]
    assert packet[1]["measure"] == "Lower spoilage"
    assert e.body not in str(packet) and not active.policy.intent
    assert "Reduce dispatch delays" in goals.instruction(
        replace(g, goal_snapshot=(first,))
    )
    with pytest.raises(ValueError):
        goals.discovery_policy(replace(g, goal_snapshot=()))
    with pytest.raises(PermissionError):
        discovery.run_id(g, ())
    key = discovery.run_id(active, ())
    assert discovery.run_id(replace(g, goal_snapshot=(first, second)), ()) == key
    for subset in [(first,), (), (first, dict(second, version="2@later"))]:
        assert discovery.run_id(replace(g, goal_snapshot=subset), ()) != key


@pytest.mark.asyncio
async def test_only_current_owner_goals_across_pages(monkeypatch):
    g = native()
    first, second, staff, bot, revoked, hidden = [
        entry("Test goal " + x, x) for x in "abcdef"
    ]
    staff.author_id = "staff"
    bot.provenance.source = "assistant"
    hidden.visibility = "private"
    values = {e.id: e for e in (first, second, staff, bot, revoked, hidden)}
    for key, mock in {
        "native_binding": AsyncMock(return_value=Row(types={"goal": "goal"})),
        "get_user_node": AsyncMock(return_value=Row(id="owner")),
        "can_access_workspace": AsyncMock(return_value="owner"),
        "fresh": AsyncMock(side_effect=lambda _, k: values[k]),
        "can_view_entry": AsyncMock(side_effect=lambda _, k: k != revoked.id),
        "owner_revision": AsyncMock(return_value=True),
        "fetch_accessible_entries_page": AsyncMock(
            side_effect=[
                (
                    [second, staff, bot, hidden],
                    {"has_more": True, "next_cursor": "page2"},
                ),
                ([revoked, first], {"has_more": False}),
            ]
        ),
    }.items():
        monkeypatch.setattr(goals, key, mock)
    selected = await goals.active_outcomes(g)
    assert [x["title"] for x in selected] == [first.title, second.title]
    assert goals.fetch_accessible_entries_page.call_args.kwargs["cursor"] == "page2"
    goals.fetch_accessible_entries_page.side_effect = [([first], {"has_more": False})]
    goals.owner_revision.return_value = False
    assert await goals.active_outcomes(g) == ()
    goals.can_access_workspace.return_value = "member"
    assert await goals.active_outcomes(g) is None


@pytest.mark.asyncio
async def test_no_active_goal_stops_before_scanning_or_inference(monkeypatch):
    g = replace(native(), goal_snapshot=())
    pos = Row()
    monkeypatch.setattr(discovery, "fresh", AsyncMock(return_value=None))
    monkeypatch.setattr(
        observer.ObserverPosition,
        "create_if_absent",
        AsyncMock(return_value=(pos, True)),
    )
    monkeypatch.setattr(observer, "_publish", AsyncMock())
    scan = AsyncMock()
    monkeypatch.setattr(discovery.stream, "plan", scan)
    await discovery.advance(g, None, Row(work_item_id="test"), None, None)
    assert pos.discovery_status == "no_active_goals"
    scan.assert_not_awaited()
    assert observer._publish.call_args.args[4] == []
