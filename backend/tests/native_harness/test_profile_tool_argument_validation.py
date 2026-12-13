"""Malformed model inputs recover before effects, for unrelated App schemas."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic_ai import Agent
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelResponse, RetryPromptPart, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from app.agentive.services import profile_tools
from app.api.errors import InsufficientPermissionsError
from app.services.hooks.errors import ToolValidationFailedError
from app.services.profile_operation_runtime import ProfileInvocation

EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}
FLAG = {
    "type": "object",
    "properties": {"enabled": {"type": "boolean"}},
    "required": ["enabled"],
    "additionalProperties": False,
}


def setup(monkeypatch, schema):
    """Build one schema-bound tool with observable dispatch and authority."""
    invocation = ProfileInvocation("ws", "profile", 1, "app", "operation", ())
    grant = SimpleNamespace(policy_id="current-policy")
    current = AsyncMock(return_value=grant)
    effect = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(profile_tools, "current_profile_grant", current)
    monkeypatch.setattr(profile_tools, "invoke_profile_operation", effect)
    tools = profile_tools.build_profile_operation_tools(
        {
            "app_fixture": (
                invocation,
                grant,
                {"description": "Fixture", "input_schema": schema},
            )
        },
        AsyncMock(return_value=True),
        event_id="event",
    )
    return tools, effect, current


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "schema,bad,valid",
    [
        (EMPTY, {"input": {"injected": "do not repeat this data"}}, {}),
        (FLAG, {"enabled": "yes"}, {"enabled": True}),
    ],
)
async def test_framework_corrects_arguments_before_any_invocation(
    monkeypatch, schema, bad, valid
):
    """Invalid inputs never dispatch; one valid correction may execute."""
    tools, effect, _ = setup(monkeypatch, schema)
    turns = 0

    def model(messages, info):
        nonlocal turns
        turns += 1
        if turns == 1:
            return ModelResponse(parts=[ToolCallPart("app_fixture", bad)])
        if turns == 2:
            effect.assert_not_awaited()
            retries = [
                p for m in messages for p in m.parts if isinstance(p, RetryPromptPart)
            ]
            assert len(retries) == 1 and "disclosed JSON schema" in retries[0].content
            assert "do not repeat this data" not in retries[0].content
            return ModelResponse(parts=[ToolCallPart("app_fixture", valid)])
        return ModelResponse(parts=[TextPart("Completed")])

    result = await Agent(FunctionModel(model), tools=tools, retries=0).run("Execute")
    assert result.output == "Completed" and turns == 3
    effect.assert_awaited_once()
    assert effect.await_args.args[1] == valid
    assert effect.await_args.args[0].event_id == "event"


@pytest.mark.asyncio
async def test_repeated_bad_inputs_are_bounded_without_effect(monkeypatch):
    """A model cannot turn repeated invalid arguments into execution."""
    tools, effect, _ = setup(monkeypatch, EMPTY)
    model = FunctionModel(
        lambda *_: ModelResponse(parts=[ToolCallPart("app_fixture", {"extra": True})])
    )
    with pytest.raises(UnexpectedModelBehavior):
        await Agent(model, tools=tools, retries=0).run("Execute")
    effect.assert_not_awaited()


@pytest.mark.asyncio
async def test_revocation_between_correction_attempts_denies_execution(monkeypatch):
    """A correction does not retain authority from an earlier preparation."""
    tools, effect, current = setup(monkeypatch, EMPTY)
    turns = 0

    def model(messages, info):
        nonlocal turns
        turns += 1
        if turns == 1:
            current.side_effect = InsufficientPermissionsError("Revoked")
            return ModelResponse(parts=[ToolCallPart("app_fixture", {"extra": True})])
        return ModelResponse(parts=[ToolCallPart("app_fixture", {})])

    with pytest.raises(InsufficientPermissionsError):
        await Agent(FunctionModel(model), tools=tools, retries=0).run("Execute")
    effect.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        InsufficientPermissionsError("Denied"),
        ToolValidationFailedError(message="Output failed"),
    ],
)
async def test_dispatch_failures_are_not_retried_as_invalid_arguments(
    monkeypatch, error
):
    """Only pre-invocation input errors receive an argument correction."""
    tools, effect, _ = setup(monkeypatch, EMPTY)
    effect.side_effect = error
    model = FunctionModel(
        lambda *_: ModelResponse(parts=[ToolCallPart("app_fixture", {})])
    )
    with pytest.raises(type(error)):
        await Agent(model, tools=tools, retries=0).run("Execute")
    effect.assert_awaited_once()
