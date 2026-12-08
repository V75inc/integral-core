"""Native Task registry only reads existing published Entry declarations."""

import pytest

from app.agentive.work_models import WorkItem


async def _post(client, path, payload, headers=None):
    result = await client.post(path, json=payload, headers=headers)
    assert result.status_code == 200, result.text
    return result.json()


async def _workspace(client, name):
    return (await _post(client, "/api/workspaces", {"name": name}))["workspace"]["id"]


def _headers(workspace):
    return {"X-Integral-Scope": f"ws:{workspace}"}


async def _make_entry(client, headers, label, schema, title, fields=None):
    app = await _post(
        client, "/api/apps", {"name": f"{label} App", "visibility": "private"}, headers
    )
    track = await _post(
        client,
        "/api/tracks",
        {
            "title": f"{label} Track",
            "app_id": app["app"]["id"],
            "visibility": "private",
        },
        headers,
    )
    track_id = track["track"]["id"]
    et = await _post(
        client,
        "/api/entry-types",
        {
            "track_id": track_id,
            "name": f"{label} type",
            "form_schema": schema,
        },
        headers,
    )
    entry = await _post(
        client,
        "/api/entries",
        {
            "track_id": track_id,
            "type_id": et["entry_type"]["id"],
            "title": title,
            "custom_fields": fields or {},
        },
        headers,
    )
    return entry["entry"]["id"]


@pytest.mark.asyncio
async def test_tasks_authored_schemas_scope_paging_and_freshness(
    authenticated_client, second_user_client, second_user, auth_token
):
    client = authenticated_client
    # The shared fast fixture uses a signed *test* token without a session jti.
    # This must not qualify for the native-only task read.
    denied = await client.get("/api/tasks")
    assert denied.status_code == 403
    assert auth_token
    client.headers["Authorization"] = f"Bearer {auth_token}"
    missing_scope = await client.get("/api/tasks")
    assert missing_scope.status_code == 400
    workspace = await _workspace(client, "Task visibility")
    headers = _headers(workspace)
    result = await client.get("/api/tasks", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["items"] == []
    invalid = await client.get("/api/tasks", headers=headers, params={"limit": 51})
    assert invalid.status_code == 400
    title_schema = {
        "fields": [],
        "task_semantics": {
            "version": 1,
            "outcome": {"source": "title"},
        },
    }
    first = await _make_entry(
        client, headers, "Fieldwork", title_schema, "Collect samples"
    )
    field_schema = {
        "fields": [
            {
                "id": "result-id",
                "key": "expected_result",
                "type": "text",
                "label": "Result",
            },
            {"id": "date-id", "key": "target_day", "type": "date", "label": "Date"},
        ],
        "task_semantics": {
            "version": 1,
            "outcome": {"source": "field", "field_id": "result-id"},
            "due_date_field_id": "date-id",
        },
    }
    second = await _make_entry(
        client,
        headers,
        "Review",
        field_schema,
        "Opaque record title",
        {"expected_result": "Review specimens", "target_day": "2026-12-11"},
    )
    await _make_entry(client, headers, "Notes", {"fields": []}, "Not a task")
    foreign = await _workspace(client, "Separate tasks")
    await _make_entry(
        client, _headers(foreign), "Other", title_schema, "Separate workspace"
    )
    result = await client.get("/api/tasks", headers=headers, params={"limit": 1})
    assert result.status_code == 200, result.text
    first_page = result.json()
    assert first_page["workspace_id"] == workspace
    assert len(first_page["items"]) == 1 and first_page["next_cursor"]
    result = await client.get(
        "/api/tasks",
        headers=headers,
        params={"limit": 1, "cursor": first_page["next_cursor"]},
    )
    assert result.status_code == 200, result.text
    rows = {
        row["entry_id"]: row for row in first_page["items"] + result.json()["items"]
    }
    assert result.json()["next_cursor"] is None
    assert set(rows) == {first, second}
    assert rows[first]["outcome"] == "Collect samples"
    assert rows[second]["outcome"] == "Review specimens"
    assert rows[second]["due_date"] == "2026-12-11"
    assert rows[second]["href"] == f"/entries/{second}"
    assert rows[second]["resident_assignment"] == "withdrawn"
    assert rows[second]["assignment_readiness"] is None
    canonical = await client.get(f"/api/entries/{second}", headers=headers)
    assert canonical.status_code == 200, canonical.text
    lengthy = "Review specimens " * 60
    changed = await client.put(
        f"/api/entries/{second}",
        headers=headers,
        json={
            "custom_fields": {"expected_result": lengthy, "target_day": "2026-12-11"}
        },
    )
    assert changed.status_code == 200, changed.text
    result = await client.get("/api/tasks", headers=headers)
    row = next(row for row in result.json()["items"] if row["entry_id"] == second)
    assert row["outcome"] == lengthy[:512] and row["outcome_truncated"]
    # Current source values, not a duplicated task record.
    changed = await client.put(
        f"/api/entries/{first}", json={"title": "Collect new samples"}, headers=headers
    )
    assert changed.status_code == 200, changed.text
    result = await client.get("/api/tasks", headers=headers)
    assert any(
        row["outcome"] == "Collect new samples" for row in result.json()["items"]
    )

    # No workspace access, then a scoped guest direct-Entry grant.
    denied = await second_user_client.get("/api/tasks", headers=headers)
    assert denied.status_code == 403
    await _post(
        client,
        f"/api/workspaces/{workspace}/members",
        {"member_user_id": second_user.id, "role": "guest"},
        headers,
    )
    guest = await second_user_client.get("/api/tasks", headers=headers)
    assert guest.status_code == 200, guest.text
    assert guest.json()["items"] == []
    await _post(
        client,
        f"/api/entries/{first}/collaborators",
        {"collaborator_user_id": second_user.id, "role": "viewer"},
        headers,
    )
    shared = await second_user_client.get("/api/tasks", headers=headers)
    assert shared.status_code == 200, shared.text
    assert [row["entry_id"] for row in shared.json()["items"]] == [first]
    revoked = await client.delete(
        f"/api/entries/{first}/collaborators/{second_user.id}", headers=headers
    )
    assert revoked.status_code == 200, revoked.text
    guest = await second_user_client.get("/api/tasks", headers=headers)
    assert guest.status_code == 200
    assert guest.json()["items"] == []
    await _post(
        client,
        f"/api/entries/{first}/collaborators",
        {"collaborator_user_id": second_user.id, "role": "viewer"},
        headers,
    )
    removed = await client.delete(
        f"/api/workspaces/{workspace}/members/{second_user.id}", headers=headers
    )
    assert removed.status_code == 200, removed.text
    denied = await second_user_client.get("/api/tasks", headers=headers)
    assert denied.status_code == 403

    # The source Entry lifecycle and declaration can change normally. Neither
    # archived nor withdrawn task semantics is a fabricated workflow status.
    archived = await client.put(
        f"/api/entries/{first}", headers=headers, json={"status": "archived"}
    )
    assert archived.status_code == 200, archived.text
    amended = await client.put(
        f"/api/entry-types/{canonical.json()['entry']['type_id']}",
        headers=headers,
        json={"form_schema": {"fields": field_schema["fields"]}},
    )
    assert amended.status_code == 200, amended.text
    result = await client.get("/api/tasks", headers=headers)
    assert result.status_code == 200, result.text
    (row,) = result.json()["items"]
    assert row["entry_id"] == first and row["record_status"] == "archived"


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_tasks_show_assignment_readiness_without_dispatch(
    authenticated_client, auth_token
):
    client = authenticated_client
    assert auth_token
    client.headers["Authorization"] = f"Bearer {auth_token}"
    workspace = await _workspace(client, "Assignment Tasks")
    headers = _headers(workspace)
    entry_id = await _make_entry(
        client,
        headers,
        "Assignment",
        {
            "fields": [],
            "task_semantics": {
                "version": 1,
                "outcome": {"source": "title"},
            },
        },
        "Review checklist",
    )
    config = await client.put(
        f"/api/workspaces/{workspace}/resident-assignment-settings",
        headers=headers,
        json={"enabled": True},
    )
    assert config.status_code == 200, config.text
    assigned = await client.put(
        f"/api/entries/{entry_id}/resident-assignment",
        headers=headers,
        json={"state": "assigned", "expected_assignment_revision": 0},
    )
    assert assigned.status_code == 200, assigned.text
    before = await WorkItem.find({"context.workspace_id": workspace})
    result = await client.get("/api/tasks", headers=headers)
    assert result.status_code == 200, result.text
    (row,) = result.json()["items"]
    assert row["resident_assignment"] == "assigned"
    assert row["assignment_readiness"] == "awaiting_execution_policy"
    config = await client.put(
        f"/api/workspaces/{workspace}/resident-assignment-settings",
        headers=headers,
        json={"enabled": False},
    )
    assert config.status_code == 200, config.text
    result = await client.get("/api/tasks", headers=headers)
    assert result.json()["items"][0]["assignment_readiness"] == "paused"
    after = await WorkItem.find({"context.workspace_id": workspace})
    assert {item.id for item in before} == {item.id for item in after}


@pytest.mark.asyncio
async def test_wide_workspace_tasks_preserve_page_with_batched_track_resolution(
    authenticated_client, test_user, auth_token, monkeypatch
):
    """Ordinary browsing across many tracks uses one bounded location batch."""
    from app.services import task_visibility

    client = authenticated_client
    client.headers["Authorization"] = f"Bearer {auth_token}"
    workspace = await _workspace(client, "Wide task workspace")
    headers = _headers(workspace)
    app = await _post(client, "/api/apps", {"name": "Project portfolios"}, headers)
    app_id = app["app"]["id"]
    for index in range(24):
        await _post(
            client,
            "/api/tracks",
            {"title": f"Portfolio {index}", "app_id": app_id},
            headers,
        )
    target = await _make_entry(
        client,
        headers,
        "Planning",
        {
            "fields": [],
            "task_semantics": {"version": 1, "outcome": {"source": "title"}},
        },
        "Review milestone",
    )
    calls = []
    original = task_visibility.locate_resources

    async def observe(kind, ids, **options):
        calls.append((kind, len(ids)))
        return await original(kind, ids, **options)

    monkeypatch.setattr(task_visibility, "locate_resources", observe)
    page = await task_visibility.list_declared_tasks(
        user_id=test_user.user_id, workspace_id=workspace, native_user=False, limit=10
    )
    assert [item.entry_id for item in page.items] == [target]
    assert page.next_cursor is None
    assert calls == [("track", 25)]
