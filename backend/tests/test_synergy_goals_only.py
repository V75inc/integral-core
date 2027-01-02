"""Native Goals constraints survive a stopped observer and mutable display names."""

from types import SimpleNamespace

import pytest

from app.modules.synergy_records import native_goal_schema
from app.services.synergy_goals import SynergyRecords, binding
from tests.test_workspace_observer import request

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


async def test_goals_only(authenticated_client, test_user):
    """Filter by identity before paging and keep ordinary tracks intact."""
    c = authenticated_client
    ws = (await request(c, "POST", "workspaces", name="Synthetic workspace"))[
        "workspace"
    ]["id"]
    app = (
        await request(
            c,
            "POST",
            "apps",
            name="Synthetic app",
            workspace_id=ws,
            visibility="private",
        )
    )["app"]["id"]

    async def track(title):
        return (
            await request(
                c,
                "POST",
                "tracks",
                app_id=app,
                workspace_id=ws,
                title=title,
                visibility="private",
            )
        )["track"]["id"]

    async def kind(tid, name, schema):
        return (
            await request(
                c, "POST", "entry-types", track_id=tid, name=name, form_schema=schema
            )
        )["entry_type"]["id"]

    tid = await track("Renamed outcomes")
    ordinary = await track("Goals")
    goal = await kind(tid, "Goal", native_goal_schema())
    note = await kind(tid, "Journal", {"fields": []})
    other = await kind(ordinary, "Journal", {"fields": []})
    old = (
        await request(
            c,
            "POST",
            "entries",
            track_id=tid,
            type_id=note,
            title="Legacy note",
            body="Fictional note",
        )
    )["entry"]["id"]
    await SynergyRecords.create(
        id=binding(SimpleNamespace(workspace=ws, app=app)),
        workspace=ws,
        app=app,
        tracks={"goal": tid},
        types={"goal": goal},
    )
    listing = "tracks/" + tid
    for url in ["entry-types?track_id=" + tid, listing + "/detail"]:
        types = (await request(c, "GET", url))["entry_types"]
        assert [t["id"] for t in types] == [goal]
    for payload in [{"type_id": note}, {"type_id": other}, {}]:
        r = await c.post(
            "/api/entries",
            json=dict(track_id=tid, title="Blocked", body="Fiction", **payload),
        )
        assert r.status_code in (400, 403, 404, 422), r.text[:126]
    assert (
        await c.post(
            "/api/entry-types",
            json={"track_id": tid, "name": "Other", "form_schema": {"fields": []}},
        )
    ).status_code == 400
    ids = []
    for stage in ("Draft", "Active", "Paused", "Retired"):
        entry = (
            await request(
                c,
                "POST",
                "entries",
                track_id=tid,
                type_id=goal,
                title=stage + " outcome",
                body="",
                custom_fields={"stage": stage},
            )
        )["entry"]
        ids.append(entry["id"])
    assert (
        await c.put("/api/entries/" + ids[0], json={"type_id": note})
    ).status_code == 400
    for path in [listing + "/entries", "entries?track_id=" + tid]:
        r = await c.get("/api/" + path, headers={"X-Integral-Scope": "ws:" + ws})
        assert r.is_success
        data = r.json()
        assert sorted(row["id"] for row in data["entries"]) == sorted(ids), path
        assert data["total"] == 4
    assert not (await request(c, "GET", listing + "/entries?q=Legacy"))["entries"]
    assert (await request(c, "GET", listing + "?include_entry_count=true"))["track"][
        "entry_count"
    ] == 4
    assert (await request(c, "GET", "entries/" + old))["entry"][
        "title"
    ] == "Legacy note"
    await request(
        c,
        "POST",
        "entries",
        track_id=ordinary,
        type_id=other,
        title="Ordinary note",
        body="Fictional note",
    )
    assert (
        len((await request(c, "GET", "tracks/" + ordinary + "/entries"))["entries"])
        == 1
    )

    from app.services.bulk_move_entries import prepare_bulk_move

    assert (await request(c, "GET", listing + "/detail"))["track"][
        "required_entry_type_id"
    ] == goal
    assert (
        await c.put("/api/entry-types/" + goal, json={"name": "Journal copy"})
    ).status_code == 400
    assert (
        await c.put("/api/entry-types/" + goal, json={"form_schema": {"fields": []}})
    ).status_code == 400
    assert (await c.delete("/api/entry-types/" + goal)).status_code == 400
    page = await request(c, "GET", listing + "/entries?limit=2")
    assert len(page["entries"]) == 2 and page["total"] == 4 and page["has_more"]
    tail = (
        await c.get(
            "/api/" + listing + "/entries",
            params={"limit": 2, "cursor": page["next_cursor"]},
        )
    ).json()
    assert not tail["has_more"] and {
        row["id"] for row in page["entries"] + tail["entries"]
    } == set(ids)
    source = (await request(c, "GET", "tracks/" + ordinary + "/entries"))["entries"][0]
    preview = await prepare_bulk_move(
        user_id=test_user.user_id,
        workspace_id=ws,
        entry_ids=[source["id"]],
        target_track_id=tid,
        entry_type_mapping={"journal": "journal"},
        field_mapping={"journal": {}},
    )
    assert preview.get("error") == "mapping_required", preview
    menu = (await request(c, "GET", "apps/" + app + "/tracks"))["tracks"]
    assert {row["id"]: row["entry_count"] for row in menu} == {tid: 4, ordinary: 1}
