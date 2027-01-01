"""Four native Tracks, one consented goal and the real discovery worker."""

import os
from datetime import date, timedelta

from app.agentive.tooling.dispatch import dispatch_tool
from app.modules.synergy_discovery import Audit, Output
from app.services import chat_threads, synergy_goals
from app.services import synergy_vocabulary as provider
from app.services.hooks.install_hook import rehydrate_all_installed_bundles
from tests import test_workspace_observer as f
from tests.fixtures.synergy_discovery import STORIES


async def check_goals(c, other, g, thread, url, publish, monkeypatch, browser=None):
    """Test native typed records, goal direction and safe suspension."""

    async def settings():
        return (await c.get(url + "?edit=true")).json()

    async def insights():
        return await dispatch_tool(
            "integral_call_workspace_tool",
            {"tool_key": "synergy_insights", "input": {}},
            principal_id=g.principal,
            scope=g.workspace,
            skill_tools_required=[
                "integral_list_workspace_tools",
                "integral_call_workspace_tool",
            ],
        )

    state = await settings()
    assert state["records"]["tracks"] == {}
    setup = {"version": state["version"], "setup": "goals"}
    assert (await other.put(url, json=setup)).status_code in (403, 404)
    response = await c.put(url, json=setup)
    assert response.is_success, response.text[:400]
    before = response.json()
    assert len(before["records"]["tracks"]) == 4 and not before["running"]
    assert (await c.put(url, json=setup)).json()["records"] == before["records"]
    store = await synergy_goals.records(g)
    menu = (await f.request(c, "GET", f"apps/{g.app}/tracks"))["tracks"]
    assert [item["title"] for item in menu if item["id"] in store.tracks.values()] == [
        "Goals",
        "Strategies",
        "Actions",
        "Evidence",
    ]
    for role, tid in store.tracks.items():
        (view,) = (await f.request(c, "GET", f"tracks/{tid}/views"))["views"]
        assert view["default_entry_type_key"] == role

    async def add(role, title, **fields):
        item = await f.request(
            c,
            "POST",
            "entries",
            track_id=store.tracks[role],
            type_id=store.types[role],
            title=title,
            body="PRIVATE CONTEXT",
            custom_fields=fields,
        )
        return item["entry"]["id"]

    today = date.today().isoformat()
    fields = {
        "beneficiaries": "Local students",
        "steward": "Youth team",
        "baseline": "PRIVATE BASELINE",
        "target": "Ten learners build a page by June",
        "focus": "Find weekend tutors",
        "review": (date.today() + timedelta(days=45)).isoformat(),
        "stage": "Ready",
    }
    await add("goal", "Second option", **{**fields, "stage": "Draft"})
    goal = await add("goal", "Practical web skills", **fields)
    assert (await other.get("/api/entries/" + goal)).status_code in (403, 404)
    strategy = await add(
        "strategy", "Mentored projects", goal=goal, version="1", stage="Proposed"
    )
    action = await add(
        "action",
        "Run a workshop",
        strategy=strategy,
        responsible="Volunteer",
        stage="Proposed",
    )
    await add(
        "evidence",
        "First check",
        goal=goal,
        action=action,
        observed=today,
        source="Sign-in sheet",
        finding="Attendance only",
        strength="Inconclusive",
    )
    state = await settings()
    (choice,) = state["records"]["choices"]
    assert choice["id"] == goal and "PRIVATE" not in str(state)
    ref = {"id": goal, "version": choice["version"]}
    mission = "Grow the local tech ecosystem"
    policy = {
        **state["policy"],
        "intent": mission,
        "enabled": True,
        "suggest": True,
        "needs": True,
        "offers": True,
        "cloud_review": True,
        "watch_sources": True,
        "inbox": True,
        "chat": False,
    }
    update = {"version": state["version"], "policy": policy, "goal": ref}
    for bad in (
        {"id": action, "version": choice["version"]},
        {**ref, "version": "old"},
    ):
        assert (await c.put(url, json={**update, "goal": bad})).status_code == 400
    seen = []

    async def respond(prompt, data, schema, limit):
        seen.append(schema)
        assert mission in data["purpose"] and fields["target"] in data["purpose"]
        assert fields["focus"] in data["purpose"] and "PRIVATE" not in str(data)
        if schema is Audit:
            return Audit(
                decisions=[
                    {
                        "index": 0,
                        "assessment": "Check the date",
                        "purpose_fit": "direct",
                        "support": "usable",
                        "grounded": True,
                    }
                ]
            )
        a, b = STORIES["guyana"][2][:2]
        ids = {e["title"]: e["id"] for e in data["entries"]}
        return Output(
            links=[
                {
                    "first": ids[a[0]],
                    "second": ids[b[0]],
                    "title": "Weekend mentors",
                    "reason": "The visiting developers could help learners build their first pages at Saturday’s workshop.",
                    "uncertainty": "The visitors may arrive too late.",
                    "next_decision": "Can the visitors join the scheduled class?",
                    "quote_first": "build their first website",
                    "quote_second": "guide beginners through making a page",
                }
            ]
        )

    monkeypatch.setattr(provider, "_complete", respond)
    activated = await c.put(url, json=update)
    assert activated.is_success, activated.text[:360]
    assert (
        activated.json()["running"] and activated.json()["records"]["selected"] == goal
    )
    await publish()
    await f._run(g, 1)
    field = (await c.get(url)).json()
    assert field["goal"]["path"] == choice["path"] and field["proposal"]
    assert field["goal"]["title"] == choice["title"]
    assert (
        field["goal"]["target"] == fields["target"]
        and field["goal"]["focus"] == fields["focus"]
    )
    assert "PRIVATE BASELINE" not in str(field) and "PRIVATE CONTEXT" not in str(field)
    result = await insights()
    assert not result.is_error, result.error_code
    data = result.data["output"]
    assert data["purpose"] == mission
    assert data["goal"] == {k: choice[k] for k in ("title", "target", "focus", "path")}
    assert len(data["suggestions"]) == 1 and "PRIVATE" not in str(data)
    assert not await chat_threads.list_messages(thread)
    if os.getenv("OPTIONAL_SYNERGY_CHROMIUM"):
        async with browser(g.workspace, thread.id, monkeypatch, "watch-goals") as child:
            assert await child.wait() == 0
    (notice,) = await f._inbox(c)
    assert not await f._inbox(other)
    assert not notice.get("metadata") and "Weekend mentors" not in str(notice)
    await rehydrate_all_installed_bundles()
    await f._run(g, 2)
    assert seen == [Output, Audit] and (await settings())["running"]
    assert len(await f._inbox(c)) == 1 and not await chat_threads.list_messages(thread)
    await f.request(
        c, "PUT", "entries/" + goal, custom_fields={**fields, "stage": "Paused"}
    )
    after = await settings()
    assert (await insights()).is_error
    assert not after["running"] and after["records"]["stale"]
    assert not (await c.get(url)).json()["enabled"]
    assert (
        await c.put(url, json={**update, "version": after["version"]})
    ).status_code == 400
    assert (
        await c.put(url, json={"version": after["version"], "policy": policy})
    ).status_code == 400
    await rehydrate_all_installed_bundles()
    assert not (await settings())["running"] and seen == [Output, Audit]
