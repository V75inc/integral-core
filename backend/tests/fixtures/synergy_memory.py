"""Two reviews with different leads, through Core's signed installation and worker."""

from app.agentive.tooling.dispatch import dispatch_tool
from app.models.edges import EXCLUDED_FROM
from app.models.nodes import Entry
from app.modules.synergy_discovery import BROAD_PURPOSE, CheckedAudit, Output
from app.services import chat_threads
from app.services import synergy_vocabulary as model
from app.services.authorization_scope import authorization_scope
from app.services.hooks.install_hook import rehydrate_all_installed_bundles
from app.services.permissions import get_user_node
from tests import test_workspace_observer as f
from tests.fixtures.synergy_discovery import STORIES
from tests.fixtures.synergy_lifecycle import restore
from tests.test_native_notice import enable


async def verify(c, g, thread, url, publish, monkeypatch):
    """Only inference is substituted. No test sends a workspace excerpt off host."""
    _, mission, rows = STORIES["guyana"]
    calls = []

    async def respond(prompt, data, schema, limit):
        calls.append(schema)
        if schema is CheckedAudit:
            return CheckedAudit(
                decisions=[
                    {
                        "index": 0,
                        "assessment": "Useful connection",
                        "purpose_fit": "direct",
                        "support": "usable",
                        "grounded": True,
                        "countercheck": "If either date changes, check that the two records still overlap.",
                    }
                ]
            )
        assert schema is Output
        if data["purpose"] == mission:
            return Output(links=[])
        assert data["purpose"] == BROAD_PURPOSE
        by_title = {e["title"]: e["id"] for e in data["entries"]}
        n = 0 if len(by_title) == 2 else 2
        a, b = rows[n : n + 2]
        return Output(
            links=[
                {
                    "first": by_title[a[0]],
                    "second": by_title[b[0]],
                    "title": "Linden workshop" if not n else "Inventory pilot",
                    "reason": "Check the fit before asking either party.",
                    "uncertainty": "The dates may not align.",
                    "next_decision": "Should we compare their availability?",
                    "quote_first": a[1][:28],
                    "quote_second": b[1][:28],
                }
            ]
        )

    monkeypatch.setattr(model, "_complete", respond)

    async def query(*, uid=g.principal, workspace=g.workspace, payload=None):
        return await dispatch_tool(
            "integral_call_workspace_tool",
            {"tool_key": "synergy_insights", "input": payload or {}},
            principal_id=uid,
            scope=workspace,
            skill_tools_required=[
                "integral_list_workspace_tools",
                "integral_call_workspace_tool",
            ],
        )

    async def read():
        result = await query()
        assert not result.is_error, result.error_code
        return result.data["output"]

    before = (await c.get(url + "?edit=true")).json()
    assert before["discovery"]["defaultIntent"] == BROAD_PURPOSE
    assert (await query()).is_error
    settings = await enable(c, g, intent="", watch_sources=True, cloud_review=True)
    assert settings["policy"]["intent"] == BROAD_PURPOSE
    assert (await read())["suggestions"] == []
    catalogue = await dispatch_tool(
        "integral_list_workspace_tools",
        {"tool_key": "synergy_insights", "read_only": True},
        principal_id=g.principal,
        scope=g.workspace,
    )
    (spec,) = catalogue.data["tools"]
    assert spec["key"] == "synergy_insights" and not spec["write"]
    first = await publish()
    await f._run(g, 1)
    (item,) = (await read())["suggestions"]
    assert item["title"] == "Linden workshop" and first in str(item["sources"])
    assert (await query(uid=g.actor)).is_error
    assert (await query(workspace="n.Workspace.unknown")).is_error
    assert (await query(payload={"workspace": g.workspace})).is_error
    await publish(2, first=True)
    second = await publish(3)
    await f._run(g, 2)
    await rehydrate_all_installed_bundles()
    await f._run(g, 3)
    data = await read()
    assert data["purpose"] == BROAD_PURPOSE
    assert [s["title"] for s in data["suggestions"]] == [
        "Inventory pilot",
        "Linden workshop",
    ]
    field = (await c.get(url)).json()
    assert field["proposal"]["resource"] == "Inventory pilot"
    assert [s["resource"] for s in field["others"]] == ["Linden workshop"]
    assert "conversation" not in str(data) and "evidence" not in str(data)
    assert calls == [Output, CheckedAudit] * 2
    assert len(await chat_threads.list_messages(thread)) == 2
    # Deny an input to the prior suggestion which is also part of the later
    # review. The latter used it as context, even though its endpoints differ.
    actor = await get_user_node(g.actor)
    async with authorization_scope(g.workspace, authority_mutation=True):
        await actor.connect(await Entry.get(first), edge=EXCLUDED_FROM)
    assert (await read())["suggestions"] == []
    restricted = (await c.get(url)).json()
    assert not restricted.get("proposal") and not restricted.get("others")
    await restore(actor, g, first)
    assert (await read()) == data
    assert calls == [Output, CheckedAudit] * 2
    await f.request(c, "PUT", "entries/" + second, body="We have withdrawn our offer.")
    assert (await read())["suggestions"] == [dict(item, historical=True)]
    assert (await c.delete("/api/entries/" + first)).is_success
    assert (await read())["suggestions"] == []
    assert not (await c.get(url)).json()["proposal"]
    assert calls == [Output, CheckedAudit] * 2
    narrow = await enable(c, g, intent=mission, watch_sources=True, cloud_review=True)
    assert narrow["running"] and (await read())["purpose"] == mission
    await f._run(g, 4)
    assert (await read())["suggestions"] == [] and calls == [
        Output,
        CheckedAudit,
    ] * 2 + [Output]
    await enable(
        c, g, enabled=False, chat=False, cloud_review=False, watch_sources=False
    )
    assert (await query()).is_error
    assert len(await chat_threads.list_messages(thread)) == 2
