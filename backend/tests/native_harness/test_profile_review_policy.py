"""Configurable approval limits on the native typed read host."""

import time
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.agentive.harness.connection_profile import NativeConnectionProfile
from app.agentive.services.connection_profiles import (
    ConnectionGrant,
    ConnectionProfile,
    ConnectionProfileExecutor,
    ProfileDenied,
)
from app.schemas.agentive.profile_review_policy import (
    CapabilityRule,
    ProfileReviewPolicy,
)
from app.services.capability_audiences import ReadCapabilityAudienceIndex

INDEX = ReadCapabilityAudienceIndex(
    {
        "options": {
            "app_id": "a",
            "audience": "hybrid",
            "kind": "read",
            "description": "List the options for this synthetic test.",
            "input_schema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        "notes": {"app_id": "b", "kind": "read"},
        "contact": {"app_id": "b", "audience": "public", "kind": "read"},
    },
    {
        "choose": {
            "app_id": "a",
            "kind": "declarative",
            "audience": "hybrid",
            "required_operations": ["options"],
            "required_skills": [],
        }
    },
)


def policy(audience="public", **changes):
    """Build the current immutable policy for an isolated host."""
    raw = {
        "version": 1,
        "revision": 1,
        "workspace_id": "space",
        "profile_key": "guide",
        "profile_revision": "4",
        "audience": audience,
        "service_principal_id": "service",
        "contract_fingerprint": INDEX.fingerprint,
        "expires_at": int(time.time()) + 3600,
        "rules": tuple(
            CapabilityRule(
                key=k,
                app_id="a" if k in {"options", "choose"} else "b",
                mode="standing",
            )
            for k in sorted(INDEX.keys)
        ),
    }
    return ProfileReviewPolicy.model_validate({**raw, **changes})


def host(config, audience="public"):
    """Bind only a trusted, typed read contract."""
    profile = ConnectionProfile(
        "guide", audience, INDEX.keys, revision="4", require_review_policy=True
    )
    current = [
        ConnectionGrant(
            "line",
            "requester",
            "space",
            "guide",
            audience,
            verified_staff=audience == "staff",
            service_principal_id="service",
            review_policy=config,
        )
    ]
    granted = set(INDEX.keys)

    async def resolve(connection_id, principal_id):
        return current[0]

    async def authorize(grant, key):
        return grant == current[0] and key in granted

    handlers = {k: AsyncMock(return_value={"status": "ok"}) for k in INDEX.keys}
    executor = ConnectionProfileExecutor(
        (profile,), resolve, authorize, handlers, read_capabilities=INDEX
    )
    return executor, current, granted, handlers


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "audience,expected",
    [
        ("public", {"options", "choose", "contact"}),
        ("staff", {"options", "choose", "notes"}),
    ],
)
async def test_profile_policy_intersection_and_live_change(audience, expected):
    """Fresh host authority and policy revision govern the full native session."""
    cfg = policy(audience)
    ex, current, granted, handlers = host(
        ProfileReviewPolicy.model_validate_json(cfg.model_dump_json()), audience
    )
    binding = await NativeConnectionProfile.open(ex, "line", "requester")
    args = ("line", "requester", binding.session)
    assert (
        set(binding.declarations)
        == set(await ex.selectable_read_capabilities(*args))
        == expected
    )
    assert set(await ex.search_read_capabilities(*args, "")) == expected
    assert await ex.execute(*args, "options", {}) == {"status": "ok"}
    granted.remove("options")
    assert set(await ex.current_read_declarations(*args)) == expected - {
        "options",
        "choose",
    }
    with pytest.raises(ProfileDenied):
        await binding.authorize("choose")
    granted.add("options")
    current[0] = replace(
        current[0], review_policy=policy(audience, revision=2, rules=())
    )
    with pytest.raises(ProfileDenied):
        await binding.current()
    new = await NativeConnectionProfile.open(ex, "line", "requester")
    assert not new.declarations
    handlers["options"].assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "changes",
    [
        None,
        {"workspace_id": "elsewhere"},
        {"profile_key": "other"},
        {"profile_revision": "3"},
        {"audience": "staff"},
        {"expires_at": 1},
        {"service_principal_id": "different"},
        {"contract_fingerprint": "b" * 64},
    ],
)
async def test_missing_or_stale_policy_cannot_bind(changes):
    """Require an exact current policy even when the existing host grant is valid."""
    ex, *_ = host(None if changes is None else policy(**changes))
    with pytest.raises(ProfileDenied):
        await NativeConnectionProfile.open(ex, "line", "requester")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode,owner", [("off", "a"), ("review", "a"), ("standing", "b")]
)
async def test_skill_cannot_extend_an_operation(mode, owner):
    """Both rules are required, with the owning installation bound independently."""
    cfg = policy(
        rules=(
            CapabilityRule(app_id="a", key="choose", mode="standing"),
            CapabilityRule(app_id=owner, key="options", mode=mode),
        )
    )
    ex, *_ = host(cfg)
    binding = await NativeConnectionProfile.open(ex, "line", "requester")
    assert not binding.declarations
    with pytest.raises(ProfileDenied):
        await binding.authorize("options")


@pytest.mark.parametrize(
    "mode,invocation,mandatory,reviewer,outcome",
    [
        ("off", "direct", False, True, "blocked"),
        ("standing", "direct", False, False, "no_additional_review"),
        ("standing", "staged", False, False, "blocked"),
        ("standing", "staged", False, True, "review"),
        ("standing", "direct", True, True, "review"),
        ("standing", "direct", True, False, "blocked"),
        ("review", "direct", False, False, "blocked"),
        ("review", "direct", False, True, "review"),
    ],
)
def test_command_review_floor(mode, invocation, mandatory, reviewer, outcome):
    """Independent policy and App review requirements always prevail."""
    cfg = policy(rules=(CapabilityRule(app_id="a", key="save", mode=mode),))
    args = {
        "invocation": invocation,
        "mandatory_review": mandatory,
        "reviewer_available": reviewer,
    }
    assert cfg.review_requirement("a", "save", **args) == outcome
    assert cfg.review_requirement("b", "save", **args) == "blocked"


def test_strict_policy_revision_and_rule_keys():
    """Reject ambiguous declarations before binding the policy to a profile."""
    rule = CapabilityRule(app_id="a", key="options")
    assert rule.mode == "off"
    for invalid in (
        {"version": True},
        {"revision": 0},
        {"rules": (rule, rule)},
        {"extra": "x"},
    ):
        with pytest.raises(ValidationError):
            policy(**invalid)
    with pytest.raises(ValidationError):
        CapabilityRule(app_id="a", key="*", mode="standing")


@pytest.mark.asyncio
async def test_revocation_during_read_withholds_result():
    """A completed read is still subject to result release controls."""
    ex, current, _, handlers = host(policy())
    binding = await NativeConnectionProfile.open(ex, "line", "requester")

    async def withdraw(grant, session, arguments):
        current[0] = replace(grant, review_policy=None)
        return {"status": "complete"}

    handlers["options"].side_effect = withdraw
    with pytest.raises(ProfileDenied):
        await ex.execute("line", "requester", binding.session, "options", {})
    handlers["options"].assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("audience", ["public", "staff"])
async def test_native_runtime_with_explicit_rules(audience):
    """A native model can only discover and call the one configured read."""
    from pydantic_ai.models.test import TestModel
    from pydantic_ai_harness.step_persistence import InMemoryStepStore

    from app.agentive.harness.contracts import HarnessExecutionScope
    from app.agentive.harness.runtime import build_native_runtime

    cfg = policy(
        audience,
        rules=(
            CapabilityRule(app_id="a", key="options", mode="standing"),
            CapabilityRule(app_id="a", key="choose", mode="review"),
        ),
    )
    ex, _, _, handlers = host(cfg, audience)
    binding = await NativeConnectionProfile.open(ex, "line", "requester")
    model = TestModel()
    scope = binding.bind_scope(
        HarnessExecutionScope(
            tenant_id="space",
            workspace_id="space",
            principal_id="requester",
            thread_id="thread",
            session_id="session",
            run_id="run",
            permission_revision="1",
            capability_version="1",
        )
    )
    agent, _ = build_native_runtime(
        model=model,
        instructions="Read the available options.",
        tools=[],
        scope=scope,
        agent_name="guide",
        step_store_backend=InMemoryStepStore(),
        connection_profile=binding,
    )
    await agent.run("What are the options?", conversation_id="session")
    assert [
        tool.name for tool in model.last_model_request_parameters.function_tools
    ] == ["options"]
    assert {key for key, handler in handlers.items() if handler.await_count} == {
        "options"
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("audience", ["public", "staff"])
async def test_skill_only_dependency_must_run_in_the_declared_handler(audience):
    """An admitted skill can use a private dependency only during the awaited call."""
    import asyncio

    cfg = policy(audience)
    cfg = policy(
        audience,
        rules=tuple(
            (
                rule.model_copy(update={"within_skill": "choose"})
                if rule.key == "options"
                else rule
            )
            for rule in cfg.rules
        ),
    )
    executor, _, allowed, handlers = host(cfg, audience)
    bound = await NativeConnectionProfile.open(executor, "line", "requester")
    args = ("line", "requester", bound.session)
    assert "choose" in bound.declarations and "options" not in bound.declarations
    assert "options" not in await executor.search_read_capabilities(*args, "")
    assert "options" not in await executor.selectable_read_capabilities(*args)
    with pytest.raises(ProfileDenied):
        await executor.execute(*args, "options", {})

    async def choose(*_args: object):
        with pytest.raises(ProfileDenied):
            await asyncio.create_task(executor.execute(*args, "options", {}))
        return await executor.execute(*args, "options", {})

    handlers["choose"].side_effect = choose
    assert await executor.execute(*args, "choose", {}) == {"status": "ok"}
    handlers["options"].assert_awaited_once()
    with pytest.raises(ProfileDenied):
        await executor.execute(*args, "options", {})
    allowed.remove("options")
    with pytest.raises(ProfileDenied):
        await executor.execute(*args, "choose", {})
    assert "choose" not in await executor.current_read_declarations(*args)


@pytest.mark.parametrize("parent", ["contact", "options", "missing"])
def test_skill_only_requires_a_distinct_parent_in_same_app(parent):
    """Unresolved, self and cross-installation scopes never establish authority."""
    with pytest.raises(ValidationError):
        policy(
            rules=tuple(
                (
                    rule.model_copy(update={"within_skill": parent})
                    if rule.key == "options"
                    else rule
                )
                for rule in policy().rules
            )
        )
