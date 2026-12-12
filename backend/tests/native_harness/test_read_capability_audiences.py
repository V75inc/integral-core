"""Synthetic trusted host: shared audience/grant policy and harmless native reads.

No installed App/visitor route, App dispatcher, customer records, or live
model is used. The existing hosted public tool-free gate stays closed.
"""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness.step_persistence import InMemoryStepStore

from app.agentive.harness.connection_profile import NativeConnectionProfile
from app.agentive.harness.contracts import HarnessExecutionScope
from app.agentive.harness.runtime import build_native_runtime
from app.agentive.services.connection_profiles import (
    ConnectionGrant,
    ConnectionProfile,
    ConnectionProfileExecutor,
    ProfileDenied,
)
from app.services.capability_audiences import (
    CapabilityAudienceError,
    ReadCapabilityAudienceIndex,
)


def _read(audience=None):
    return {
        "kind": "read",
        **({"audience": audience} if audience is not None else {}),
        "description": "Return fixed synthetic catalogue information.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    }


def _skill(audience, required, skills=()):
    return {
        "kind": "declarative",
        "audience": audience,
        "required_operations": list(required),
        "required_skills": list(skills),
        "description": "Return fixed synthetic catalogue instructions.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    }


OPERATIONS = {
    "public_faq": _read("public"),
    "hybrid_item": _read("hybrid"),
    "internal_note": _read("internal"),
    "legacy_note": _read(),
    "ungranted_faq": _read("public"),
    "unselected_faq": _read("public"),
}
SKILLS = {
    "public_help": _skill("public", ["public_faq"]),
    "hybrid_help": _skill("hybrid", ["hybrid_item"]),
    "public_followup": _skill("public", [], ["public_help"]),
    "ungranted_dependency": _skill("public", ["ungranted_faq"]),
    "unselected_dependency": _skill("public", ["unselected_faq"]),
    "internal_help": _skill("internal", ["internal_note"]),
}
PUBLIC = {"public_faq", "hybrid_item", "public_help", "hybrid_help", "public_followup"}
STAFF = {"hybrid_item", "internal_note", "legacy_note", "hybrid_help", "internal_help"}


def _host(audience):
    index = ReadCapabilityAudienceIndex(OPERATIONS, SKILLS)
    allowed = set(index.keys) - {"ungranted_faq"}
    grant = [
        ConnectionGrant(
            "synthetic-line",
            "synthetic-requester",
            "synthetic-workspace",
            "fixture",
            audience,
            verified_staff=audience == "staff",
            service_principal_id="synthetic-profile-actor",
        )
    ]

    async def resolve(*args):
        return grant[0]

    async def authorize(current, key):
        return current == grant[0] and key in allowed

    handlers = {
        key: AsyncMock(return_value={"text": f"Synthetic fixed information: {key}"})
        for key in index.keys
    }
    executor = ConnectionProfileExecutor(
        (ConnectionProfile("fixture", audience, index.keys - {"unselected_faq"}),),
        resolve,
        authorize,
        handlers,
        read_capabilities=index,
    )
    return executor, grant, allowed, handlers


@pytest.mark.asyncio
@pytest.mark.parametrize("audience,expected", [("public", PUBLIC), ("staff", STAFF)])
async def test_picker_search_and_native_harness_share_exact_typed_eligibility(
    audience, expected
):
    executor, grant, _, handlers = _host(audience)
    current = grant[0]
    binding = await NativeConnectionProfile.open(
        executor, current.connection_id, current.principal_id
    )
    picker = await executor.selectable_read_capabilities(
        current.connection_id, current.principal_id, binding.session
    )
    assert set(picker) == expected | (
        {"unselected_faq", "unselected_dependency"} if audience == "public" else set()
    )
    assert set(binding.declarations) == expected
    assert (
        set(
            await executor.search_read_capabilities(
                current.connection_id, current.principal_id, binding.session, ""
            )
        )
        == expected
    )

    scope = binding.bind_scope(
        HarnessExecutionScope(
            tenant_id=current.workspace_id,
            workspace_id=current.workspace_id,
            principal_id=current.principal_id,
            thread_id="synthetic-thread",
            session_id="synthetic-session",
            run_id="synthetic-run",
            permission_revision="1",
            capability_version="1",
        )
    )
    model = TestModel()
    agent, _ = build_native_runtime(
        model=model,
        instructions="Use the offered synthetic reads.",
        tools=[],
        scope=scope,
        agent_name="synthetic-read-profile",
        step_store_backend=InMemoryStepStore(),
        connection_profile=binding,
    )
    await agent.run(
        "Read the synthetic catalogue.", conversation_id="synthetic-session"
    )
    invoked = {key for key, handler in handlers.items() if handler.await_count}
    assert invoked == expected
    assert {
        tool.name for tool in model.last_model_request_parameters.function_tools
    } == expected

    # Normal policy assertions, no handler attempts outside its own test host.
    for withheld in set(handlers) - expected:
        with pytest.raises(ProfileDenied):
            await executor.authorize_operation(
                current.connection_id, current.principal_id, binding.session, withheld
            )
        handlers[withheld].assert_not_called()


@pytest.mark.asyncio
async def test_missing_and_withdrawn_dependency_removes_skill_from_every_projection():
    executor, grant, allowed, handlers = _host("public")
    current = grant[0]
    binding = await NativeConnectionProfile.open(
        executor, current.connection_id, current.principal_id
    )
    assert "public_followup" in binding.declarations
    allowed.remove("public_faq")
    expected = PUBLIC - {"public_faq", "public_help", "public_followup"}
    assert (
        set(
            await executor.current_read_declarations(
                current.connection_id, current.principal_id, binding.session
            )
        )
        == expected
    )
    assert (
        set(
            await executor.search_read_capabilities(
                current.connection_id, current.principal_id, binding.session, ""
            )
        )
        == expected
    )
    picker = await executor.selectable_read_capabilities(
        current.connection_id, current.principal_id, binding.session
    )
    assert set(picker) == expected | {"unselected_faq", "unselected_dependency"}
    for removed in ("public_faq", "public_help", "public_followup"):
        with pytest.raises(ProfileDenied):
            await binding.authorize(removed)
        handlers[removed].assert_not_called()
    # Connection withdrawal invalidates the current scope, not just one tool.
    grant[0] = replace(current, enabled=False)
    with pytest.raises(ProfileDenied):
        await binding.current()


def test_indeterminate_or_internal_required_public_skill_rejected():
    with pytest.raises(CapabilityAudienceError):
        ReadCapabilityAudienceIndex(
            OPERATIONS, {"mixed": _skill("public", ["internal_note"])}
        )
    invalid = _skill("hybrid", [])
    invalid.pop("required_skills")
    with pytest.raises(CapabilityAudienceError):
        ReadCapabilityAudienceIndex(OPERATIONS, {"unknown": invalid})
    with pytest.raises(CapabilityAudienceError):
        ReadCapabilityAudienceIndex(
            {"write": {**_read("public"), "kind": "execute"}}, {}
        )


@pytest.mark.asyncio
async def test_no_grant_default_is_empty_in_typed_public_profile():
    executor, grant, approved, handlers = _host("public")
    approved.clear()
    current = grant[0]
    binding = await NativeConnectionProfile.open(
        executor, current.connection_id, current.principal_id
    )
    assert binding.declarations == {}
    assert (
        await executor.selectable_read_capabilities(
            current.connection_id, current.principal_id, binding.session
        )
        == {}
    )
    assert (
        await executor.search_read_capabilities(
            current.connection_id, current.principal_id, binding.session, ""
        )
        == []
    )
    with pytest.raises(ProfileDenied):
        await binding.authorize("public_faq")
    assert not any(handler.await_count for handler in handlers.values())
