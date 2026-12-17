"""Managed staff turn provenance through real profile publication and native routing.

The model returns synthetic text; no capability handler, approval or CRM write
is added, no public channel is enabled and no identity is borrowed.
"""

import pytest
from pydantic_ai.models.test import TestModel

from app.agentive.services import profile_management
from app.agentive.services.execution_runs import AgentRun, finish_run, start_run
from app.api.errors import InsufficientPermissionsError
from app.models.edges import IS_MEMBER_OF
from app.models.nodes import ChatThread, Workspace
from app.services.chat_providers.base import ChatTurnContext
from app.services.chat_providers.pydantic_ai_provider import PydanticAIProvider
from app.services.chat_threads import append_message

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]
ROOT = "/api/workspace/agent-profiles"


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


async def publish_staff(client, headers, name):
    settings = ok(await client.get(ROOT, headers=headers))
    draft = {**settings["profiles"]["staff"]["draft"], "name": name, "tools": []}
    saved = ok(
        await client.put(
            ROOT + "/draft",
            headers=headers,
            json={
                "key": "staff",
                "expected_revision": settings["revision"],
                "draft": draft,
            },
        )
    )
    return ok(
        await client.post(
            ROOT + "/publish",
            headers=headers,
            json={
                "key": "staff",
                "expected_revision": saved["revision"],
                "offer_in_workspace_chat": True,
            },
        )
    )


async def accepted_turn(client, user, workspace, headers):
    result = ok(
        await client.post(
            "/api/chat/threads",
            headers=headers,
            json={"provider_id": "integral_native", "agent_profile_key": "staff"},
        )
    )
    thread = await ChatThread.get(result["id"])
    from app.services.permissions import get_user_node

    assert (await get_user_node(thread.user_id)).id == user.id
    assert thread.workspace_id == workspace
    message = await append_message(
        thread=thread,
        role="user",
        parts=[{"type": "text", "text": "Please review my synthetic quote draft."}],
    )
    run = await start_run(
        thread_id=thread.id,
        user_id=thread.user_id,
        workspace_id=workspace,
        provider_id="integral_native",
        origin="http",
        metadata={"chat_message_id": message.id},
    )
    return (
        ChatTurnContext(
            user_id=thread.user_id,
            user_email="synthetic@example.test",
            workspace_id=workspace,
            thread_id=thread.id,
            session_id=None,
            text="Please review my synthetic quote draft.",
            extra_data={"run_id": run.run_id},
        ),
        thread,
        run,
        message,
    )


@pytest.fixture
def provider(monkeypatch):
    calls = []

    async def model(*args, **kwargs):
        calls.append(1)
        return TestModel(custom_output_text="Draft review only; no record filed.")

    native = PydanticAIProvider()
    monkeypatch.setattr(native, "_build_turn_model", model)
    return native, calls


async def test_named_staff_turn_records_actual_actor_requester_and_revision(
    authenticated_client, test_user, second_user, second_user_client, provider
):
    native, calls = provider
    workspace = ok(
        await authenticated_client.post(
            "/api/workspaces", json={"name": "Synthetic quote review"}
        )
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    ws = await Workspace.get(workspace)
    await second_user.connect(ws, edge=IS_MEMBER_OF, role="member")
    published = await publish_staff(authenticated_client, headers, "Synthetic Tris")
    config = await profile_management.record(workspace)
    actor = config.profiles["staff"]["service_principal_id"]
    rev = str(published["profiles"]["staff"]["published"]["version"])
    assert actor not in {test_user.id, second_user.id}
    for client, user in (
        (authenticated_client, test_user),
        (second_user_client, second_user),
    ):
        ctx, thread, run, message = await accepted_turn(
            client, user, workspace, headers
        )
        result = await native._prepare_current(ctx)
        assert result.text == "Draft review only; no record filed."
        stored = await AgentRun.find_one({"run_id": run.run_id})
        expected = {
            "version": "named-staff-run-v1",
            "profile_key": "staff",
            "published_revision": rev,
            "actor_id": actor,
            "requester_id": thread.user_id,
            "workspace_id": workspace,
            "thread_id": thread.id,
            "request_message_id": message.id,
            "connection_id": "native-chat",
            "connection_scope_key": result.scope.connection_scope_key,
        }
        assert stored.named_profile_attribution == expected
        assert stored.metadata["chat_message_id"] == message.id
        # Ordinary completion preserves private attribution.
        await finish_run(run.run_id, status="succeeded")
        final = await AgentRun.find_one({"run_id": run.run_id})
        assert final.named_profile_attribution == expected
    assert len(calls) == 2
    assert (await profile_management.record(workspace)).public_web_chat == {}


async def test_named_staff_turn_requires_current_publication_on_retry(
    authenticated_client, test_user, provider
):
    native, calls = provider
    workspace = ok(
        await authenticated_client.post(
            "/api/workspaces", json={"name": "Synthetic profile revision"}
        )
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    await publish_staff(authenticated_client, headers, "Synthetic Tris revision A")
    ctx, _, run, _ = await accepted_turn(
        authenticated_client, test_user, workspace, headers
    )
    await native._prepare_current(ctx)
    first = (await AgentRun.find_one({"run_id": run.run_id})).named_profile_attribution
    # Re-processing the exact still-running turn preserves attribution.
    await native._prepare_current(ctx)
    same = (await AgentRun.find_one({"run_id": run.run_id})).named_profile_attribution
    assert same == first
    assert len(calls) == 2
    await publish_staff(authenticated_client, headers, "Synthetic Tris revision B")
    with pytest.raises(InsufficientPermissionsError, match="profile is unavailable"):
        await native._prepare_current(ctx)
    assert (
        await AgentRun.find_one({"run_id": run.run_id})
    ).named_profile_attribution == first
    assert len(calls) == 2
    new_ctx, _, new_run, _ = await accepted_turn(
        authenticated_client, test_user, workspace, headers
    )
    await native._prepare_current(new_ctx)
    updated = (
        await AgentRun.find_one({"run_id": new_run.run_id})
    ).named_profile_attribution
    assert updated["actor_id"] == first["actor_id"]
    assert updated["published_revision"] != first["published_revision"]
    assert updated["request_message_id"] != first["request_message_id"]
    assert len(calls) == 3


async def test_removed_staff_profile_does_not_admit_turn(
    authenticated_client, test_user, provider
):
    native, calls = provider
    workspace = ok(
        await authenticated_client.post(
            "/api/workspaces", json={"name": "Synthetic staff availability"}
        )
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    published = await publish_staff(authenticated_client, headers, "Synthetic Tris")
    ctx, _, run, _ = await accepted_turn(
        authenticated_client, test_user, workspace, headers
    )
    ok(
        await authenticated_client.put(
            ROOT + "/native-chat",
            headers=headers,
            json={"expected_revision": published["revision"], "profiles": []},
        )
    )
    with pytest.raises(InsufficientPermissionsError, match="profile is unavailable"):
        await native._prepare_current(ctx)
    stored = await AgentRun.find_one({"run_id": run.run_id})
    assert stored.named_profile_attribution == {}
    assert calls == []
