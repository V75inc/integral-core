"""Signed historical discovery. Substitute inference only, never permissions or workers."""

from app.agentive.tooling.dispatch import dispatch_tool
from app.models.edges import EXCLUDED_FROM
from app.models.nodes import Entry
from app.modules.synergy_discovery import CheckedAudit, Output
from app.services import chat_threads
from app.services import synergy_stream as stream
from app.services import synergy_vocabulary as provider
from app.services.authorization_scope import authorization_scope
from app.services.hooks.install_hook import rehydrate_all_installed_bundles
from app.services.permissions import get_user_node
from tests import test_workspace_observer as f
from tests.fixtures.synergy_discovery import STORIES
from tests.fixtures.synergy_lifecycle import restore
from tests.test_native_notice import enable


async def verify(c, other, g, thread, url, publish, monkeypatch, anchor, story):
    """An old source, twelve intervening updates, a false lead and a new contributing fact."""
    _, mission, rows = STORIES[story]
    coast = story == "archive"
    title = "Shoreline baseline" if coast else "Linden workshop"
    uncertainty = (
        "Are both heights comparable?" if coast else "The arrival time is unconfirmed."
    )
    decision = (
        "Can the datum be checked?" if coast else "Does the visit overlap the workshop?"
    )
    explanation = (
        "The plan could establish a baseline for assessing the diary."
        if coast
        else "Visiting developers could help students practise building a website."
    )
    calls = []
    clock = [stream.day()]
    monkeypatch.setattr(stream, "day", lambda: clock[0])
    lead = [rows[0], rows[1]]
    names = [title]
    near = 4 if coast else 5
    rejected = []
    candidates = [(title, lead.copy())]

    async def complete(prompt, data, schema, limit):
        assert data["purpose"] == mission
        if schema is CheckedAudit:
            (pair,) = data["candidates"]
            if pair["counterpart"]["title"] == rows[near][0]:
                rejected.append(pair["counterpart"]["title"])
                return CheckedAudit(
                    decisions=[
                        {
                            "index": 0,
                            "assessment": (
                                "Wrong coastline" if coast else "Withdrawn equipment"
                            ),
                            "purpose_fit": "tangential",
                            "support": "contradicted" if coast else "withdrawn",
                            "grounded": False,
                            "countercheck": "If either date changes, check that the two records still overlap.",
                        }
                    ]
                )
            assert (
                pair["next_decision"] == decision and pair["uncertainty"] == uncertainty
            )
            return CheckedAudit(
                decisions=[
                    {
                        "index": 0,
                        "assessment": "Check both original entries",
                        "purpose_fit": "direct",
                        "support": "usable",
                        "grounded": True,
                        "countercheck": "If either date changes, check that the two records still overlap.",
                    }
                ]
            )
        assert schema is Output
        packet = {row["title"]: row["id"] for row in data["entries"]}
        assert len(packet) <= stream.WINDOW
        calls.append(set(packet))
        eligible = [
            (name, pair)
            for name, pair in candidates
            if all(row[0] in packet for row in pair)
        ]
        if not eligible and {rows[0][0], rows[near][0]} <= set(packet):
            eligible.append(("Near miss", [rows[0], rows[near]]))
        if not eligible:
            return Output(links=[])
        name, pair = eligible[-1]
        return Output(
            links=[
                {
                    "first": packet[pair[0][0]],
                    "second": packet[pair[1][0]],
                    "title": name,
                    "reason": explanation,
                    "uncertainty": uncertainty,
                    "next_decision": decision,
                    "quote_first": " ".join(pair[0][1].split()[:5]),
                    "quote_second": " ".join(pair[1][1].split()[:5]),
                }
            ]
        )

    monkeypatch.setattr(provider, "_complete", complete)

    async def ask(payload, user=None):
        return await dispatch_tool(
            "integral_call_workspace_tool",
            {"tool_key": "synergy_insights", "input": payload},
            principal_id=user or g.principal,
            scope=g.workspace,
            skill_tools_required=[
                "integral_list_workspace_tools",
                "integral_call_workspace_tool",
            ],
        )

    async def search(term):
        result = await ask({"query": term})
        assert not result.is_error, result.error_code
        return result.data["output"]["suggestions"]

    async def entry(title, body, first=False):
        return await f.request(
            c,
            "POST",
            "entries",
            track_id=g.needs if first else g.offers,
            type_id=g.need_type if first else g.offer_type,
            title=title,
            body=body,
            custom_fields={},
        )

    async def cycle(n):
        clock[0] += 1
        await f._run(g, n)

    if coast:
        # Keep the journal out of the oldest six slots of its Track too.
        # The arriving survey must recover it through actual authorized text search.
        for n in range(6):
            await entry(f"Storage {n}", f"Envelope {n} holds old receipts.", first=True)
        await f.request(
            c,
            "PUT",
            "entries/" + anchor,
            body=rows[0][1] + " Read this as an account, not a measurement.",
        )
        await f.request(c, "PUT", "entries/" + anchor, body=rows[0][1])
    await enable(c, g, intent=mission, watch_sources=True, cloud_review=True)
    await cycle(1)
    await publish(near)
    if coast:
        await cycle(2)
    for n in range(12 if coast else 11):
        await entry(
            f"Inventory note {n}", f"Archive carton {n} contains unused labels."
        )
    await cycle(3 if coast else 2)
    assert rejected
    await cycle(4 if coast else 3)
    assert rows[0][0] not in calls[-1]
    assert not (await c.get(url)).json()["proposal"]
    assert not await chat_threads.list_messages(thread)
    await rehydrate_all_installed_bundles()
    if coast:
        lead[1] = (
            rows[1][0],
            "The 1890 plan shows the North beach footpath and high tide line.",
        )
        candidates[0] = (title, lead.copy())
        late = (await entry(*lead[1]))["entry"]["id"]
    else:
        late = await publish()
    for n in range(5 if coast else 4, 9):
        await cycle(n)
        if rows[1][0] in calls[-1]:
            break
    assert {rows[0][0], rows[1][0]} <= calls[-1]
    field = (await c.get(url)).json()
    from app.services.synergy_discovery import DiscoveryRun

    assert field["proposal"], (
        field.get("discovery"),
        [
            (r.state, r.candidates, r.checks, r.completions)
            for r in await DiscoveryRun.find({"context.workspace": g.workspace})
        ],
    )
    assert field["proposal"]["nextDecision"] == decision
    assert field["proposal"]["uncertainty"] == uncertainty
    assert field["goal"]["intent"] == mission and field["goal"]["scope"] == {
        "tracks": 2
    }
    assert (await other.get(url)).status_code in (403, 404)
    assert (await ask({"query": title}, g.actor)).is_error
    assert (await ask({"query": " "})).is_error and (
        await ask({"query": "x" * 181})
    ).is_error
    (msg,) = await chat_threads.list_messages(thread)
    assert msg.role == "app" and not await f._inbox(c)
    path = f"/api/chat/threads/{thread.id}/app-notices/{msg.id}"
    headers = {"X-Integral-Scope": "ws:" + g.workspace}

    async def notice():
        return (await c.get(path, headers=headers)).json()["notice"]

    initial_notice = await notice()
    assert (
        initial_notice["nextDecision"] == decision
        and initial_notice["uncertainty"] == uncertainty
    )
    assert anchor in initial_notice["sourceLink"] and late in initial_notice["link"]
    assert not await search("irrelevant")
    (item,) = await search(title.upper())
    assert (
        item["next_decision"] == decision and late in str(item) and anchor in str(item)
    )
    if coast:
        # Distinct historical reviews rotate the first pair out of the recent Field.
        for i, place in enumerate(("Bay", "Promontory", "Inlet", "Cove")):
            names.append(place + " comparison")
            lead[:] = [
                (
                    place + " diary",
                    f"At {place} the shoreline reached the path in 1940.",
                ),
                (
                    place + " survey",
                    f"The 1900 plan locates the high water line at {place}.",
                ),
            ]
            candidates.append((names[-1], lead.copy()))
            await entry(*lead[0], first=True)
            await entry(*lead[1])
            for offset in range(4):
                await cycle(9 + i * 4 + offset)
                if await search(names[-1]):
                    break
            assert await search(names[-1])
        assert title not in str((await c.get(url)).json())
        assert len(await chat_threads.list_messages(thread)) == 5
    await rehydrate_all_installed_bundles()
    if coast:
        item = dict(item, historical=True)
    retrieved = await search(title)
    assert retrieved == [item], [e["title"] for e in retrieved]
    assert await notice()
    assert not await f._inbox(c)
    actor = await get_user_node(g.actor)
    async with authorization_scope(g.workspace, authority_mutation=True):
        await actor.connect(await Entry.get(anchor), edge=EXCLUDED_FROM)
    assert not await search(title) and not await notice()
    assert title not in str((await c.get(url)).json())
    await restore(actor, g, anchor)
    assert await search(title) == [item]
    await f.request(
        c, "PUT", "entries/" + late, body="Correction. This record has been withdrawn."
    )
    assert not await search(title) and not await notice()
    assert title not in str((await c.get(url)).json())
    assert len(await chat_threads.list_messages(thread)) == len(names)
    assert not await f._inbox(c)
