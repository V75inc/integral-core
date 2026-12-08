"""Source-bound memory projection: actual graph, durable rows and scope gates."""

import asyncio
import base64
import secrets
from datetime import datetime, timedelta, timezone
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from jvspatial.core.context import get_default_context

from app.models.edges import IS_MEMBER_OF
from app.services import native_voice
from app.services import working_memory as memory
from app.services.chat_threads import append_message, create_thread
from tests.fixtures.workspaces import make_org_workspace
from tests.native_harness.wp_03.test_chat_turn_worker_postgres import (
    postgres_graph_context,
)
from tests.test_native_voice import Browser, Provider, event, request


@pytest.fixture(autouse=True)
def encryption(monkeypatch):
    monkeypatch.setenv(
        "INTEGRAL_CREDENTIAL_ENC_KEY",
        base64.b64encode(secrets.token_bytes(32)).decode(),
    )


async def _fixture():
    from app.services.app_graph import catalog_workspace, ensure_integral_app_graph

    await ensure_integral_app_graph(include_library=False)
    workspace = await make_org_workspace("Working memory fixture")
    await catalog_workspace(workspace)
    owners = await workspace.nodes(
        edge=[IS_MEMBER_OF], node=["User"], direction="in", limit=2
    )
    scope = memory.MemoryScope(owners[0].id, workspace.id)
    thread = await create_thread(
        user_id=scope.principal,
        workspace_id=scope.workspace,
        provider_id="integral_native",
    )
    return scope, thread


async def _remember(scope, thread, text, *, role="user", days=0):
    message = await append_message(
        thread=thread, role=role, parts=[{"type": "text", "text": text}]
    )
    if days:
        message.created_at = (
            datetime.now(timezone.utc) - timedelta(days=days)
        ).isoformat()
        await message.save()
    await memory.remember_committed_message(
        principal=scope.principal,
        workspace=scope.workspace,
        thread_id=thread.id,
        message_id=message.id,
    )
    return message


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_weeks_old_source_idempotency_correction_deletion_and_scopes(
    postgres_graph_context,
):
    scope, thread = await _fixture()
    before = perf_counter()
    source = await _remember(scope, thread, "The Cedar milestone is Thursday.", days=28)
    write_ms = (perf_counter() - before) * 1000
    index = memory.MemoryIndex(scope)
    rev, pointers = await index.read()
    assert rev == 1 and len(pointers) == 1
    assert pointers[0].message == source.id and pointers[0].thread == thread.id
    raw = await get_default_context().database.get("object", scope.record_id)
    assert "Cedar" not in raw["context"]["payload_ciphertext"]
    await memory.remember_committed_message(
        principal=scope.principal,
        workspace=scope.workspace,
        thread_id=thread.id,
        message_id=source.id,
    )
    assert (await index.read())[0] == rev
    before = perf_counter()
    result = await memory.recall(scope, "Cedar milestone")
    recall_ms = (perf_counter() - before) * 1000
    assert result and result.text == "The Cedar milestone is Thursday."
    assert await memory.validate_recall(scope, result)
    print(
        f"Working memory PostgreSQL: index write {write_ms:.1f} ms; authorized recall {recall_ms:.1f} ms; zero model calls"
    )
    assert not await memory.recall(
        memory.MemoryScope("other-user", scope.workspace), "Cedar milestone"
    )
    assert not await memory.recall(
        memory.MemoryScope(scope.principal, "other-workspace"), "Cedar milestone"
    )
    assert not await memory.recall(
        memory.MemoryScope(scope.principal, scope.workspace, "other-profile"),
        "Cedar milestone",
    )
    other = await create_thread(
        user_id=scope.principal,
        workspace_id=scope.workspace,
        provider_id="integral_native",
    )
    await _remember(scope, other, "The Cedar milestone moved to Friday.")
    assert await memory.recall(scope, "Cedar milestone") is None  # competing statements
    await source.delete()
    assert not await memory.validate_recall(scope, result)
    assert await memory.recall(scope, "Cedar milestone") is None


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_committed_submission_indexes_authorized_caller_not_uncommitted_turn(
    postgres_graph_context,
):
    from app.schemas.agentive.work import ChatTurnSubmissionRequest
    from app.services.chat_turn_submissions import submit_chat_turn

    scope, thread = await _fixture()
    receipt = await submit_chat_turn(
        ChatTurnSubmissionRequest(
            principal_id=scope.principal,
            workspace_id=scope.workspace,
            thread_id=thread.id,
            client_request_id="fixture-cedar",
            parts=[{"type": "text", "text": "My basalt notebook is on the desk."}],
        )
    )
    result = await memory.recall(scope, "basalt notebook")
    assert result is not None and result.pointer.message == receipt.message_id
    # A current recall request is not its own historical evidence.
    from app.services.agent_scope import (
        current_chat_thread_id,
        current_scope_workspace_id,
    )

    capture = memory.MemoryCapture(
        scope.principal, scope.workspace, thread.id, receipt.message_id
    )
    tokens = [
        (memory.active_capture, memory.active_capture.set(capture)),
        (current_chat_thread_id, current_chat_thread_id.set(thread.id)),
        (current_scope_workspace_id, current_scope_workspace_id.set(scope.workspace)),
    ]
    try:
        response = await memory.recall_for_dispatch(
            user_id=scope.principal, query="basalt notebook"
        )
        assert response["statements"] == []
    finally:
        for var, token in reversed(tokens):
            var.reset(token)
    assert (
        await memory.recall_for_dispatch(
            user_id=scope.principal, query="basalt notebook"
        )
    )["coverage"] == "unavailable"

    # The shared catalogue advertises the tool but an authenticated MCP caller
    # outside a native WorkItem must not receive the stored quotation.
    from app.agentive.mcp.server import _call_tool_impl

    external = await _call_tool_impl(
        "integral_recall_prior_conversation",
        {"query": "basalt notebook"},
        principal_id=scope.principal,
        scope=scope.workspace,
    )
    assert isinstance(external, dict) and external["coverage"] == "unavailable"
    assert external["statements"] == []


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_changed_source_and_archive_invalidate_before_readout(
    postgres_graph_context,
):
    scope, thread = await _fixture()
    message = await _remember(scope, thread, "Saffron handoff is Tuesday.")
    result = await memory.recall(scope, "Saffron handoff")
    assert result
    message.parts = [{"type": "text", "text": "Saffron handoff is Monday."}]
    await message.save()
    assert not await memory.validate_recall(scope, result)
    assert not await memory.recall(scope, "Saffron handoff")
    await memory.remember_committed_message(
        principal=scope.principal,
        workspace=scope.workspace,
        thread_id=thread.id,
        message_id=message.id,
    )
    result = await memory.recall(scope, "Saffron handoff")
    assert result and "Monday" in result.text
    thread.archived = True
    await thread.save()
    assert not await memory.validate_recall(scope, result)
    assert not await memory.recall(scope, "Saffron handoff")


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_evidence_capture_only_from_bound_search_and_no_historical_result_replay(
    postgres_graph_context,
):
    from app.services.agent_scope import current_chat_thread_id

    scope, thread = await _fixture()
    capture = memory.MemoryCapture(scope.principal, scope.workspace, thread.id)
    context = SimpleNamespace(
        workspace_id=scope.workspace,
        user_id=scope.principal,
        app_id="n.WorkspaceApp.fixture",
    )
    result = SimpleNamespace(
        entry_id="n.Entry.fixture", source_revision=3, title="Cedar receipt"
    )
    memory.capture_retrieved_evidence(context, [result], query="Cedar milestone")
    assert capture.evidence == {}
    capture_token = memory.active_capture.set(capture)
    thread_token = current_chat_thread_id.set(thread.id)
    try:
        memory.capture_retrieved_evidence(context, [result], query="Cedar milestone")
        memory.capture_retrieved_evidence(context, [result], query="Cedar milestone")
    finally:
        current_chat_thread_id.reset(thread_token)
        memory.active_capture.reset(capture_token)
    assert len(capture.evidence) == 1
    message = await append_message(
        thread=thread,
        role="assistant",
        parts=[{"type": "text", "text": "Cedar milestone was Thursday."}],
    )
    await memory.remember_committed_message(
        principal=scope.principal,
        workspace=scope.workspace,
        thread_id=thread.id,
        message_id=message.id,
        evidence=tuple(capture.evidence.values()),
    )
    _, pointers = await memory.MemoryIndex(scope).read()
    evidence = next(p for p in pointers if p.kind == "evidence")
    assert (
        evidence.entry,
        evidence.entry_revision,
        evidence.app,
        evidence.message,
    ) == (result.entry_id, 3, context.app_id, message.id)
    assert await memory.recall(scope, "Cedar milestone") is None


@pytest.mark.asyncio
async def test_voice_recall_miss_delegates_original_after_one_intent(monkeypatch):
    browser, provider = Browser(), Provider(manual_intent=True)
    work = AsyncMock(return_value="Finished.")
    relay = native_voice.VoiceRelay(
        browser,
        provider,
        native_voice.VoiceScope("caller", "workspace", "", "thread"),
        check=AsyncMock(),
        work=work,
    )
    relay.ready = True
    monkeypatch.setattr(native_voice, "recall", AsyncMock(return_value=None))
    reader = asyncio.create_task(relay._read_provider())
    try:
        question = "What did I say about the Cedar milestone last month?"
        await provider.inbox.put(
            {"type": "response.created", "response": {"id": "turn"}}
        )
        await provider.inbox.put(
            request(
                "tool",
                "turn",
                "",
                name=native_voice.RECALL_MEMORY,
                args={"query": "Cedar milestone", "request": question},
            )
        )
        cue = (await event(provider.outbox))["response"]
        assert cue["metadata"]["integral_intent_ack"] == "1"
        work.assert_not_awaited()
        await provider.inbox.put(
            {
                "type": "response.created",
                "response": {"id": "intent", "metadata": cue["metadata"]},
            }
        )
        await provider.inbox.put(
            {
                "type": "response.output_audio.delta",
                "response_id": "intent",
                "delta": "AAE=",
            }
        )
        assert await event(browser.outbox) == b"\x00\x01"
        await provider.inbox.put(
            {
                "type": "response.done",
                "response": {"id": "intent", "status": "completed"},
            }
        )
        for _ in range(100):
            if work.await_count:
                break
            await asyncio.sleep(0.001)
        work.assert_awaited_once_with(relay.scope, "tool", question)
        assert relay.protocol_counts["handoff_requested"] == 1
    finally:
        reader.cancel()
        tasks = [reader] + [task for task in (relay.pending, relay.live_read) if task]
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_member_revocation_withholds_memory_even_for_owned_thread(
    postgres_graph_context,
):
    from app.models.nodes import User, Workspace
    from app.services.app_graph import catalog_user

    owner, _ = await _fixture()
    workspace = await Workspace.get(owner.workspace)
    member = await User.create(display_name="Memory fixture member")
    await catalog_user(member)
    await member.connect(workspace, edge=IS_MEMBER_OF, role="member")
    scope = memory.MemoryScope(member.id, workspace.id)
    thread = await create_thread(
        user_id=member.id, workspace_id=workspace.id, provider_id="integral_native"
    )
    await _remember(scope, thread, "The Amethyst parcel is ready.")
    readout = await memory.recall(scope, "Amethyst parcel")
    assert readout
    edges = await get_default_context().find_edges_between(
        member.id, workspace.id, edge_class=IS_MEMBER_OF
    )
    assert len(edges) == 1
    await edges[0].delete()
    assert await memory.recall(scope, "Amethyst parcel") is None
    assert not await memory.validate_recall(scope, readout)


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
@pytest.mark.parametrize(
    "stale_match", [False, True], ids=["empty-index", "archived-match"]
)
async def test_legacy_bounded_resident_recovery_populates_index(
    postgres_graph_context, stale_match
):
    from app.services.agent_scope import (
        current_chat_thread_id,
        current_scope_workspace_id,
    )

    scope, source_thread = await _fixture()
    message = await append_message(
        thread=source_thread,
        role="user",
        parts=[{"type": "text", "text": "The violet lantern milestone was Thursday."}],
    )
    message.created_at = (datetime.now(timezone.utc) - timedelta(days=21)).isoformat()
    await message.save()
    if stale_match:
        # An ordinary archive intentionally retains the disposable pointer,
        # but the older committed and currently accessible source must not be
        # hidden by it during bounded resident recovery.
        from app.services.chat_threads import archive_thread

        archived = await create_thread(
            user_id=scope.principal,
            workspace_id=scope.workspace,
            provider_id="integral_native",
        )
        await _remember(scope, archived, "The violet lantern milestone was Tuesday.")
        await archive_thread(archived)
    assert await memory.recall(scope, "violet lantern") is None
    current = await create_thread(
        user_id=scope.principal,
        workspace_id=scope.workspace,
        provider_id="integral_native",
    )
    capture = memory.MemoryCapture(scope.principal, scope.workspace, current.id)
    tokens = [
        (memory.active_capture, memory.active_capture.set(capture)),
        (current_chat_thread_id, current_chat_thread_id.set(current.id)),
        (current_scope_workspace_id, current_scope_workspace_id.set(scope.workspace)),
    ]
    try:
        response = await memory.recall_for_dispatch(
            user_id=scope.principal, query="violet lantern"
        )
        assert response["coverage"] == "bounded_historical"
        assert response["statements"] == [
            {
                "date": message.created_at,
                "text": "The violet lantern milestone was Thursday.",
            }
        ]
    finally:
        for var, token in reversed(tokens):
            var.reset(token)
    _, pointers = await memory.MemoryIndex(scope).read()
    assert any(p.message == message.id for p in pointers)
    if not stale_match:
        recalled = await memory.recall(scope, "violet lantern")
        assert recalled and recalled.pointer.message == message.id


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_concurrent_projection_is_bounded_and_has_no_new_indexes(
    postgres_graph_context,
):
    scope, thread = await _fixture()
    database = get_default_context().database
    import asyncpg

    from app.services.storage_indexes.inspection import inventory, snapshot

    conn = await asyncpg.connect(database.dsn)
    try:
        before = snapshot(await inventory(conn, "public"))
    finally:
        await conn.close()
    pointers = [
        memory.MemoryPointer(
            thread=thread.id,
            message=f"n.ChatMessage.fixture{i}",
            kind="caller",
            revision="a" * 64,
            occurred_at=f"{i:04d}",
            terms=["fixture"],
        )
        for i in range(memory.MAX_POINTERS + 8)
    ]
    index = memory.MemoryIndex(scope)
    await asyncio.gather(index.merge(pointers[:130]), index.merge(pointers[130:]))
    _, saved = await index.read()
    assert len(saved) == memory.MAX_POINTERS
    assert len({p.identity for p in saved}) == memory.MAX_POINTERS
    assert saved[0].message == pointers[-1].message
    conn = await asyncpg.connect(database.dsn)
    try:
        after = snapshot(await inventory(conn, "public"))
    finally:
        await conn.close()
    assert after == before
    print(f"Physical index inventory unchanged: {len(before)} definitions")


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_bounded_source_index_latency_vs_authorized_reference_scan(
    postgres_graph_context,
):
    """Measure the local lookup, not a simulated model latency or billing cost."""
    from statistics import median

    from app.services.chat_history_authority import chat_history_workspace
    from app.services.chat_threads import list_messages

    scope, first = await _fixture()
    threads = [first]
    for i in range(5):
        threads.append(
            await create_thread(
                user_id=scope.principal,
                workspace_id=scope.workspace,
                provider_id="integral_native",
            )
        )
    source = await _remember(
        scope, threads[0], "The distinctive obsidian relay is ready.", days=21
    )
    for t in threads:
        for i in range(8):
            await append_message(
                thread=t,
                role="user",
                parts=[{"type": "text", "text": f"Unrelated fixture note {i}."}],
            )
    indexed_ms, scan_ms = [], []
    for _ in range(5):
        start = perf_counter()
        matched = await memory.recall(scope, "obsidian relay")
        indexed_ms.append((perf_counter() - start) * 1000)
        assert matched and matched.pointer.message == source.id
        start = perf_counter()
        hits = []
        for t in threads:
            assert (
                await chat_history_workspace(scope.principal, t.id) == scope.workspace
            )
            hits.extend(
                m
                for m in await list_messages(t)
                if "obsidian relay" in memory._message_text(m)
            )
        scan_ms.append((perf_counter() - start) * 1000)
        assert [m.id for m in hits] == [source.id]
    print(
        f"49-message / 6-thread PostgreSQL fixture: median index {median(indexed_ms):.1f} ms, reference scan {median(scan_ms):.1f} ms; no model or encoder calls"
    )


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_verified_evidence_locator_rechecks_record_revision_and_declared_app_boundary(
    postgres_graph_context,
):
    from app.services.agent_scope import (
        current_chat_thread_id,
        current_scope_workspace_id,
    )
    from tests.test_resource_location import graph

    user, workspace, app, _, entry = await graph()
    scope = memory.MemoryScope(user.id, workspace.id)
    thread = await create_thread(
        user_id=scope.principal,
        workspace_id=scope.workspace,
        provider_id="integral_native",
    )
    message = await append_message(
        thread=thread,
        role="assistant",
        parts=[{"type": "text", "text": "Previous fixture results."}],
    )
    entries = [(entry, app)]
    evidence = tuple(
        memory.RetrievedEvidence(
            e.id, app.id, e.record_revision, ("fixture", "receipt")
        )
        for e, app in entries
    )
    await memory.remember_committed_message(
        principal=scope.principal,
        workspace=scope.workspace,
        thread_id=thread.id,
        message_id=message.id,
        evidence=evidence,
    )
    capture = memory.MemoryCapture(scope.principal, scope.workspace, thread.id)
    tokens = [
        (memory.active_capture, memory.active_capture.set(capture)),
        (current_chat_thread_id, current_chat_thread_id.set(thread.id)),
        (current_scope_workspace_id, current_scope_workspace_id.set(scope.workspace)),
    ]
    try:
        response = await memory.recall_for_dispatch(
            user_id=scope.principal, query="fixture receipt"
        )
        assert [
            item["entry_id"] for item in response["verified_resource_locators"]
        ] == [entry.id]
        assert response["requires_current_lookup"] is True
        app.installed_package_slug = "fixture-declared-only"
        await app.save()
        response = await memory.recall_for_dispatch(
            user_id=scope.principal, query="fixture receipt"
        )
        assert response["verified_resource_locators"] == []
        app.installed_package_slug = ""
        await app.save()
        entry.record_revision += 1
        await entry.save()
        response = await memory.recall_for_dispatch(
            user_id=scope.principal, query="fixture receipt"
        )
        assert response["verified_resource_locators"] == []
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_delete_thread_messages_prunes_projection_without_losing_other_threads(
    postgres_graph_context,
):
    from app.services.chat_threads import delete_thread_messages

    scope, thread = await _fixture()
    other = await create_thread(
        user_id=scope.principal,
        workspace_id=scope.workspace,
        provider_id="integral_native",
    )
    await _remember(scope, thread, "A ruby notebook was delivered.")
    await _remember(scope, other, "An onyx compass was delivered.")
    assert await delete_thread_messages(thread) == 1
    _, pointers = await memory.MemoryIndex(scope).read()
    assert all(p.thread != thread.id for p in pointers)
    assert await memory.recall(scope, "ruby notebook") is None
    assert await memory.recall(scope, "onyx compass") is not None


@pytest.mark.parametrize(
    "query,terms,expected",
    [
        ("violent lantern milestone", ["violet", "lantern", "milestone"], True),
        ("saffran handoff schedule", ["saffron", "handoff", "schedule"], True),
        ("violent lantern", ["violet", "lantern", "milestone"], False),
        ("violent lantern schedule", ["violet", "lantern", "milestone"], False),
        ("obsidian relay", ["obsidian", "relay"], True),
    ],
)
def test_bounded_lexical_typo_tolerance(query, terms, expected):
    assert memory._matches(set(memory._terms(query)), terms) is expected


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.contract
async def test_native_chat_worker_recalls_across_separate_conversations(
    authenticated_client, monkeypatch
):
    """Exercise authenticated HTTP chat, durable worker and real native broker.

    Model selection/output and background worker timing are controlled; no
    external provider or demo workspace is involved. The scripted model verifies
    the evidence the broker supplies, not a real provider's retrieval judgment.
    """
    import json

    from pydantic_ai.messages import ToolReturnPart, UserPromptPart
    from pydantic_ai.models.function import DeltaToolCall, FunctionModel

    from app.agentive.services.work_worker import process_one_due_item
    from app.agentive.work_models import WorkItem
    from app.api import ai_chat
    from app.models.edges import CONTAINS
    from app.models.nodes import ChatThread
    from app.services import chat_providers
    from app.services.chat_providers import ChatBackendRegistry
    from app.services.chat_providers.pydantic_ai_provider import PydanticAIProvider

    workspace_response = await authenticated_client.post(
        "/api/workspaces", json={"name": "Historical memory fixture"}
    )
    assert workspace_response.status_code == 200, workspace_response.text
    workspace_id = workspace_response.json()["workspace"]["id"]
    scope_response = await authenticated_client.put(
        "/api/users/me/scope", json={"workspace_id": workspace_id}
    )
    assert scope_response.status_code == 200, scope_response.text
    headers = {"X-Integral-Scope": f"ws:{workspace_id}"}
    provider = PydanticAIProvider()
    registry = ChatBackendRegistry()
    registry.register(provider)
    monkeypatch.setattr(chat_providers, "get_registry", lambda: registry)
    monkeypatch.setattr(ai_chat, "get_registry", lambda: registry)
    monkeypatch.setattr(ai_chat.settings, "INTEGRAL_NATIVE_DURABLE_CHAT_ENABLED", True)
    observed = []
    queries = iter(
        [
            "opal convoy",
            "opal convoy",
            "opal convoy",
            "cedar rollout",
            "opal convoy",
            "cedar rollout",
        ]
    )

    async def respond_light(messages, info):
        assert "request_operational_context" in {t.name for t in info.output_tools}
        assert "another native conversation" in str(
            messages
        ) or "another native conversation" in str(info)
        latest = [
            part.content
            for message in messages
            for part in message.parts
            if isinstance(part, UserPromptPart)
        ][-1]
        if "?" not in str(latest):
            yield {
                0: DeltaToolCall(
                    name="answer_conversation",
                    json_args=json.dumps(
                        {"text": "Noted.", "category": "supplied_text"}
                    ),
                    tool_call_id="answer",
                )
            }
        else:
            yield {
                0: DeltaToolCall(
                    name="request_operational_context",
                    json_args="{}",
                    tool_call_id="route",
                )
            }

    async def respond_heavy(messages, info):
        results = [
            part.content
            for message in messages
            for part in message.parts
            if isinstance(part, ToolReturnPart)
            and part.tool_name == "integral_recall_prior_conversation"
        ]
        if results:
            result = results[-1]
            observed.append(result)
            if len(results) == 1 and any(
                "Cedar rollout" in item["text"] for item in result["statements"]
            ):
                # The first lookup resolved the project and the named bridge to
                # the commitment, but contains no deadline. Resolve it separately.
                assert all(
                    "Thursday" not in item["text"] for item in result["statements"]
                )
                yield {
                    0: DeltaToolCall(
                        name="integral_recall_prior_conversation",
                        json_args=json.dumps({"query": "customs checklist"}),
                        tool_call_id="recall-commitment",
                    )
                }
            elif len(results) == 2:
                # Only the actual canonical tool outputs supply these facts.
                assert any(
                    "Mira Sol owns the Cedar rollout" in item["text"]
                    for item in results[0]["statements"]
                )
                assert any("Thursday" in item["text"] for item in result["statements"])
                assert any("Friday" in item["text"] for item in result["statements"])
                assert result["ambiguous"] and result["requires_current_lookup"]
                yield (
                    "You said Mira Sol owns the Cedar rollout and its customs "
                    "checklist. You first said Thursday, then moved it to Friday. "
                    "Those are historical statements, not verified current status."
                )
            else:
                yield (
                    "Historical quotations received."
                    if result["statements"]
                    else "No matching historical quotations."
                )
        else:
            assert "integral_recall_prior_conversation" in {
                t.name for t in info.function_tools
            }
            yield {
                0: DeltaToolCall(
                    name="integral_recall_prior_conversation",
                    json_args=json.dumps({"query": next(queries)}),
                    tool_call_id="recall",
                )
            }

    async def model(*args, model_role="heavy", **kwargs):
        if model_role == "light":
            return FunctionModel(stream_function=respond_light)
        return FunctionModel(stream_function=respond_heavy)

    monkeypatch.setattr(provider, "_build_turn_model", model)

    # The real HTTP path commits the user's message and WorkItem, then opens
    # the ordinary durable stream. Drive the standard worker in place of a
    # background daemon to keep this scoped fixture deterministic.
    stream = ai_chat.stream_chat_turn_events

    async def drain_then_stream(request, thread_id, work_item_id, after_sequence=0):
        item = await WorkItem.get(f"o.WorkItem.{work_item_id}")
        scope = memory.MemoryScope(item.principal_id, item.workspace_id)
        _, pointers = await memory.MemoryIndex(scope).read()
        assert any(
            p.message == item.input_payload["accepted_message_id"] for p in pointers
        )
        finished = await process_one_due_item(
            work_item_id=work_item_id, worker_id="memory-fixture", lease_seconds=120
        )
        assert finished is not None and finished.status == "succeeded", (
            getattr(finished, "failure", None),
            getattr(finished, "status", None),
        )
        return await stream(request, thread_id, work_item_id, after_sequence)

    monkeypatch.setattr(ai_chat, "stream_chat_turn_events", drain_then_stream)

    async def submit(thread, text, request_id):
        response = await authenticated_client.post(
            f"/api/chat/threads/{thread.id}/messages",
            headers=headers,
            json={"text": text, "client_request_id": request_id},
        )
        assert response.status_code == 200, response.text
        assert response.headers["X-Integral-Work-Item"]
        assert response.headers["X-Integral-Accepted-Message"]
        assert "event: turn-accepted" in response.text
        assert "event: turn-settled" in response.text

    async def new_thread():
        response = await authenticated_client.post(
            "/api/chat/threads",
            headers=headers,
            json={"provider_id": "integral_native", "agent_id": "integral_core"},
        )
        assert response.status_code == 200, response.text
        thread = await ChatThread.get(response.json()["id"])
        assert thread is not None
        return thread

    thread = await new_thread()
    # First query in an empty scope cannot recall itself.
    await submit(thread, "What did I say about the opal convoy?", "empty")
    assert observed[-1]["statements"] == []
    # The ordinary accepted submission commits the caller's statement and the
    # index even before asynchronous assistant processing.
    earlier = await new_thread()
    await submit(earlier, "The opal convoy is due on Tuesday.", "original")
    await submit(
        await new_thread(), "What did I say about the opal convoy?", "populated"
    )
    assert any("Tuesday" in item["text"] for item in observed[-1]["statements"])
    # A later independently submitted correction is available without rebuilding.
    await submit(await new_thread(), "The opal convoy moved to Friday.", "correction")
    await submit(await new_thread(), "What did I say about the opal convoy?", "updated")
    assert any("Friday" in item["text"] for item in observed[-1]["statements"])
    assert observed[-1]["requires_current_lookup"] is True

    # Independently introduced project ownership, related deliverable and
    # correction: no single source contains all of the requested facts.
    for i, fact in enumerate(
        [
            "Mira Sol owns the Cedar rollout and its customs checklist.",
            "The customs checklist was promised for Thursday.",
            "The customs checklist moved to Friday; Thursday no longer applies.",
        ]
    ):
        await submit(await new_thread(), fact, f"relationship-{i}")
    relation_thread = await new_thread()
    await submit(
        relation_thread,
        "From our prior conversations, who owns the Cedar rollout, and when did I say its deliverable was due?",
        "relation-query",
    )
    assert len(observed) == 5
    messages = await relation_thread.nodes(
        edge=[CONTAINS], node=["ChatMessage"], direction="out", limit=10
    )
    (answer,) = [m for m in messages if m.role == "assistant"]
    text = memory._message_text(answer)
    assert "Mira Sol" in text and "Thursday" in text and "Friday" in text
    assert "not verified current status" in text

    # Archive via the ordinary authenticated route, not by editing projection
    # storage. The stale locator no longer produces its Tuesday quotation.
    archived = await authenticated_client.delete(
        f"/api/chat/threads/{earlier.id}", headers=headers
    )
    assert archived.status_code == 200, archived.text
    await submit(
        await new_thread(), "What did I say about the opal convoy?", "after-archive"
    )
    assert all("Tuesday" not in item["text"] for item in observed[-1]["statements"])
    assert any("Friday" in item["text"] for item in observed[-1]["statements"])

    # Same authenticated person in a distinct empty workspace should not
    # inherit the earlier workspace's private conversation memory.
    foreign = await authenticated_client.post(
        "/api/workspaces", json={"name": "Separate memory fixture"}
    )
    assert foreign.status_code == 200, foreign.text
    foreign_id = foreign.json()["workspace"]["id"]
    selected = await authenticated_client.put(
        "/api/users/me/scope", json={"workspace_id": foreign_id}
    )
    assert selected.status_code == 200, selected.text
    headers["X-Integral-Scope"] = f"ws:{foreign_id}"
    await submit(
        await new_thread(), "What did I say about the Cedar rollout?", "other-workspace"
    )
    assert observed[-1]["statements"] == []
