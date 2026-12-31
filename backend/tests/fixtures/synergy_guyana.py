"""Synthetic requests, offers and private human follow-through in one signed workspace."""

from dataclasses import replace

from app.models.nodes import Entry
from app.services import chat_threads
from tests import test_workspace_observer as f
from tests.test_native_notice import enable
from tests.test_synergy_insights import attach


async def prepare(c, fixture_m, goal):
    """Install the goal and open requests before review and issue the rest later."""
    g = fixture_m.template
    title = "Grow Guyana’s tech ecosystem"

    async def describe_entry(ref, name, body, fields):
        e = await Entry.get(ref)
        e.title = name
        e.body = body
        e.custom_fields = fields
        await e.save()
        return e

    root_entry = await describe_entry(
        goal,
        title,
        "A fictional community programme. Track workshops delivered, students equipped and pilots completed. Availability is not a commitment.",
        {},
    )
    g = replace(
        g, objective_revision=f"{root_entry.record_revision}@{root_entry.updated_at}"
    )
    fixture_m.template = g
    await describe_entry(
        fixture_m.anchor,
        "Linden · Coding lab",
        "Asha is organising a Saturday web lab for 16 learners. Two facilitators can teach the first group.",
        {"goal": "Linden", "resource_requested": "Web mentors", "units": 2},
    )

    async def post(need, title, body, project, resource, qty, linked=True):
        k = "resource_requested" if need else "resource_offered"
        eid = (
            await f.request(
                c,
                "POST",
                "entries",
                track_id=g.needs if need else g.offers,
                type_id=g.need_type if need else g.offer_type,
                title=title,
                body=body,
                custom_fields={"goal": project, k: resource, "units": qty},
            )
        )["entry"]["id"]
        if linked:
            await attach(eid, goal)
        return eid

    await post(
        True,
        "Berbice · First customers",
        "The founders circle needs two shops willing to try a local inventory tool. A trial is complete when a shop returns a stock report.",
        "Berbice",
        "Pilot shops",
        2,
    )
    await post(
        True,
        "Linden · A laptop for each pair",
        "Six loan machines would let twelve beginners practise together.",
        "Linden",
        "Laptops",
        6,
    )
    await post(
        True,
        "Georgetown · Investor clinic",
        "Four founders want feedback on their first pitch. Can a local investor review the cohort?",
        "Georgetown",
        "Pitch reviewers",
        1,
    )

    async def publish_new():
        await post(
            False,
            "New Amsterdam · Market association",
            "Keisha has three interested retailers. Each store still needs to confirm its trial week.",
            "Berbice",
            "Pilot shops",
            3,
        )
        await post(
            False,
            "Device library · Weekend loans",
            "The lab can lend eight machines for one weekend. Please check power and transport first.",
            "Linden",
            "Laptops",
            8,
        )
        await post(
            True,
            "Linden · Internet for the lab",
            "One mobile hotspot is still needed. A local copy of the lesson would let learners start offline.",
            "Linden",
            "Mobile hotspots",
            1,
        )
        b = await post(
            False,
            "Diaspora developers · Saturday volunteers",
            "Devon can bring three volunteer mentors to the Linden session. The team needs the date and timetable before confirming.",
            "Linden",
            "Web mentors",
            3,
        )

        return b

    return g, publish_new


async def check(c, other, g, thread, url, publish_new):
    """Exercise the actual signed routes and scheduler against a disposable database."""
    config = await enable(c, g, operation="reserve", execute=True, dry_run=False)
    assert config["running"] and config["linkedRequests"]
    assert len((await c.get(url)).json()["gaps"]) == 4
    offer = await publish_new()
    await f._run(g, 1)
    field = (await c.get(url)).json()
    assert field["goal"]["title"] == "Grow Guyana’s tech ecosystem"
    assert {x["resource"] for x in field["gaps"]} == {
        "Pitch reviewers",
        "Mobile hotspots",
    }
    matches = {i["resource"]: i for i in [field["proposal"], *field["others"]]}
    assert set(matches) == {"Web mentors", "Pilot shops", "Laptops"}
    assert len(await chat_threads.list_messages(thread)) == 3 and not await f._inbox(c)
    first = matches["Web mentors"]
    assert first["message"] and first["progress"]["target"] == 2
    assert (await other.get(url)).status_code in (403, 404)
    reference = first["progress"]["reference"]

    async def send(kind, rev, qty=0, note="", client=c):
        payload = {
            "progress": kind,
            "reference": reference,
            "revision": rev,
            "quantity": qty,
            "note": note,
        }
        return (await client.put(url, json=payload)).status_code

    async def plan():
        current = (await c.get(url)).json()
        return next(
            m["progress"]
            for m in [current["proposal"], *current["others"]]
            if m["resource"] == "Web mentors"
        )

    assert await send("commit", 0, client=other) in (403, 404)
    assert await send("report", 0, 1, "Before coordination") == 400
    assert await send("target", 0, True) == 400
    assert await send("target", 0, 4) == 200
    assert "gap of 1" in (await plan())["advice"]
    assert await send("commit", 1) == 200
    assert await send("commit", 1) == 200
    assert await send("dismiss", 1) == 409
    assert await send("report", 2, 1, "One volunteer ran a practice session.") == 200
    result = await plan()
    assert result["revision"] == 3 and "3 still needed" in result["advice"]
    await f._run(g, 2)
    assert len(await chat_threads.list_messages(thread)) == 3 and not await f._inbox(c)
    assert (await c.delete("/api/entries/" + offer)).is_success
    assert await send("reset", 3) == 409
    redacted = (await c.get(url)).json()
    assert "practice session" not in str(redacted)
    assert "Web mentors" in {x["resource"] for x in redacted["gaps"]}
