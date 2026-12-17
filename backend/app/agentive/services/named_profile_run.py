"""Private attribution for a managed named staff profile's admitted chat turn.

This record neither confirms customer intent nor enables an App operation.
Only the native signed-in host, after loading a linked user message and
opening a current published profile, records the actual requester and actor.
"""

from jvspatial.core.context import get_default_context

from app.agentive.harness.connection_profile import NativeConnectionProfile
from app.agentive.harness.contracts import HarnessExecutionScope
from app.agentive.services.connection_profiles import ProfileDenied
from app.agentive.services.execution_runs import AgentRun
from app.models.nodes import ChatThread, is_profile_user_id


async def bind_named_staff_run(
    run: AgentRun,
    thread: ChatThread,
    scope: HarnessExecutionScope,
    binding: NativeConnectionProfile,
) -> None:
    """Stamp a running native turn once, never substitute the human requester.

    The caller supplies the same server-validated objects used by the native
    provider. No endpoint, tool, App SDK or model argument calls this helper.
    A retry of the same admitted turn preserves its original attribution.
    """
    binding.assert_scope(scope)
    grant = await binding.executor.current_grant(
        binding.connection_id, binding.principal_id, binding.session
    )
    profile_key, separator, revision = grant.profile_key.partition(":")
    message_id = str(run.metadata.get("chat_message_id") or "")
    if (
        binding.connection_id != "native-chat"
        or not binding.turn_scoped
        or grant.audience != "staff"
        or not grant.verified_staff
        or not is_profile_user_id(grant.service_principal_id)
        or is_profile_user_id(grant.principal_id)
        or not separator
        or not revision.isdecimal()
        or profile_key != thread.agent_profile_key
        or not message_id
        or run.status != "running"
        or run.origin not in {"http", "chat", "interactive_chat"}
        or run.provider_id != "integral_native"
        or thread.provider_id != run.provider_id
        or run.run_id != scope.run_id
        or thread.id != run.thread_id
        or thread.id != scope.thread_id
        or thread.user_id != run.user_id
        or thread.user_id != grant.principal_id
        or thread.workspace_id != run.workspace_id
        or thread.workspace_id != grant.workspace_id
    ):
        raise ProfileDenied("Named profile turn unavailable")

    attribution = {
        "version": "named-staff-run-v1",
        "profile_key": profile_key,
        "published_revision": revision,
        "actor_id": grant.service_principal_id,
        "requester_id": grant.principal_id,
        "workspace_id": grant.workspace_id,
        "thread_id": thread.id,
        "request_message_id": message_id,
        "connection_id": grant.connection_id,
        "connection_scope_key": scope.connection_scope_key,
    }
    # Do not replace an attribution on retry. A new publication belongs to a
    # new turn, not to a previously admitted run. Use a narrow atomic update
    # so that lifecycle metadata written by another producer is preserved.
    db = get_default_context().database
    updated = await db.find_one_and_update(
        "object",
        {
            "id": run.id,
            "entity": AgentRun._entity_name(),
            "context.status": "running",
            "context.run_id": run.run_id,
            "context.provider_id": run.provider_id,
            "context.thread_id": thread.id,
            "context.user_id": grant.principal_id,
            "context.workspace_id": grant.workspace_id,
            "context.metadata.chat_message_id": message_id,
            "context.named_profile_attribution.version": {"$exists": False},
        },
        {"$set": {"context.named_profile_attribution": attribution}},
    )
    if updated is None:
        existing = await AgentRun.find_one({"run_id": run.run_id})
        if (
            existing is None
            or existing.id != run.id
            or existing.status != "running"
            or existing.thread_id != thread.id
            or existing.user_id != grant.principal_id
            or existing.workspace_id != grant.workspace_id
            or existing.provider_id != run.provider_id
            or existing.metadata.get("chat_message_id") != message_id
            or existing.named_profile_attribution != attribution
        ):
            raise ProfileDenied("Named profile turn unavailable")
    await binding.current()
