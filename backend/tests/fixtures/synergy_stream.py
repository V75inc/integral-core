"""Post-signature arrivals through the ordinary Entry API. No content manifest or links."""

from dataclasses import replace
from types import SimpleNamespace

from app.models.nodes import Entry, EntryType
from app.modules.synergy_discovery import CheckedAudit, Output, SourceDiscovery
from app.services import chat_threads
from app.services import synergy_discovery as d
from app.services import synergy_vocabulary as v
from app.services.hooks.install_hook import rehydrate_all_installed_bundles
from tests import test_workspace_observer as f
from tests.fixtures.synergy_discovery import STORIES
from tests.test_native_notice import enable


async def prepare(c, m, goal, name, monkeypatch):
    """Install two private typed sources. Do not put any entry data into the signature."""
    title, _, rows = STORIES[name]
    root = await Entry.get(goal)
    root.title = title
    root.custom_fields = {}
    await root.save()

    async def default_type(tid):
        (post,) = await EntryType.find(
            {"context.track_id": tid, "context.name": "Post"}
        )
        return post.id

    g = replace(
        m.template,
        need_type=await default_type(m.template.needs),
        offer_type=await default_type(m.template.offers),
        discovery=SourceDiscovery(mode="sources", model=v.MODEL, calls=8),
        objective_revision=f"{root.record_revision}@{root.updated_at}",
    )
    m.template = g
    await f.request(
        c,
        "PUT",
        "entries/" + m.anchor,
        type_id=g.need_type,
        title=rows[0][0],
        body=rows[0][1],
        custom_fields={},
    )

    async def publish(index=1, *, first=False, kind=None):
        a, b = rows[index]
        result = await f.request(
            c,
            "POST",
            "entries",
            title=a,
            body=b,
            track_id=g.needs if first else g.offers,
            type_id=kind or (g.need_type if first else g.offer_type),
            custom_fields={},
        )
        return result["entry"]["id"]

    return g, publish


async def check(
    c, other, g, thread, url, publish, story, monkeypatch, live, *, exercise=None
):
    """Wait for unmatched evidence, introduce an unknown item and replay across rehydration."""
    _, intent, rows = STORIES[story]
    original = v._complete
    seen = []
    expected = list(rows[:2])
    positive = True
    unavailable = False

    async def review(prompt, data, schema, limit):
        if schema is Output:
            assert {(x["title"], x["body"]) for x in data["entries"]} == set(expected)
            assert all(set(x) == {"body", "title", "id"} for x in data["entries"])
            assert data["purpose"] == intent
        else:
            assert schema is CheckedAudit
            assert {(x["title"], x["body"]) for x in data["observations"]} == set(
                expected
            )
            assert all(
                (pair[k]["title"], pair[k]["body"]) in expected[:2]
                for pair in data["candidates"]
                for k in ("entry", "counterpart")
            )
        seen.append(schema)
        if unavailable:
            raise TimeoutError
        if live:
            assert exercise is None
            return await original(prompt, data, schema, limit)
        if schema is CheckedAudit:
            return CheckedAudit(
                decisions=[
                    {
                        "index": 0,
                        "assessment": "Complementary information",
                        "purpose_fit": "direct",
                        "support": "usable",
                        "grounded": True,
                        "countercheck": "If either date changes, check that the two records still overlap.",
                    }
                ]
            )
        if not positive:
            return Output(links=[])
        lookup = {e["title"]: e["id"] for e in data["entries"]}
        return Output(
            links=[
                {
                    "first": lookup[rows[0][0]],
                    "second": lookup[rows[1][0]],
                    "title": (
                        "Linden workshop" if story == "guyana" else "Shoreline baseline"
                    ),
                    "reason": (
                        "The visiting developers could help the Saturday class build its first website."
                        if story == "guyana"
                        else "The 1890 survey and the diary describe the same footpath, giving the team a possible baseline."
                    ),
                    "uncertainty": (
                        "Arrival times still need checking."
                        if story == "guyana"
                        else "The survey datum is unconfirmed."
                    ),
                    "next_decision": (
                        "Can the visitors join the Saturday session?"
                        if story == "guyana"
                        else "Can these shoreline observations be compared?"
                    ),
                    "quote_first": (
                        "build their first website"
                        if story == "guyana"
                        else "waves reaching the footpath"
                    ),
                    "quote_second": (
                        "guide beginners through making a page"
                        if story == "guyana"
                        else "high-water mark relative to the same footpath"
                    ),
                }
            ]
        )

    monkeypatch.setattr(v, "_complete", review)
    before = (await c.get(url + "?edit=true")).json()
    assert [x["track"] for x in before["discovery"]["sources"]] == ["Journal", "Update"]
    assert [x["type"] for x in before["discovery"]["sources"]] == ["Post", "Post"]
    policy = {
        **before["policy"],
        "enabled": True,
        "needs": True,
        "offers": True,
        "suggest": True,
        "intent": intent,
        "cloud_review": True,
    }
    assert (
        await c.put(url, json={"policy": policy, "version": before["version"]})
    ).status_code == 400
    # Owner choice narrows the approved installation. An ordinary, otherwise
    # qualifying record on the unselected Track must not reach the model.
    narrow = story == "guyana" and not live
    saved = await enable(
        c, g, intent=intent, cloud_review=True, watch_sources=True, offers=not narrow
    )
    if narrow:
        await publish()
    bad = await f.request(
        c,
        "POST",
        "entry-types",
        track_id=g.offers,
        name="Internal notes",
        form_schema={"fields": []},
    )
    await publish(kind=bad["entry_type"]["id"])
    await f._run(g, 1)
    assert not seen and not (await c.get(url)).json().get("proposal")
    await rehydrate_all_installed_bundles()
    item = await publish(first=story == "guyana")
    await f._run(g, 2)
    field = (await c.get(url)).json()
    print(
        "WATCH",
        story,
        "live" if live else "offline",
        field.get("discovery"),
        len(seen),
        flush=True,
    )
    assert seen == [Output, CheckedAudit] and field["proposal"] and not field["others"]
    assert {field["proposal"][k] for k in ("requestTitle", "offerTitle")} == {
        r[0] for r in rows[:2]
    }
    assert item in str(field["proposal"])
    assert (await c.get(url + "?edit=true")).json()["version"] == saved["version"]
    assert (await other.get(url)).status_code in (403, 404)
    await rehydrate_all_installed_bundles()
    if exercise:
        from tests.fixtures.synergy_lifecycle import restart

        await restart(g, 3)
    else:
        await f._run(g, 3)
    assert seen == [Output, CheckedAudit]
    (msg,) = await chat_threads.list_messages(thread)
    assert msg.role == "app" and not msg.parts and not await f._inbox(c)
    headers = {"X-Integral-Scope": "ws:" + g.workspace}
    path = f"/api/chat/threads/{thread.id}/app-notices/{msg.id}"
    assert (await c.get(path, headers=headers)).json()["notice"]
    assert (await other.get(path, headers=headers)).status_code in (403, 404)
    if exercise:
        from tests.fixtures.synergy_lifecycle import verify

        anchor, browser = exercise
        return await verify(
            c,
            g,
            thread,
            url,
            path,
            headers,
            anchor,
            item,
            story,
            expected,
            seen,
            browser,
            monkeypatch,
            publish,
        )
    if not live:
        # One more ordinary arrival must not duplicate a notice for the same pair.
        expected.append(rows[2])
        await publish(2, first=narrow)
        await f._run(g, 4)
        assert seen == [Output, CheckedAudit] * 2
        assert len(await chat_threads.list_messages(thread)) == 1
        assert (await c.get(path, headers=headers)).json()["notice"]
        assert (await c.get(url)).json()["proposal"].get("conversation") == thread.id
        expected[1] = (rows[1][0], "Withdrawn. No longer available.")
        positive = False
        await f.request(c, "PUT", "entries/" + item, body=expected[1][1])
        assert not (await c.get(url)).json().get("proposal")
        assert (await c.get(path, headers=headers)).json() == {"notice": None}
        await f._run(g, 5)
        assert (await c.get(url)).json()["discovery"] == "no_match"
        assert seen == [Output, CheckedAudit] * 2 + [Output]
        expected.pop(1)
    assert (await c.delete("/api/entries/" + item)).is_success
    assert not (await c.get(url)).json().get("proposal")
    assert (await c.get(path, headers=headers)).json() == {"notice": None}
    await f._run(g, 6)
    assert len(await chat_threads.list_messages(thread)) == 1
    if live:
        assert seen == [Output, CheckedAudit]
    else:
        assert seen == [Output, CheckedAudit] * 2 + [Output] * 2
        await publish(3, first=narrow)
        expected.append(rows[3])
        await f._run(g, 7)
        assert (await c.get(url + "?edit=true")).json()["status"][
            "discovery"
        ] == "daily_limit"
        assert (await c.get(url)).json()["discovery"] == "daily_limit"
        assert len(seen) == 6
        today = d.stream.day()
        monkeypatch.setattr(d.stream, "day", lambda: today + 1)
        await f._run(g, 8)
        assert len(seen) == 7 and (await c.get(url)).json()["discovery"] == "no_match"
        assert (await c.get(url + "?edit=true")).json()["version"] == saved["version"]
        if narrow:
            # Simulate a definite outage, early wake, one retry and another
            # unchanged sweep. Move only the retry clock, never authority time.
            await publish(first=True)
            expected.append(rows[1])
            unavailable = True
            stamp = d.time.time()
            monkeypatch.setattr(d, "time", SimpleNamespace(time=lambda: stamp))
            await f._run(g, 9)
            assert len(seen) == 8
            assert (await c.get(url + "?edit=true")).json()["status"][
                "discovery"
            ] == "unavailable"
            assert (await c.get(url)).json()["discovery"] == "unavailable"
            unavailable = False
            stamp += 119
            await f._run(g, 10)
            assert len(seen) == 8
            stamp += 2
            await f._run(g, 11)
            await f._run(g, 12)
            assert len(seen) == 9
            print("WATCH single source, timed recovery and replay OK", flush=True)
        else:
            # A page of excluded, oversized entries cannot block a later
            # authorized arrival. Resume the cursor after rehydration.
            for i in range(6):
                await f.request(
                    c,
                    "POST",
                    "entries",
                    title=f"Long journal {i}",
                    body="x" * 641,
                    track_id=g.needs,
                    type_id=g.need_type,
                    custom_fields={},
                )
            await publish(first=True)
            expected.append(rows[1])
            await f._run(g, 9)
            assert len(seen) == 7
            await rehydrate_all_installed_bundles()
            await f._run(g, 10)
            assert len(seen) == 8
            print("WATCH authorized arrival beyond excluded page OK", flush=True)
        assert (await c.get(url)).json()["discovery"] == "no_match"
        assert len(await chat_threads.list_messages(thread)) == 1
        monkeypatch.delenv(d.SOURCE_ENV)
        assert not (await c.get(url)).json().get("proposal")
        print(
            "WATCH recheck, edited evidence, daily limit, automatic resume and grant withdrawal",
            flush=True,
        )
    print(
        "WATCH",
        story,
        "unlinked arrival, same approval, replay, one notice, withdrawal OK",
        flush=True,
    )
