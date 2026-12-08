"""Current task tracking from published schema and canonical source links."""

import pytest

from tests.test_task_visibility import _headers, _post, _workspace

STATES = {
    "queued": "open",
    "working": "in_progress",
    "waiting": "blocked",
    "signed_off": "completed",
    "withdrawn": "cancelled",
}
FIELDS = [
    {
        "id": "workflow",
        "key": "phase",
        "label": "Phase",
        "type": "select",
        "enum": list(STATES),
    },
    {"id": "deadline", "key": "by_day", "label": "Due", "type": "date"},
    {
        "id": "responsible",
        "key": "owner_record",
        "label": "Owner",
        "type": "relation",
        "relation": {"target": "entry"},
    },
    {
        "id": "project",
        "key": "initiative",
        "label": "Project",
        "type": "relation",
        "relation": {"target": "entry"},
    },
    {"id": "reason", "key": "wait_reason", "label": "Blocker", "type": "text"},
    {
        "id": "dependencies",
        "key": "waiting_on",
        "label": "Depends on",
        "type": "relation",
        "relation": {"target": "entry", "many": True},
    },
    {
        "id": "proof",
        "key": "signoff",
        "label": "Evidence",
        "type": "relation",
        "relation": {"target": "entry"},
    },
]
SCHEMA = {
    "fields": FIELDS,
    "task_semantics": {
        "version": 2,
        "outcome": {"source": "title"},
        "due_date_field_id": "deadline",
        "dependencies_field_id": "dependencies",
        "tracking": {
            "status_field_id": "workflow",
            "status_map": STATES,
            "initial_value": "queued",
            "owner_field_id": "responsible",
            "project_field_id": "project",
            "blocker_field_id": "reason",
            "completion_evidence": {
                "relation_field_id": "proof",
                "source_field_id": "accepted",
                "equals": True,
            },
        },
    },
}


async def setup_harborlight(client, workspace):
    headers = _headers(workspace)
    app = (
        await _post(
            client,
            "/api/apps",
            {"name": "Harborlight event", "visibility": "private"},
            headers,
        )
    )["app"]["id"]
    track = (
        await _post(
            client,
            "/api/tracks",
            {"title": "Harborlight planning", "app_id": app, "visibility": "private"},
            headers,
        )
    )["track"]["id"]

    async def create_type(name, schema):
        return (
            await _post(
                client,
                "/api/entry-types",
                {"track_id": track, "name": name, "form_schema": schema},
                headers,
            )
        )["entry_type"]["id"]

    async def create_entry(type_id, title, fields=None):
        return (
            await _post(
                client,
                "/api/entries",
                {
                    "track_id": track,
                    "type_id": type_id,
                    "title": title,
                    "custom_fields": fields or {},
                },
                headers,
            )
        )["entry"]["id"]

    person_type = await create_type("Person", {"fields": []})
    project_type = await create_type("Project", {"fields": []})
    evidence_type = await create_type(
        "Signoff",
        {
            "fields": [
                {
                    "id": "accepted",
                    "key": "signed",
                    "label": "Accepted",
                    "type": "boolean",
                }
            ]
        },
    )
    task_type = await create_type("Commitment", SCHEMA)
    person = await create_entry(person_type, "Synthetic Mira Sol")
    project = await create_entry(project_type, "Harborlight initiative")
    proof = await create_entry(
        evidence_type, "Venue approval evidence", {"signed": False}
    )
    return {
        "track_id": track,
        "entry_type_id": task_type,
        "owner": person,
        "project": project,
        "proof": proof,
        "app": app,
    }


async def record_task(client, headers, fixture, outcome, date=None):
    return (
        await _post(
            client,
            "/api/tasks",
            {
                "track_id": fixture["track_id"],
                "entry_type_id": fixture["entry_type_id"],
                "outcome": outcome,
                **({"due_date": date} if date else {}),
            },
            headers,
        )
    )["entry"]["id"]


async def patch_entry(client, headers, entry_id, fields):
    result = await client.put(
        f"/api/entries/{entry_id}", json={"custom_fields": fields}, headers=headers
    )
    assert result.status_code == 200, result.text
    return result.json()["entry"]


async def tasks(client, headers):
    result = await client.get("/api/tasks", headers=headers)
    assert result.status_code == 200, result.text
    return {row["entry_id"]: row for row in result.json()["items"]}


@pytest.mark.asyncio
async def test_harborlight_tracking_fresh_evidence_and_scope(
    authenticated_client, auth_token, second_user_client, second_user
):
    client = authenticated_client
    client.headers["Authorization"] = f"Bearer {auth_token}"
    workspace = await _workspace(client, "Harborlight tracking")
    headers = _headers(workspace)
    f = await setup_harborlight(client, workspace)
    from app.agentive.tooling.dispatch import dispatch_tool
    from app.models.nodes import ChatThread

    identity = await client.get("/api/auth/me")
    assert identity.status_code == 200
    # Use the principal of an ordinary native thread; no active turn is bound.
    thread_response = await client.post(
        "/api/chat/threads",
        headers=headers,
        json={"provider_id": "integral_native", "agent_id": "integral_core"},
    )
    assert thread_response.status_code == 200
    thread = await ChatThread.get(thread_response.json()["id"])
    unbound = await dispatch_tool(
        "integral_list_tracked_tasks", {}, principal_id=thread.user_id, scope=workspace
    )
    assert unbound.is_error and "bound native user conversation" in unbound.message
    venue = await record_task(
        client, headers, f, "Review Harborlight venue brief", "2026-12-12"
    )
    guest = await record_task(client, headers, f, "Prepare Harborlight guest list")
    print_proof = await record_task(client, headers, f, "Check Harborlight print proof")
    initial = await tasks(client, headers)
    assert set(initial) == {venue, guest, print_proof}
    assert all(
        row["tracking"]["status"] == "open"
        and row["resident_assignment"] == "withdrawn"
        for row in initial.values()
    )
    assert initial[venue]["tracking"]["owner_state"] == "unset"

    await patch_entry(
        client,
        headers,
        venue,
        {
            "phase": "working",
            "by_day": "2026-12-14",
            "owner_record": f["owner"],
            "initiative": f["project"],
            "signoff": f["proof"],
        },
    )
    await patch_entry(
        client,
        headers,
        guest,
        {
            "phase": "waiting",
            "wait_reason": "Await venue approval",
            "waiting_on": [venue],
            "initiative": f["project"],
        },
    )
    await patch_entry(client, headers, print_proof, {"phase": "withdrawn"})
    rows = await tasks(client, headers)
    assert rows[venue]["due_date"] == "2026-12-14"
    assert rows[venue]["revision"] > initial[venue]["revision"]
    tracking = rows[venue]["tracking"]
    assert tracking["owner"]["entry_id"] == f["owner"]
    assert tracking["project"]["entry_id"] == f["project"]
    assert tracking["status"] == "in_progress"
    assert rows[guest]["tracking"]["dependency_state"] == "blocked"
    assert rows[guest]["tracking"]["dependencies"][0]["source"]["entry_id"] == venue
    assert rows[guest]["tracking"]["blocker"] == "Await venue approval"
    assert rows[print_proof]["tracking"]["status"] == "cancelled"
    assert rows[print_proof]["record_status"] == "active"
    await patch_entry(client, headers, venue, {"phase": "signed_off"})
    assert (await tasks(client, headers))[venue]["tracking"][
        "completion"
    ] == "unverified"
    await patch_entry(client, headers, f["proof"], {"signed": True})
    current = await tasks(client, headers)
    assert current[venue]["tracking"]["completion"] == "verified"
    assert current[venue]["tracking"]["evidence"]["entry_id"] == f["proof"]
    assert current[guest]["tracking"]["dependency_state"] == "clear"
    # Changing the evidence revokes the live verdict, without changing task ID.
    await patch_entry(client, headers, f["proof"], {"signed": False})
    stale = await tasks(client, headers)
    assert stale[venue]["tracking"]["completion"] == "unverified"
    assert stale[guest]["tracking"]["dependency_state"] == "blocked"
    await patch_entry(client, headers, f["proof"], {"signed": True})
    # A guest with only a direct task grant must not see related records.
    await _post(
        client,
        f"/api/workspaces/{workspace}/members",
        {"member_user_id": second_user.id, "role": "guest"},
        headers,
    )
    await _post(
        client,
        f"/api/entries/{venue}/collaborators",
        {"collaborator_user_id": second_user.id, "role": "viewer"},
        headers,
    )
    await _post(
        client,
        f"/api/entries/{guest}/collaborators",
        {"collaborator_user_id": second_user.id, "role": "viewer"},
        headers,
    )
    restricted = await tasks(second_user_client, headers)
    assert set(restricted) == {venue, guest}
    assert restricted[venue]["tracking"]["owner_state"] == "unavailable"
    assert restricted[venue]["tracking"]["project_state"] == "unavailable"
    assert restricted[venue]["tracking"]["completion"] == "unverified"
    assert restricted[venue]["tracking"]["evidence"] is None
    assert restricted[guest]["tracking"]["dependency_state"] == "unknown"
    assert all(f[key] not in str(restricted) for key in ("owner", "project", "proof"))
    # With only the guest-list record, even the dependency ID must be withheld.
    revoked = await client.delete(
        f"/api/entries/{venue}/collaborators/{second_user.id}", headers=headers
    )
    assert revoked.status_code == 200, revoked.text
    restricted = await tasks(second_user_client, headers)
    assert set(restricted) == {guest}
    assert restricted[guest]["tracking"]["dependency_state"] == "unknown"
    assert not restricted[guest]["tracking"]["dependencies"]
    assert venue not in str(restricted)


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_native_chat_tracking_current_sources_and_memory(
    authenticated_client, auth_token, monkeypatch
):
    """Script only model outputs; use actual HTTP chat, worker, broker and reviews."""
    import json
    import secrets

    from pydantic_ai.messages import ToolReturnPart
    from pydantic_ai.models.function import DeltaToolCall, FunctionModel

    from app.agentive.services.work_worker import process_one_due_item
    from app.agentive.staging_store import StagedChangeRecord
    from app.api import ai_chat
    from app.services import chat_providers, working_memory
    from app.services.chat_providers import ChatBackendRegistry
    from app.services.chat_providers.pydantic_ai_provider import PydanticAIProvider

    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", secrets.token_hex(32))
    client = authenticated_client
    client.headers["Authorization"] = f"Bearer {auth_token}"
    workspace = await _workspace(client, "Harborlight conversation tracking")
    headers = _headers(workspace)
    scope = await client.put("/api/users/me/scope", json={"workspace_id": workspace})
    assert scope.status_code == 200
    f = await setup_harborlight(client, workspace)
    base = {k: f[k] for k in ("track_id", "entry_type_id")}
    drafts = [
        {**base, "outcome": "Review Harborlight venue brief", "due_date": "2026-12-12"},
        {
            **base,
            "outcome": "Prepare Harborlight guest list",
            "notes": "Headcount uncertain",
        },
        {**base, "outcome": "Check Harborlight print proof"},
    ]
    provider = PydanticAIProvider()
    registry = ChatBackendRegistry()
    registry.register(provider)
    monkeypatch.setattr(chat_providers, "get_registry", lambda: registry)
    monkeypatch.setattr(ai_chat, "get_registry", lambda: registry)
    monkeypatch.setattr(ai_chat.settings, "INTEGRAL_NATIVE_DURABLE_CHAT_ENABLED", True)
    mode = "capture"
    observed = {}
    identifiers = {}
    state = {}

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
        by_tool = {p.tool_name: p.content for p in results}
        if mode == "capture":
            if "integral_capture_tasks" in by_tool:
                yield "Review three unassigned tracking records."
            elif "integral_capture_tasks" not in names:
                yield call("load_capability", {"id": "integral_entries"}, "load")
            elif "integral_get_track_schema" not in by_tool:
                yield call(
                    "integral_get_track_schema", {"track_id": f["track_id"]}, "schema"
                )
            else:
                assert f["entry_type_id"] in str(by_tool["integral_get_track_schema"])
                assert '"version": 2' in json.dumps(
                    by_tool["integral_get_track_schema"]
                )
                yield call("integral_capture_tasks", {"tasks": drafts}, "capture")
        elif mode == "recall":
            if "integral_recall_prior_conversation" not in by_tool:
                yield call(
                    "integral_recall_prior_conversation",
                    {"query": "Harborlight venue brief"},
                    "historical",
                )
            else:
                observed["recall"] = by_tool["integral_recall_prior_conversation"]
                yield "Historical references only; current status requires a current task read."
        elif mode in {
            "venue_update",
            "guest_update",
            "cancel",
            "claim_completion",
            "signoff",
        }:
            if "integral_update_entry" in by_tool:
                yield "Review this canonical record correction."
            elif "integral_query_entries" not in by_tool:
                if "integral_query_entries" not in names:
                    yield call(
                        "search_capabilities",
                        {"query": "integral_query_entries"},
                        "search-read",
                    )
                else:
                    yield call(
                        "integral_query_entries",
                        {"track_id": f["track_id"], "limit": 10},
                        "sources",
                    )
            elif "integral_update_entry" not in names:
                yield call(
                    "search_capabilities",
                    {"query": "integral_update_entry"},
                    "search-update",
                )
            else:
                rows = {
                    row["title"]: row["id"]
                    for row in by_tool["integral_query_entries"]["entries"]
                }
                venue = rows["Review Harborlight venue brief"]
                guest = rows["Prepare Harborlight guest list"]
                print_proof = rows["Check Harborlight print proof"]
                assert (venue, guest, print_proof) == (
                    identifiers["venue"],
                    identifiers["guest"],
                    identifiers["print"],
                )
                changes = {
                    "venue_update": (
                        venue,
                        {
                            "phase": "working",
                            "by_day": "2026-12-14",
                            "owner_record": rows["Synthetic Mira Sol"],
                            "initiative": rows["Harborlight initiative"],
                            "signoff": rows["Venue approval evidence"],
                        },
                    ),
                    "guest_update": (
                        guest,
                        {
                            "phase": "waiting",
                            "wait_reason": "Await venue approval",
                            "waiting_on": [venue],
                            "initiative": rows["Harborlight initiative"],
                        },
                    ),
                    "cancel": (print_proof, {"phase": "withdrawn"}),
                    "claim_completion": (venue, {"phase": "signed_off"}),
                    "signoff": (rows["Venue approval evidence"], {"signed": True}),
                }
                target, fields = changes[mode]
                yield call(
                    "integral_update_entry",
                    {"entry_id": target, "updates": {"fields": fields}},
                    "update",
                )
        else:
            if "integral_list_tracked_tasks" in by_tool:
                result = by_tool["integral_list_tracked_tasks"]
                assert result["coverage"].startswith("current bounded")
                observed[mode] = result
                rows = {row["entry_id"]: row for row in result["items"]}
                assert set(rows) == set(identifiers.values())
                venue = rows[identifiers["venue"]]
                guest = rows[identifiers["guest"]]
                print_proof = rows[identifiers["print"]]
                if mode == "initial_read":
                    assert all(
                        row["tracking"]["status"] == "open" for row in rows.values()
                    )
                    yield "Three open task records."
                else:
                    assert venue["due_date"] == "2026-12-14"
                    assert venue["tracking"]["owner"]["entry_id"] == f["owner"]
                    assert (
                        guest["tracking"]["dependencies"][0]["source"]["entry_id"]
                        == identifiers["venue"]
                    )
                    assert print_proof["tracking"]["status"] == "cancelled"
                    assert (
                        venue["tracking"]["completion"] == state["expected_completion"]
                    )
                    assert (
                        guest["tracking"]["dependency_state"]
                        == state["expected_dependencies"]
                    )
                    yield f"[{venue['outcome']}]({venue['href']}) — due {venue['due_date']}, completion {venue['tracking']['completion']}; [{guest['outcome']}]({guest['href']}) — {guest['tracking']['status']}; [{print_proof['outcome']}]({print_proof['href']}) — cancelled."
            elif "integral_list_tracked_tasks" not in names:
                assert "search_capabilities" not in by_tool, (names, by_tool)
                yield call(
                    "search_capabilities",
                    {"query": "integral_list_tracked_tasks"},
                    "search-tracking",
                )
            else:
                yield call(
                    "integral_list_tracked_tasks",
                    {"track_id": f["track_id"]},
                    "current",
                )

    async def model(*args, model_role="heavy", **kwargs):
        return FunctionModel(stream_function=light if model_role == "light" else heavy)

    monkeypatch.setattr(provider, "_build_turn_model", model)
    stream = ai_chat.stream_chat_turn_events

    async def drain(request, thread_id, work_item_id, after_sequence=0):
        item = await process_one_due_item(
            work_item_id=work_item_id,
            worker_id="task-tracking-fixture",
            lease_seconds=120,
        )
        assert item and item.status in {"succeeded", "waiting_for_human"}, (
            getattr(item, "failure", None),
            getattr(item, "status", None),
        )
        return await stream(request, thread_id, work_item_id, after_sequence)

    monkeypatch.setattr(ai_chat, "stream_chat_turn_events", drain)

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
        return thread.json()["id"], result

    async def approve():
        pending = await StagedChangeRecord.find(
            {"workspace_id": workspace, "state": "pending"}
        )
        assert len(pending) == 1, pending
        result = await client.post(
            "/api/agentive/staging/bless-token",
            headers=headers,
            json={"token": pending[0].token},
        )
        assert result.status_code == 200 and result.json().get("ok"), result.text

    await submit(
        "Record three tracking-only commitments: review Harborlight venue brief by December 12, 2026; prepare Harborlight guest list, headcount uncertain; check Harborlight print proof. Do not execute any.",
        "capture",
    )
    assert not await tasks(client, headers)
    await approve()
    rows = await tasks(client, headers)
    by_title = {row["outcome"]: row["entry_id"] for row in rows.values()}
    identifiers.update(
        venue=by_title[drafts[0]["outcome"]],
        guest=by_title[drafts[1]["outcome"]],
        print=by_title[drafts[2]["outcome"]],
    )
    mode = "initial_read"
    initial_thread, initial_response = await submit(
        "What Harborlight tasks are recorded?", "initial"
    )
    assert "Three open task records" in initial_response.text
    from app.models.nodes import ChatThread

    bound_thread = await ChatThread.get(initial_thread)
    memory_scope = working_memory.MemoryScope(bound_thread.user_id, workspace)
    _, initial_pointers = await working_memory.MemoryIndex(memory_scope).read()
    assert any(
        pointer.kind == "evidence"
        and pointer.entry == identifiers["venue"]
        and pointer.thread == initial_thread
        and pointer.entry_revision == rows[identifiers["venue"]]["revision"]
        for pointer in initial_pointers
    ), [
        (pointer.kind, pointer.entry, pointer.thread, pointer.entry_revision)
        for pointer in initial_pointers
    ]

    for mode, text in [
        (
            "venue_update",
            "Correct venue brief to Dec 14 2026, mark working; link Synthetic Mira Sol as owner, Harborlight initiative as project and Venue approval evidence as signoff.",
        ),
        (
            "guest_update",
            "Mark Harborlight guest list waiting, recorded blocker Await venue approval; link venue brief as dependency and Harborlight initiative as project.",
        ),
        (
            "cancel",
            "Cancel Harborlight print proof tracking record, do not archive or delete it.",
        ),
        (
            "claim_completion",
            "Mark venue brief signed off as recorded status; approval evidence has not yet been confirmed.",
        ),
    ]:
        await submit(text, mode)
        await approve()
    mode = "unverified_read"
    state.update(expected_completion="unverified", expected_dependencies="blocked")
    _, first_answer = await submit(
        "Which Harborlight commitments are outstanding, and which are evidence verified?",
        "unverified",
    )
    assert "completion unverified" in first_answer.text
    assert "2026-12-14" in first_answer.text
    mode = "signoff"
    await submit(
        "The venue approval evidence was accepted. Record signed as true on that existing evidence record.",
        "signoff",
    )
    await approve()
    mode = "current_read"
    state.update(expected_completion="verified", expected_dependencies="clear")
    current_thread, current_answer = await submit(
        "From a fresh conversation, what is our current Harborlight task status and evidence?",
        "current",
    )
    assert (
        "completion verified" in current_answer.text
        and "cancelled" in current_answer.text
    )
    current = await tasks(client, headers)
    assert set(current) == set(identifiers.values())
    _, pointers = await working_memory.MemoryIndex(memory_scope).read()
    assert any(
        pointer.kind == "evidence"
        and pointer.entry == f["owner"]
        and pointer.thread == current_thread
        for pointer in pointers
    )
    assert any(
        pointer.kind == "evidence"
        and pointer.entry == f["proof"]
        and pointer.thread == current_thread
        for pointer in pointers
    )
    # Revision-bound locators point to current authoritative records, not old prose.
    assert any(
        pointer.kind == "evidence"
        and pointer.entry == identifiers["venue"]
        and pointer.entry_revision == current[identifiers["venue"]]["revision"]
        for pointer in pointers
    )
    assert all(row["resident_assignment"] == "withdrawn" for row in current.values())
    mode = "recall"
    await submit("What did we discuss about Harborlight venue brief before?", "recall")
    assert observed["recall"]["requires_current_lookup"] is True
    assert observed["recall"]["verified_resource_locators"], observed["recall"]
    for locator in observed["recall"]["verified_resource_locators"]:
        canonical = (
            await client.get(f"/api/entries/{locator['entry_id']}", headers=headers)
        ).json()["entry"]
        assert locator["source_revision"] == canonical["record_revision"]


@pytest.mark.parametrize(
    "mutation",
    [
        lambda spec: spec["tracking"]["status_map"].pop("withdrawn"),
        lambda spec: spec["tracking"].update(initial_value="signed_off"),
        lambda spec: spec["tracking"].update(owner_field_id="project"),
        lambda spec: spec["tracking"].update(project_field_id="deadline"),
        lambda spec: spec.update(version=1),
        lambda spec: spec["tracking"].update(execution_principal="system"),
    ],
)
def test_v2_contract_rejects_ambiguous_tracking_and_execution_fields(mutation):
    from copy import deepcopy

    from app.contracts.task_semantics import validate_task_semantics

    spec = deepcopy(SCHEMA["task_semantics"])
    mutation(spec)
    with pytest.raises(ValueError):
        validate_task_semantics(spec, FIELDS)
