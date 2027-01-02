"""Fictional unmeasured observations and sources, with deliberately different schemas."""

import json
import time
from dataclasses import replace
from pathlib import Path

from app.models.nodes import Entry
from app.modules.synergy import Purpose, Source
from app.services import chat_threads


def profile(name):
    """Load test configuration outside the application."""
    return json.loads(Path(__file__).with_name("synergy_profiles.json").read_text())[
        name
    ]


async def sources(c, owner, installation, purpose):
    """Replay the original two-input installation for signed v1 compatibility only."""
    from tests import test_workspace_observer as f

    ws, app, slug = installation
    spec = (
        None if purpose == "discover.v1" else Purpose.model_validate(profile(purpose))
    )

    async def stream(side, extra):
        track = await f.request(
            c,
            "POST",
            "tracks",
            title=side.label,
            app_id=app,
            workspace_id=ws,
            visibility="private",
        )
        tid = track["track"]["id"]
        keys = [side.context, side.field, side.amount, *extra]
        fields = [
            {
                "key": k,
                "label": k.replace("_", " ").capitalize(),
                "type": "number" if k == side.amount else "text",
            }
            for k in keys
            if k and not k.startswith("@")
        ]
        kind = await f.request(
            c,
            "POST",
            "entry-types",
            track_id=tid,
            name=side.label,
            form_schema={"fields": fields},
        )
        typ = kind["entry_type"]["id"]
        initial = await f.request(
            c,
            "POST",
            "entries",
            track_id=tid,
            type_id=typ,
            title=side.label,
            custom_fields={},
        )
        return tid, typ, initial["entry"]["id"]

    left, lt, anchor = await stream(
        (
            spec.left
            if spec
            else Source(label="Journal", plural="journals", field="@body")
        ),
        f.p.FIELDS,
    )
    right, rt, goal = await stream(
        spec.right if spec else Source(label="Update", plural="updates", field="@body"),
        [],
    )
    grant = f.p.Grant(
        ws,
        app,
        slug,
        owner.user_id,
        purpose,
        left,
        right,
        lt,
        rt,
        left,
        owner.user_id,
        "off",
        time.time() + 900,
        relation=spec,
    )
    return grant, anchor, goal


async def prepare(c, m, goal):
    """Observe a journal entry and connect it to a later archive reference."""
    from tests import test_workspace_observer as f
    from tests.test_synergy_insights import attach

    g = m.template
    spec = g.spec
    root = await Entry.get(goal)
    root.title = "Document changes along the coast"
    await root.save()
    g = replace(g, objective_revision=f"{root.record_revision}@{root.updated_at}")
    m.template = g
    anchor = await Entry.get(m.anchor)
    anchor.title = "North beach journal"
    anchor.body = "A shifting shoreline was recorded near the footpath."
    anchor.custom_fields = {spec.left.context: "North"}
    await anchor.save()

    async def post(is_left, title, body, area="North", linked=True):
        side = spec.left if is_left else spec.right
        row = await f.request(
            c,
            "POST",
            "entries",
            track_id=g.needs if is_left else g.offers,
            type_id=g.need_type if is_left else g.offer_type,
            title=title,
            body=body,
            custom_fields={side.context: area},
        )
        key = row["entry"]["id"]
        if linked:
            await attach(key, goal)
        return key

    await post(True, "First bird walk", "Marsh birds were seen at dawn.")
    await post(False, "Cancelled coastline survey", "Withdrawn sample.")
    await post(False, "Coastline survey · South", "Other collection.", "South")
    await post(
        False,
        "Shoreline atlas · private draft",
        "Outside the approved objective.",
        linked=False,
    )
    return g, post


async def check(c, other, g, thread, url, post):
    """Test a new signed purpose with no shared quantity, role labels or input field names."""
    from tests import test_workspace_observer as f
    from tests.test_native_notice import enable

    before = await enable(c, g)
    assert before["labels"]["left"] == "Observation"
    assert before["labels"]["unit"] is None
    headers = {"X-Integral-Scope": "ws:" + g.workspace}
    await f._run(g, 1)
    assert not await chat_threads.list_messages(thread)
    assert not (await c.get(url)).json()["proposal"]
    ref = await post(False, "Coastline survey · 1890", "Sample archive abstract.")
    await f._run(g, 2)
    await f._run(g, 3)
    field = (await c.get(url)).json()
    item = field["proposal"]
    assert not field["others"] and len(field["gaps"]) == 1
    assert field["gaps"][0]["resource"] == "Wetland habitat"
    assert item["resource"] == "Shoreline change" and ref in item["offer"]
    assert item["requested"] is None and item["available"] is None
    assert "progress" not in item and "private draft" not in str(field)
    assert item["labels"]["right"] == "Reference" and "concepts" not in str(field)
    assert "Compare the two dates" in item["why"]
    assert (await other.get(url)).status_code in (403, 404)
    (msg,) = await chat_threads.list_messages(thread)
    assert msg.role == "app" and not msg.parts and not await f._inbox(c)
    path = f"/api/chat/threads/{thread.id}/app-notices/{msg.id}"
    live = (await c.get(path, headers=headers)).json()["notice"]
    assert live["link"] == item["offer"] and live["linkLabel"] == "Review reference"
    assert (await other.get(path, headers=headers)).status_code in (403, 404)
    assert (await c.delete("/api/entries/" + ref)).is_success
    assert (await c.get(url)).json()["proposal"] is None
    assert (await c.get(path, headers=headers)).json() == {"notice": None}
