"""Cleared fictional prose and offline expectations. No expected links enter a scope or prompt."""

import json
from dataclasses import replace

from app.models.nodes import Entry
from app.modules.synergy_discovery import CheckedAudit, Discovery, Excerpt, Output
from app.services import chat_threads
from app.services import synergy_discovery as d
from app.services import synergy_vocabulary as v

STORIES = {
    "guyana": (
        "Grow Guyana’s tech ecosystem",
        "Help young people and early-stage technology companies in Guyana acquire practical experience.",
        [
            (
                "Saturday in Linden",
                "Sixteen students want to build their first website at the community lab this Saturday. The room is booked but we still need two people to teach the session.",
            ),
            (
                "A weekend back home",
                "Three frontend developers visiting Linden are free this Saturday. We would love to guide beginners through making a page in HTML and CSS.",
            ),
            (
                "Testing an idea in Berbice",
                "Our startup needs two retailers in New Amsterdam to try our inventory app for a week and tell us where stock counts go wrong.",
            ),
            (
                "Market association",
                "Three New Amsterdam shopkeepers want to pilot a digital shelf-counting tool for a week and report problems to its creators.",
            ),
            (
                "Somewhere to practise",
                "Six portable computers are still needed in Linden for learners to work in pairs this Saturday.",
            ),
            (
                "Equipment update",
                "Our Saturday offer to lend six laptops to the Linden lab has been withdrawn. All devices are away for repair.",
            ),
            (
                "Founders in Georgetown",
                "A team wants an investor to critique its first pitch next month.",
            ),
            ("Market report", "Berbice rice prices were unchanged this week."),
        ],
    ),
    "archive": (
        "Coastal archive",
        "Help document historical changes to the northern shoreline by connecting observations to independent historical sources.",
        [
            (
                "North beach journal",
                "A 1925 diary describes waves reaching the footpath at North beach. We need an earlier local baseline to examine whether land was lost.",
            ),
            (
                "Survey sheet 14",
                "A newly indexed 1890 plan of North beach records the high-water mark relative to the same footpath. Its scale and surveying datum still need checking.",
            ),
            (
                "First bird walk",
                "A volunteer saw unfamiliar wading birds in the northern marsh in April. She is looking for earlier species lists to compare seasonal visitors.",
            ),
            (
                "Field binders",
                "Our northern wetland census lists herons and other waterbirds observed each April between 1970 and 1985.",
            ),
            (
                "Another survey",
                "An 1880 map shows beach erosion and the old trail at South beach, on a different coast. It has no coverage of North beach.",
            ),
            (
                "Correction",
                "The claimed 1870 North beach shoreline map was withdrawn as a forgery. It must not be used as evidence.",
            ),
        ],
    ),
}
BIRDS = "Identify past seasonal bird observations that help interpret the northern marsh volunteer's sighting."
NONE = "Find practical help with repairing school buses."


def clearance(rows):
    """Approve the public text independently of which combinations might matter."""
    return Discovery(
        model=v.MODEL,
        calls=8,
        excerpts=tuple(
            Excerpt("", "", "", title, body).digest() for title, body in rows
        ),
    )


async def prepare(c, m, goal, name, monkeypatch):
    """Only plain title/body and collection membership. No subject, quantity or candidate pairs."""
    from tests import test_workspace_observer as f
    from tests.test_synergy_insights import attach

    title, intent, rows = STORIES[name]
    scope = clearance(rows)
    monkeypatch.setenv(d.ENV, json.dumps(scope.excerpts))
    g = m.template
    root = await Entry.get(goal)
    root.title = title
    root.custom_fields = {}
    await root.save()
    g = replace(
        g,
        discovery=scope,
        objective_revision=f"{root.record_revision}@{root.updated_at}",
    )
    m.template = g
    anchor = await Entry.get(m.anchor)
    anchor.title, anchor.body = rows[0]
    anchor.custom_fields = {}
    await anchor.save()

    async def post(row, first=False, link=True):
        t, b = row
        result = await f.request(
            c,
            "POST",
            "entries",
            title=t,
            body=b,
            track_id=g.needs if first else g.offers,
            type_id=g.need_type if first else g.offer_type,
            custom_fields={},
        )
        key = result["entry"]["id"]
        if link:
            await attach(key, goal)
        return key

    for i, row in enumerate(rows[2:], start=2):
        await post(row, first=i % 3 == 1)
    await post(("Staff only", "The internal rota is still being edited."))

    # Same-Track discovery in Guyana, cross-Track discovery in the archive.
    async def publish():
        return await post(rows[1], first=name == "guyana")

    return g, publish


async def check(c, other, g, thread, url, publish, story, monkeypatch, live):
    """Only inference may be substituted. Real auth, graph, scheduler, Field and Chat."""
    from tests import test_workspace_observer as f
    from tests.test_native_notice import enable

    _, intent, rows = STORIES[story]
    original = v._complete
    sent = []
    reviewed = []

    async def run(prompt, packet, schema, budget):
        if schema is CheckedAudit:
            assert set(packet) == {"purpose", "candidates", "observations"}
            assert {(x["title"], x["body"]) for x in packet["observations"]} == set(
                rows
            )
            assert all(
                set(x) == {"id", "title", "body"} for x in packet["observations"]
            )
            assert all(
                (x[k]["title"], x[k]["body"]) in rows
                for x in packet["candidates"]
                for k in ("entry", "counterpart")
            )
            reviewed.append(packet["purpose"])
            if live:
                return await original(prompt, packet, schema, budget)
            return CheckedAudit(
                decisions=[
                    {
                        "index": 0,
                        "assessment": "Direct support",
                        "purpose_fit": "direct",
                        "support": "usable",
                        "grounded": True,
                        "countercheck": "If either date changes, check that the two records still overlap.",
                    }
                ]
            )
        assert set(packet) == {"purpose", "entries"}
        assert {(r["title"], r["body"]) for r in packet["entries"]} == set(rows)
        assert all(set(r) == {"id", "title", "body"} for r in packet["entries"])
        sent.append(packet["purpose"])
        if live:
            return await original(prompt, packet, schema, budget)
        lookup = {r["title"]: r["id"] for r in packet["entries"]}
        pair = []
        if packet["purpose"] != NONE:
            a, b = (2, 3) if packet["purpose"] == BIRDS else (0, 1)
            pair = [
                {
                    "first": lookup[rows[a][0]],
                    "second": lookup[rows[b][0]],
                    "title": "Related sources",
                    "reason": "Compare the sources before acting.",
                    "uncertainty": "The two accounts may use different time frames.",
                    "next_decision": "Which dates should be checked first?",
                    "quote_first": rows[a][1][:22].strip(),
                    "quote_second": rows[b][1][:22].strip(),
                }
            ]
        return Output(links=pair)

    monkeypatch.setattr(v, "_complete", run)
    before = (await c.get(url + "?edit=true")).json()
    assert not before["running"] and before["discovery"]["model"] == v.MODEL
    policy = {
        **before["policy"],
        "enabled": True,
        "needs": True,
        "offers": True,
        "suggest": True,
        "intent": intent,
    }
    assert (
        await c.put(url, json={"policy": policy, "version": before["version"]})
    ).status_code == 400
    await enable(c, g, intent=intent, cloud_review=True)
    await publish()
    await f._run(g, 1)
    await f._run(g, 2)
    assert sent == reviewed == [intent]
    field = (await c.get(url)).json()
    attempts = await d.DiscoveryRun.find({"context.workspace": g.workspace})
    assert len(attempts) == 1
    item = attempts[0]
    print(
        "DISCOVERY",
        story,
        "live" if live else "offline",
        item.model,
        item.route,
        item.state,
        item.records,
        item.checks,
        item.candidates,
        item.completions,
        flush=True,
    )
    assert (
        item.completions == 2 and item.verified and item.checks == len(item.links) > 0
    )
    pairs = [
        (x["requestTitle"], x["offerTitle"])
        for x in [field["proposal"], *field["others"]]
    ]
    print("PAIRS", pairs, flush=True)
    assert set(pairs) == {(rows[0][0], rows[1][0])} | (
        {(rows[2][0], rows[3][0])} if live and story == "guyana" else set()
    )
    assert "internal rota" not in str(field)
    assert (await other.get(url)).status_code in (403, 404)
    messages = await chat_threads.list_messages(thread)
    assert len(messages) == len(pairs) and all(
        not x.parts and x.role == "app" for x in messages
    )
    assert not await f._inbox(c)
    path = f"/api/chat/threads/{thread.id}/app-notices/{messages[0].id}"
    headers = {"X-Integral-Scope": "ws:" + g.workspace}
    assert (await c.get(path, headers=headers)).json()["notice"]
    assert (await other.get(path, headers=headers)).status_code in (403, 404)
    if story == "archive":
        await enable(c, g, intent=BIRDS, cloud_review=True)
        assert not (await c.get(url)).json().get("proposal")
        await f._run(g, 3)
        new = (await c.get(url)).json()
        assert (new["proposal"]["requestTitle"], new["proposal"]["offerTitle"]) == (
            rows[2][0],
            rows[3][0],
        )
        assert not new["others"]
        assert (await c.get(path, headers=headers)).json() == {"notice": None}
        await enable(c, g, intent=NONE, cloud_review=True)
        await f._run(g, 4)
        no = (await c.get(url)).json()
        assert no["discovery"] == "no_match" and not no["proposal"]
        assert len(await chat_threads.list_messages(thread)) == 2
        assert sent == [intent, BIRDS, NONE] and reviewed[:2] == [intent, BIRDS]
        print("CHANGE PURPOSE waterbirds then no match, same sources", flush=True)
        if not live:
            # A failed completion is not a "no match" and cannot be replayed on every tick.
            async def unavailable(*args: object):
                raise TimeoutError

            monkeypatch.setattr(v, "_complete", unavailable)
            await enable(c, g, intent=intent, cloud_review=True)
            await f._run(g, 5)
            assert (await c.get(url)).json()["discovery"] == "unavailable"
            await enable(c, g, intent=BIRDS, cloud_review=True)
            await f._run(g, 6)
            assert (await c.get(url)).json()["discovery"] == "budget"
            assert len(await chat_threads.list_messages(thread)) == 2
            assert (
                len(await d.DiscoveryRun.find({"context.workspace": g.workspace})) == 4
            )
    else:
        row = field["proposal"]["offer"]
        from urllib.parse import parse_qs, urlparse

        ident = parse_qs(urlparse(row).query)["entry"][0]
        assert (await c.delete("/api/entries/" + ident)).is_success
        assert not (await c.get(url)).json().get("proposal")
        assert (await c.get(path, headers=headers)).json() == {"notice": None}
