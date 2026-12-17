"""Bounded native source-grounded relational recall via the actual chat worker."""

import pytest

from tests.test_task_tracking import patch_entry, record_task, setup_harborlight
from tests.test_task_visibility import _headers, _make_entry, _post, _workspace


async def seed_relations(client, workspace):
    headers = _headers(workspace)
    f = await setup_harborlight(client, workspace)
    venue = await record_task(
        client, headers, f, "Review Harborlight venue brief", "2026-12-12"
    )
    guest = await record_task(client, headers, f, "Prepare Harborlight guest list")
    await patch_entry(
        client,
        headers,
        venue,
        {
            "owner_record": f["owner"],
            "initiative": f["project"],
            "phase": "working",
            "signoff": f["proof"],
        },
    )
    await patch_entry(
        client,
        headers,
        guest,
        {
            "initiative": f["project"],
            "waiting_on": [venue],
            "phase": "waiting",
            "wait_reason": "Await venue approval",
        },
    )
    project = (
        await client.get(f"/api/entries/{f['project']}", headers=headers)
    ).json()["entry"]
    # An ordinary non-task relation. Its label is not an inferred owner role.
    schema = {
        "fields": [
            {
                "id": "sponsor-id",
                "key": "sponsor_record",
                "label": "Sponsor",
                "type": "relation",
                "relation": {"target": "entry"},
            }
        ]
    }
    published = await client.put(
        f"/api/entry-types/{project['type_id']}",
        headers=headers,
        json={"form_schema": schema},
    )
    assert published.status_code == 200, published.text
    await patch_entry(client, headers, f["project"], {"sponsor_record": f["owner"]})
    # A distinct same-name person in a separate ordinary App/schema.
    duplicate = await _make_entry(
        client,
        headers,
        "Independent Brightbank directory",
        {"fields": []},
        "Synthetic Mira Sol",
    )
    return {**f, "venue": venue, "guest": guest, "duplicate": duplicate}


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_native_relational_recall_fresh_threads_correction_and_revocation(
    authenticated_client, auth_token, second_user_client, second_user, monkeypatch
):
    """Real HTTP/worker/tools; synthetic model output verifies grounded plumbing."""
    import json
    import secrets

    from pydantic_ai.messages import ToolReturnPart
    from pydantic_ai.models.function import DeltaToolCall, FunctionModel

    from app.agentive.services.work_worker import process_one_due_item
    from app.agentive.tooling.dispatch import dispatch_tool
    from app.api import ai_chat
    from app.models.nodes import ChatThread
    from app.services import chat_providers, working_memory
    from app.services.chat_providers import ChatBackendRegistry
    from app.services.chat_providers.pydantic_ai_provider import PydanticAIProvider

    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", secrets.token_hex(32))
    client = authenticated_client
    client.headers["Authorization"] = f"Bearer {auth_token}"
    workspace = await _workspace(client, "Harborlight relational memory")
    headers = _headers(workspace)
    assert (
        await client.put("/api/users/me/scope", json={"workspace_id": workspace})
    ).status_code == 200
    f = await seed_relations(client, workspace)
    provider = PydanticAIProvider()
    registry = ChatBackendRegistry()
    registry.register(provider)
    monkeypatch.setattr(chat_providers, "get_registry", lambda: registry)
    monkeypatch.setattr(ai_chat, "get_registry", lambda: registry)
    monkeypatch.setattr(ai_chat.settings, "INTEGRAL_NATIVE_DURABLE_CHAT_ENABLED", True)
    observed = {}
    mode = "historical"

    def call(name, args, key):
        return {
            0: DeltaToolCall(name=name, json_args=json.dumps(args), tool_call_id=key)
        }

    async def light(messages, info):
        if mode == "historical":
            yield call(
                "answer_conversation",
                {
                    "text": "Noted as your statement, not a task change.",
                    "category": "supplied_text",
                },
                "answer",
            )
        else:
            yield call(
                "request_operational_context",
                {
                    "skill_id": (
                        "integral-relational-recall"
                        if mode.startswith("report_")
                        else "integral-entries"
                    )
                },
                "route",
            )

    async def heavy(messages, info):
        results = [
            p.content
            for m in messages
            for p in m.parts
            if isinstance(p, ToolReturnPart)
            and p.tool_name == "integral_recall_relationships"
            and not (
                isinstance(p.content, dict) and p.content.get("prior_relational_read")
            )
        ]
        if not results:
            assert "integral_recall_relationships" in {
                t.name for t in info.function_tools
            }
            phrases = (
                ["Harborlight venue brief deadline"]
                if mode == "report_resume"
                else (
                    ["Harborlight venue brief"]
                    if mode in {"report_qualified", "report_interrupted"}
                    else (
                        ["Copper notebook"]
                        if mode == "report_repeat_only"
                        else (
                            ["Unrecorded cobalt convoy"]
                            if mode == "empty"
                            else (
                                ["Synthetic Mira Sol"]
                                if mode == "two_hop"
                                else [
                                    "Synthetic Mira Sol",
                                    "Harborlight initiative",
                                    "venue brief",
                                ]
                            )
                        )
                    )
                )
            )
            yield call(
                "integral_recall_relationships",
                {
                    "subjects": phrases,
                    "presentation": (
                        "report" if mode.startswith("report_") else "context"
                    ),
                },
                f"relate-{mode}",
            )
            return
        data = results[-1]
        if mode.startswith("report_"):
            assert data["relational_report_ready"]
            if mode == "report_interrupted":
                raise RuntimeError(
                    "Synthetic transport interruption after verified read"
                )
            if mode == "report_corrected":
                await patch_entry(client, headers, f["venue"], {"by_day": "2026-12-15"})
            if mode == "report_revoked_during":
                for key in ("owner", "project"):
                    revoked = await client.delete(
                        f"/api/entries/{f[key]}/collaborators/{second_user.id}",
                        headers=headers,
                    )
                    assert revoked.status_code == 200, revoked.text
            yield "Wrong invented model answer, no citations."
            return
        observed[mode] = data
        assert data["coverage"] == "bounded_lexical_history_and_current_graph", data
        assert data["complete"] is False
        assert len(data["records"]) <= 10 and len(data["relationships"]) <= 8
        ids = {row["entry_id"]: row for row in data["records"]}
        for relation in data["relationships"]:
            assert relation["source_href"] == ids[relation["source_id"]]["href"]
            assert relation["target_href"] == ids[relation["target_id"]]["href"]
            assert relation["source_title"] == ids[relation["source_id"]]["title"]
            assert relation["target_title"] == ids[relation["target_id"]]["title"]
            assert relation["reading"]
        edges = {
            (row["source_id"], row["target_id"], row["role"])
            for row in data["relationships"]
        }
        if mode == "empty":
            assert not ids and not edges and not data["tasks"]
            assert not data["subjects"][0]["historical_statements"]
            yield "No bounded evidence found; absence is not established."
        elif mode == "relation_corrected":
            assert (f["project"], f["owner"], "declared_relation") not in edges
            assert (f["venue"], f["owner"], "task_owner_record") in edges
            assert (f["guest"], f["project"], "task_project_record") in edges
            yield "The prior sponsor relation is no longer present in current records."
        elif mode in {"two_hop", "before", "after", "archive"}:
            assert {
                f["owner"],
                f["duplicate"],
                f["project"],
                f["venue"],
                f["guest"],
            } <= set(ids), data
            assert data["subjects"][0]["ambiguous_identity"]
            assert {f["owner"], f["duplicate"]} == set(
                data["subjects"][0]["candidate_entry_ids"]
            )
            assert (f["project"], f["owner"], "declared_relation") in edges
            assert (f["venue"], f["owner"], "task_owner_record") in edges
            assert (f["guest"], f["project"], "task_project_record") in edges
            assert all(f["duplicate"] not in edge[:2] for edge in edges)
            venue = next(row for row in data["tasks"] if row["entry_id"] == f["venue"])
            assert venue["due_date"] == (
                "2026-12-12" if mode in {"two_hop", "before"} else "2026-12-14"
            )
            yield f"[{ids[f['owner']]['title']}]({ids[f['owner']]['href']}) has the declared sponsor and venue-owner links. The other same-name record is distinct. The [venue brief]({ids[f['venue']]['href']}) has current deadline {venue['due_date']}; the guest list is linked through Harborlight initiative."
        elif mode == "member_before":
            assert {f["owner"], f["project"], f["venue"], f["guest"]} <= set(ids), data
            assert all(
                "private historical" not in q["quote"].casefold()
                for group in data["subjects"]
                for q in group["historical_statements"]
            )
            yield "Current authorized links found."
        elif mode == "member_revoked":
            assert f["venue"] in ids and f["guest"] in ids
            assert all(
                f[key] not in str(data)
                for key in ("owner", "project", "proof", "duplicate")
            )
            assert all(
                "private historical" not in q["quote"].casefold()
                for group in data["subjects"]
                for q in group["historical_statements"]
            )
            yield "Current readable task records remain; restricted relationships are unavailable."
        else:
            raise AssertionError(mode)

    async def model(*args, model_role="heavy", **kwargs):
        return FunctionModel(stream_function=light if model_role == "light" else heavy)

    monkeypatch.setattr(provider, "_build_turn_model", model)
    from app.agentive.harness import skill_sources

    load_workflow = skill_sources.load_selected_workflow

    async def observed_workflow(**kwargs):
        result = await load_workflow(**kwargs)
        if mode == "report_resume":
            observed["resume_workflow"] = (
                kwargs["selected_key"],
                result[0] if result else None,
            )
        return result

    monkeypatch.setattr(skill_sources, "load_selected_workflow", observed_workflow)
    stream = ai_chat.stream_chat_turn_events

    async def drain(request, thread_id, work_item_id, after_sequence=0):
        item = await process_one_due_item(
            work_item_id=work_item_id,
            worker_id="relational-memory-fixture",
            lease_seconds=120,
        )
        assert item and item.status == (
            "failed" if mode == "report_interrupted" else "succeeded"
        ), (
            getattr(item, "failure", None),
            getattr(item, "status", None),
        )
        return await stream(request, thread_id, work_item_id, after_sequence)

    monkeypatch.setattr(ai_chat, "stream_chat_turn_events", drain)

    async def submit(c, text, key):
        thread = await c.post(
            "/api/chat/threads",
            headers=headers,
            json={"provider_id": "integral_native", "agent_id": "integral_core"},
        )
        assert thread.status_code == 200, thread.text
        thread_id = thread.json()["id"]
        result = await c.post(
            f"/api/chat/threads/{thread_id}/messages",
            headers=headers,
            json={"text": text, "client_request_id": key},
        )
        assert result.status_code == 200, result.text
        assert "event: turn-settled" in result.text
        return thread_id, result

    mode = "empty"
    await submit(client, "What do we know about the unrecorded cobalt convoy?", "empty")
    mode = "historical"
    historical = []
    for key, text in [
        (
            "sponsor",
            "Private historical note: Synthetic Mira Sol is the sponsor of the Harborlight initiative.",
        ),
        (
            "promise",
            "Harborlight initiative needs the venue brief; the promised deadline was December 12, 2026.",
        ),
    ]:
        historical.append((await submit(client, text, key))[0])
    mode = "two_hop"
    first, response = await submit(
        client, "Which current commitments relate to Synthetic Mira Sol?", "first"
    )
    assert "2026-12-12" in response.text
    principal = (await ChatThread.get(first)).user_id
    unbound = await dispatch_tool(
        "integral_recall_relationships",
        {"subjects": ["Synthetic Mira Sol"]},
        principal_id=principal,
        scope=workspace,
    )
    assert unbound.is_error
    # New reader object reads the committed encrypted storage, not run-local memory.
    index = working_memory.MemoryIndex(working_memory.MemoryScope(principal, workspace))
    revision, pointers = await index.read()
    assert revision > 0 and any(
        p.kind == "evidence" and p.entry == f["project"] for p in pointers
    )
    mode = "historical"
    correction_thread, _ = await submit(
        client,
        "The venue brief deadline was corrected to December 14, 2026; December 12 no longer applies.",
        "correction",
    )
    await patch_entry(client, headers, f["venue"], {"by_day": "2026-12-14"})
    mode = "after"
    _, response = await submit(
        client, "How do Mira, Harborlight and the venue brief relate now?", "corrected"
    )
    assert "2026-12-14" in response.text
    quotes = [
        q
        for group in observed[mode]["subjects"]
        for q in group["historical_statements"]
    ]
    assert any(
        "December 12" in q["quote"] and f"/agent?thread={historical[1]}" == q["href"]
        for q in quotes
    )
    assert any(
        "December 14" in q["quote"]
        and f"/agent?thread={correction_thread}" == q["href"]
        for q in quotes
    )
    # Archiving a source via its normal UI/API route invalidates its historical quotation.
    removed = await client.delete(f"/api/chat/threads/{historical[0]}", headers=headers)
    assert removed.status_code == 200
    mode = "archive"
    await submit(client, "How do Mira and Harborlight relate now?", "archived-source")
    assert not any(
        f"/agent?thread={historical[0]}" == q["href"]
        for group in observed[mode]["subjects"]
        for q in group["historical_statements"]
    )

    # A current relation correction must not be resurrected by historical recall.
    await patch_entry(client, headers, f["project"], {"sponsor_record": None})
    mode = "relation_corrected"
    await submit(
        client,
        "How are the current person and project records linked now?",
        "relation-corrected",
    )
    await patch_entry(client, headers, f["project"], {"sponsor_record": f["owner"]})

    # Ordinary workspace member with explicit per-Entry grants, not another
    # person's historical namespace. Remove relationship target grants later.
    await _post(
        client,
        f"/api/workspaces/{workspace}/members",
        {"member_user_id": second_user.id, "role": "member"},
        headers,
    )
    for key in ("owner", "project", "venue", "guest"):
        await _post(
            client,
            f"/api/entries/{f[key]}/collaborators",
            {"collaborator_user_id": second_user.id, "role": "viewer"},
            headers,
        )
    assert (
        await second_user_client.put(
            "/api/users/me/scope", json={"workspace_id": workspace}
        )
    ).status_code == 200
    mode = "member_before"
    await submit(
        second_user_client,
        "What are the current Harborlight links I can read?",
        "member-before",
    )
    for key in ("owner", "project"):
        revoked = await client.delete(
            f"/api/entries/{f[key]}/collaborators/{second_user.id}", headers=headers
        )
        assert revoked.status_code == 200, revoked.text
    mode = "member_revoked"
    await submit(
        second_user_client,
        "What are the current Harborlight relationships now?",
        "member-revoked",
    )

    mode = "report_revoked"
    _, response = await submit(
        second_user_client, "Show current Harborlight relations", "report-revoked"
    )
    assert "Current workspace evidence" in response.text, response.text
    assert f["owner"] not in response.text and f["project"] not in response.text
    assert "Wrong invented" not in response.text
    assert f"/entries/{f['venue']}" in response.text

    for key in ("owner", "project"):
        await _post(
            client,
            f"/api/entries/{f[key]}/collaborators",
            {"collaborator_user_id": second_user.id, "role": "viewer"},
            headers,
        )
    mode = "report_revoked_during"
    _, response = await submit(
        second_user_client,
        "Show current Harborlight relations",
        "report-revoked-during",
    )
    assert "Current workspace evidence" in response.text, response.text
    assert f["owner"] not in response.text and f["project"] not in response.text
    assert f"/entries/{f['venue']}" in response.text

    mode = "report_corrected"
    _, response = await submit(
        client,
        "Which Mira Sol is linked to Harborlight and what is the current deadline?",
        "report-corrected",
    )
    assert "Ambiguous identity" in response.text, response.text
    assert "Candidate 1" in response.text and "Candidate 2" in response.text
    for key in ("owner", "duplicate", "project", "venue"):
        assert f"/entries/{f[key]}" in response.text
    assert "2026-12-15" in response.text and "2026-12-14" not in response.text
    assert "Wrong invented" not in response.text
    assert "Historical conversation statements" in response.text
    assert f"/agent?thread={correction_thread}" in response.text

    # Stage 6 fixed evaluation: qualified phrase, repeated questions beyond
    # the 12-pointer window, exact repeated-only history, interrupted turn,
    # and a corrected canonical record on a fresh request in the same thread.
    await patch_entry(client, headers, f["venue"], {"by_day": "2026-12-14"})
    mode = "historical"
    noisy_question = "What is the current Harborlight venue brief deadline?"
    for i in range(15):
        await submit(client, noisy_question, f"stage6-repeat-{i}")
    repeat_question = "What did I say about the Copper notebook?"
    for i in range(3):
        await submit(client, repeat_question, f"stage6-copper-{i}")

    mode = "report_qualified"
    _, response = await submit(
        client,
        "Show the original and corrected Harborlight venue brief deadline with sources.",
        "stage6-qualified",
    )
    assert "2026-12-14" in response.text and f"/entries/{f['venue']}" in response.text
    assert f"/agent?thread={historical[1]}" in response.text, response.text
    assert f"/agent?thread={correction_thread}" in response.text, response.text
    assert noisy_question not in response.text

    mode = "report_repeat_only"
    _, response = await submit(
        client, "Retrieve prior Copper notebook questions", "stage6-repeat-only"
    )
    assert (
        response.text.count("What did I say about the Copper notebook") == 1
    ), response.text
    assert "No current declared relationships shown" in response.text

    mode = "report_interrupted"
    interrupted, failure = await submit(
        client, "Read the Harborlight venue brief deadline.", "stage6-interrupted"
    )
    assert '"status": "failed"' in failure.text
    assert "Current workspace evidence" not in failure.text
    # The physical path uses the same scoped terminal RunStep receipt as the
    # reconciler. Assert the actual persisted data, not a fabricated hint.
    from app.agentive.services.execution_runs import AgentRun, RunStep

    prior_runs = await AgentRun.find(
        {"context.thread_id": interrupted, "context.status": "failed"}
    )
    assert len(prior_runs) == 1
    prior_run = prior_runs[0]
    receipts = [
        x for x in await RunStep.find({"run_id": prior_run.run_id}) if x.capability_key
    ]
    assert len(receipts) == 1, [
        (x.capability_key, x.status, x.capability_op_class) for x in receipts
    ]
    receipt = receipts[0]
    assert (
        receipt.capability_key == "integral_recall_relationships"
        and receipt.status == "succeeded"
    )
    assert receipt.principal_id == principal and receipt.workspace_id == workspace
    assert receipt.work_item_id == prior_run.work_item_id
    assert receipt.capability_op_class == "read" and receipt.capability_source == "core"
    assert any(
        x["name"] == receipt.capability_key and x["op_class"] == "read"
        for x in prior_run.capability_snapshot["capabilities"]
    )
    from types import SimpleNamespace

    from app.services.chat_providers.pydantic_ai_provider import (
        _terminal_relational_read_skill,
    )

    hint_scope = SimpleNamespace(
        principal_id=principal, workspace_id=workspace, thread_id=interrupted
    )
    assert (
        await _terminal_relational_read_skill(
            hint_scope,
            prior_run,
            SimpleNamespace(
                work_item_id="synthetic-fresh", run_id="synthetic-fresh-run"
            ),
        )
        == "integral-relational-recall"
    )
    assert (
        await _terminal_relational_read_skill(hint_scope, prior_run, prior_run) is None
    )
    await patch_entry(client, headers, f["venue"], {"by_day": "2026-12-16"})
    mode = "report_resume"
    result = await client.post(
        f"/api/chat/threads/{interrupted}/messages",
        headers=headers,
        json={
            "text": "Please continue. What is the verified current Harborlight venue brief deadline?",
            "client_request_id": "stage6-resume",
        },
    )
    assert result.status_code == 200, result.text
    assert (
        "Current workspace evidence" in result.text and "2026-12-16" in result.text
    ), result.text
    assert f"/entries/{f['venue']}" in result.text
    assert "Wrong invented" not in result.text
    assert "deadline facet omitted" in result.text
    assert observed["resume_workflow"] == (
        "integral-relational-recall",
        "integral-relational-recall",
    )
