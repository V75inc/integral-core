"""Tracking-only task capture through ordinary signed-in APIs."""

import pytest

from app.agentive.work_models import WorkItem
from tests.test_task_visibility import _headers, _make_entry, _workspace


@pytest.mark.asyncio
async def test_native_task_authorship_and_harborlight_lifecycle(
    authenticated_client, auth_token, second_user_client, test_user
):
    client = authenticated_client
    client.headers["Authorization"] = f"Bearer {auth_token}"
    workspace = await _workspace(client, "Harborlight")
    headers = _headers(workspace)
    schema = {
        "fields": [
            {"id": "date-id", "key": "target_day", "type": "date", "label": "Due"},
        ],
        "task_semantics": {
            "version": 1,
            "outcome": {"source": "title"},
            "due_date_field_id": "date-id",
        },
    }
    seed = await _make_entry(client, headers, "Harborlight", schema, "Initial fixture")
    destinations = await client.get("/api/tasks/destinations", headers=headers)
    assert destinations.status_code == 200, destinations.text
    assert len(destinations.json()["items"]) == 1
    destination = destinations.json()["items"][0]
    assert destination["due_date_mapped"]
    base = {k: destination[k] for k in ("track_id", "entry_type_id")}
    before = {item.id for item in await WorkItem.find({"workspace_id": workspace})}
    drafts = [
        {**base, "outcome": "Review Harborlight venue brief", "due_date": "2026-12-12"},
        {
            **base,
            "outcome": "Prepare Harborlight guest list",
            "notes": "Headcount not yet confirmed",
        },
        {**base, "outcome": "Check Harborlight print proof"},
    ]
    from app.agentive.tooling.dispatch import dispatch_tool

    unbound = await dispatch_tool(
        "integral_capture_tasks",
        {"tasks": drafts},
        principal_id=test_user.id,
        scope=workspace,
    )
    assert unbound.is_error and "native user conversation" in unbound.message
    ids = []
    for draft in drafts:
        result = await client.post("/api/tasks", json=draft, headers=headers)
        assert result.status_code == 200, result.text
        entry = result.json()["entry"]
        ids.append(entry["id"])
        assert entry["title"] == draft["outcome"]
    assert len(set(ids)) == 3
    repeat = await client.post(
        "/api/tasks",
        json={**drafts[0], "outcome": " review  harborlight venue BRIEF "},
        headers=headers,
    )
    assert repeat.status_code == 409, repeat.text
    assert (
        await client.post(
            "/api/tasks", json={**drafts[0], "due_date": "not-a-date"}, headers=headers
        )
    ).status_code == 400
    assert (
        await second_user_client.post("/api/tasks", json=drafts[0], headers=headers)
    ).status_code == 403
    changed = await client.put(
        f"/api/entries/{ids[0]}",
        headers=headers,
        json={"custom_fields": {"target_day": "2026-12-14"}},
    )
    assert changed.status_code == 200, changed.text
    archived = await client.put(
        f"/api/entries/{ids[2]}", headers=headers, json={"status": "archived"}
    )
    assert archived.status_code == 200, archived.text
    rows = await client.get("/api/tasks", headers=headers)
    assert rows.status_code == 200, rows.text
    items = {row["entry_id"]: row for row in rows.json()["items"]}
    assert set(items) == {seed, *ids}
    assert items[ids[0]]["due_date"] == "2026-12-14"
    assert items[ids[2]]["record_status"] == "archived"
    assert all(items[id]["resident_assignment"] == "withdrawn" for id in ids)
    assert {
        item.id for item in await WorkItem.find({"workspace_id": workspace})
    } == before
    entry = await client.get(f"/api/entries/{ids[1]}", headers=headers)
    assert entry.json()["entry"]["body"] == drafts[1]["notes"]


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_native_chat_capture_review_and_approval(
    authenticated_client, auth_token, monkeypatch
):
    """Real chat ingress, worker, broker and human review; model is a scripted boundary."""
    import json
    import secrets

    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", secrets.token_hex(32))

    from pydantic_ai.messages import ToolReturnPart
    from pydantic_ai.models.function import DeltaToolCall, FunctionModel

    from app.agentive.services.work_worker import process_one_due_item
    from app.agentive.staging import get_token
    from app.api import ai_chat
    from app.services import chat_providers
    from app.services.chat_providers import ChatBackendRegistry
    from app.services.chat_providers.pydantic_ai_provider import PydanticAIProvider

    client = authenticated_client
    client.headers["Authorization"] = f"Bearer {auth_token}"
    workspace = await _workspace(client, "Harborlight chat fixture")
    headers = _headers(workspace)
    scope = await client.put("/api/users/me/scope", json={"workspace_id": workspace})
    assert scope.status_code == 200, scope.text
    seed = await _make_entry(
        client,
        headers,
        "Harborlight",
        {
            "fields": [
                {"id": "date-id", "key": "target_day", "type": "date", "label": "Due"}
            ],
            "task_semantics": {
                "version": 1,
                "outcome": {"source": "title"},
                "due_date_field_id": "date-id",
            },
        },
        "Initial fixture",
    )
    dest = (await client.get("/api/tasks/destinations", headers=headers)).json()[
        "items"
    ][0]
    base = {k: dest[k] for k in ("track_id", "entry_type_id")}
    drafts = [
        {**base, "outcome": "Review Harborlight venue brief", "due_date": "2026-12-12"},
        {
            **base,
            "outcome": "Prepare Harborlight guest list",
            "notes": "Headcount not yet confirmed",
        },
        {**base, "outcome": "Check Harborlight print proof"},
    ]
    provider = PydanticAIProvider()
    registry = ChatBackendRegistry()
    registry.register(provider)
    monkeypatch.setattr(chat_providers, "get_registry", lambda: registry)
    monkeypatch.setattr(ai_chat, "get_registry", lambda: registry)
    monkeypatch.setattr(ai_chat.settings, "INTEGRAL_NATIVE_DURABLE_CHAT_ENABLED", True)
    observed = []
    mode = "capture"
    query_result = {}
    captured_ids = {}

    def call(name, args, key):
        return {
            0: DeltaToolCall(name=name, json_args=json.dumps(args), tool_call_id=key)
        }

    async def light(messages, info):
        yield call(
            "request_operational_context", {"skill_id": "integral-entries"}, "route"
        )

    async def heavy(messages, info):
        results = [
            p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)
        ]
        names = {t.name for t in info.function_tools}
        schema_results = [
            p.content for p in results if p.tool_name == "integral_get_track_schema"
        ]
        captures = [
            p.content for p in results if p.tool_name == "integral_capture_tasks"
        ]
        queries = [
            p.content for p in results if p.tool_name == "integral_query_entries"
        ]
        updates = [p.content for p in results if p.tool_name == "integral_update_entry"]
        if mode in {"correct", "archive", "query"}:
            if updates:
                yield "Review the proposed task record change."
            elif not queries:
                if "integral_query_entries" not in names:
                    yield call(
                        "search_capabilities",
                        {"query": "integral_query_entries"},
                        "search-read",
                    )
                else:
                    yield call(
                        "integral_query_entries",
                        {
                            "track_id": base["track_id"],
                            "query": "Harborlight",
                            "status": "active",
                        },
                        "query",
                    )
            elif (
                mode in {"correct", "archive"} and "integral_update_entry" not in names
            ):
                yield call(
                    "search_capabilities",
                    {"query": "integral_update_entry"},
                    "search-update",
                )
            else:
                result = queries[-1]
                query_result.update(result)
                by_id = {row["id"]: row for row in result["entries"]}
                if mode == "query":
                    assert set(by_id) == {
                        captured_ids[drafts[0]["outcome"]],
                        captured_ids[drafts[1]["outcome"]],
                    }
                    venue = by_id[captured_ids[drafts[0]["outcome"]]]
                    assert venue["custom_fields"]["target_day"] == "2026-12-14"
                    yield "\n".join(
                        f"[{row['title']}]({row['action_url']}) — {row['custom_fields'].get('target_day', 'deadline not recorded')}"
                        for row in by_id.values()
                    )
                else:
                    target = captured_ids[
                        drafts[0 if mode == "correct" else 2]["outcome"]
                    ]
                    assert target in by_id
                    patch = (
                        {"fields": {"target_day": "2026-12-14"}}
                        if mode == "correct"
                        else {"status": "archived"}
                    )
                    yield call(
                        "integral_update_entry",
                        {"entry_id": target, "updates": patch},
                        "update",
                    )
        elif captures:
            observed.append(captures[-1])
            if mode == "repeat":
                assert captures[-1].get("error"), captures[-1]
                assert "already exists" in str(captures[-1]), captures[-1]
                yield "The tasks already exist; no duplicate was recorded."
            else:
                yield "Review the tracking-only task records."
        elif "integral_capture_tasks" not in names:
            assert "load_capability" in names, names
            yield call("load_capability", {"id": "integral_entries"}, "skill")
        elif not schema_results:
            yield call(
                "integral_get_track_schema", {"track_id": base["track_id"]}, "schema"
            )
        else:
            assert base["entry_type_id"] in str(schema_results[-1]), schema_results
            assert "task_semantics" in str(schema_results[-1]), schema_results
            yield call(
                "integral_capture_tasks",
                {
                    "tasks": (
                        drafts
                        if mode != "reject"
                        else [{**base, "outcome": "Draft Harborlight welcome note"}]
                    )
                },
                "capture",
            )

    async def model(*args, model_role="heavy", **kwargs):
        return FunctionModel(stream_function=light if model_role == "light" else heavy)

    monkeypatch.setattr(provider, "_build_turn_model", model)
    stream = ai_chat.stream_chat_turn_events
    pending = []

    async def drain_then_stream(request, thread_id, work_item_id, after_sequence=0):
        item = await process_one_due_item(
            work_item_id=work_item_id,
            worker_id="task-capture-fixture",
            lease_seconds=120,
        )
        assert item is not None and item.status in {"succeeded", "waiting_for_human"}, (
            getattr(item, "failure", None),
            getattr(item, "status", None),
        )
        pending.append(item)
        return await stream(request, thread_id, work_item_id, after_sequence)

    monkeypatch.setattr(ai_chat, "stream_chat_turn_events", drain_then_stream)

    async def submit(text, key):
        thread = await client.post(
            "/api/chat/threads",
            headers=headers,
            json={"provider_id": "integral_native", "agent_id": "integral_core"},
        )
        assert thread.status_code == 200, thread.text
        result = await client.post(
            f"/api/chat/threads/{thread.json()['id']}/messages",
            headers=headers,
            json={"text": text, "client_request_id": key},
        )
        assert result.status_code == 200, result.text
        assert "event: turn-accepted" in result.text
        return thread.json()["id"], result

    thread_id, result = await submit(
        "Please record three tracking-only tasks: review Harborlight venue brief by December 12, 2026; prepare Harborlight guest list, headcount not confirmed; and check Harborlight print proof. Do not execute any task.",
        "harborlight-capture",
    )
    # Approval comes from the signed-in human, not the model.
    from app.agentive.staging_store import StagedChangeRecord

    records = await StagedChangeRecord.find({"workspace_id": workspace})
    assert len(records) == 1, (records, observed, result.text)
    token = records[0].token
    change = await get_token(token)
    assert change.kind == "batch" and len(change.payload["operations"]) == 3
    assert change.origin_proof
    assert change.origin_proof["thread_id"] == thread_id
    source_work = await WorkItem.get(
        f"o.WorkItem.{change.origin_proof['work_item_id']}"
    )
    assert (
        source_work.input_payload["accepted_message_id"]
        == result.headers["X-Integral-Accepted-Message"]
    )
    assert {
        row["entry_id"]
        for row in (await client.get("/api/tasks", headers=headers)).json()["items"]
    } == {seed}
    approved = await client.post(
        "/api/agentive/staging/bless-token", headers=headers, json={"token": token}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json().get("ok"), approved.text
    rows = (await client.get("/api/tasks", headers=headers)).json()["items"]
    assert {row["outcome"] for row in rows} == {
        "Initial fixture",
        *(draft["outcome"] for draft in drafts),
    }, approved.text
    assert all(row["resident_assignment"] == "withdrawn" for row in rows)

    captured_ids.update({row["outcome"]: row["entry_id"] for row in rows})

    async def pending_token():
        records = await StagedChangeRecord.find(
            {"workspace_id": workspace, "state": "pending"}
        )
        assert len(records) == 1, records
        return records[0].token

    async def approve_pending():
        token = await pending_token()
        approved = await client.post(
            "/api/agentive/staging/bless-token", headers=headers, json={"token": token}
        )
        assert approved.status_code == 200 and approved.json().get("ok"), approved.text

    mode = "repeat"
    _, repeated = await submit(
        "Please record the same three Harborlight tracking tasks again.",
        "harborlight-repeat",
    )
    assert "already exist" in repeated.text, repeated.text
    assert not await StagedChangeRecord.find(
        {"workspace_id": workspace, "state": "pending"}
    )
    assert {
        row["entry_id"]
        for row in (await client.get("/api/tasks", headers=headers)).json()["items"]
    } == set(captured_ids.values())

    mode = "correct"
    await submit(
        "Move the Harborlight venue brief deadline to December 14, 2026.",
        "harborlight-correction",
    )
    before = (await client.get("/api/tasks", headers=headers)).json()["items"]
    assert (
        next(
            row
            for row in before
            if row["entry_id"] == captured_ids[drafts[0]["outcome"]]
        )["due_date"]
        == "2026-12-12"
    )
    await approve_pending()
    mode = "archive"
    await submit(
        "Archive the Harborlight print proof tracking record; do not mark completion.",
        "harborlight-archive",
    )
    await approve_pending()
    mode = "query"
    _, response = await submit(
        "What Harborlight task records are still active, and what are their dates?",
        "harborlight-current",
    )
    assert "2026-12-14" in response.text, response.text
    assert "Check Harborlight print proof" not in str(query_result["entries"])
    current_rows = (await client.get("/api/tasks", headers=headers)).json()["items"]
    assert {row["entry_id"] for row in current_rows} == set(captured_ids.values())
    assert (
        next(
            row
            for row in current_rows
            if row["entry_id"] == captured_ids[drafts[2]["outcome"]]
        )["record_status"]
        == "archived"
    )

    mode = "reject"
    await submit(
        "Record a tracking-only task: draft Harborlight welcome note.",
        "harborlight-reject",
    )
    token = await pending_token()
    rejected = await client.post(
        "/api/agentive/staging/revoke-token", headers=headers, json={"token": token}
    )
    assert rejected.status_code == 200 and rejected.json().get("ok"), rejected.text
    assert {
        row["entry_id"]
        for row in (await client.get("/api/tasks", headers=headers)).json()["items"]
    } == set(captured_ids.values())


@pytest.mark.asyncio
async def test_native_capture_field_outcome_and_unmapped_due_date(
    authenticated_client, auth_token
):
    client = authenticated_client
    client.headers["Authorization"] = f"Bearer {auth_token}"
    workspace = await _workspace(client, "Unmapped deadline")
    headers = _headers(workspace)
    seed = await _make_entry(
        client,
        headers,
        "Fixture",
        {
            "fields": [
                {"id": "result-id", "key": "result", "label": "Result", "type": "text"}
            ],
            "task_semantics": {
                "version": 1,
                "outcome": {"source": "field", "field_id": "result-id"},
            },
        },
        "Initial fixture",
        {"result": "Existing outcome"},
    )
    dest = (await client.get("/api/tasks/destinations", headers=headers)).json()[
        "items"
    ][0]
    assert not dest["due_date_mapped"]
    draft = {
        "track_id": dest["track_id"],
        "entry_type_id": dest["entry_type_id"],
        "outcome": "Draft Harborlight agenda",
        "due_date": "2026-12-20",
        "notes": "Time uncertain",
    }
    invalid = await client.post(
        "/api/tasks", headers=headers, json={**draft, "due_date": 1797724800}
    )
    assert invalid.status_code == 400, invalid.text
    response = await client.post("/api/tasks", headers=headers, json=draft)
    assert response.status_code == 200, response.text
    created = response.json()["entry"]
    assert created["custom_fields"]["result"] == draft["outcome"]
    assert "2026-12-20" in created["body"] and "Time uncertain" in created["body"]
    rows = (await client.get("/api/tasks", headers=headers)).json()["items"]
    assert {row["entry_id"] for row in rows} == {seed, created["id"]}
    assert (
        next(row for row in rows if row["entry_id"] == created["id"])["due_date"]
        is None
    )
