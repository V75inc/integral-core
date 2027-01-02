"""Profile-bound App operations through the shared policy, approval and receipt path.

The trusted host binds identity and requester context. Model arguments never
supply authority. App tools own business interpretation and field semantics.
"""

from contextlib import asynccontextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass

from app.api.errors import InsufficientPermissionsError
from app.contracts.operations import canonical_request_hash
from app.models.nodes import is_profile_user_id
from app.schemas.policy import Subject

_active = ContextVar("integral_profile_invocation", default=None)


@dataclass(frozen=True)
class ProfileInvocation:
    workspace: str
    profile: str
    publication: int
    app: str
    operation: str
    skill_path: tuple[str, ...] = ()
    requester: dict | None = None
    event_id: str = ""

    def binding(self):
        return {
            "workspace": self.workspace,
            "profile": self.profile,
            "publication": self.publication,
            "app": self.app,
            "operation": self.operation,
            "skill_path": list(self.skill_path),
            "requester": deepcopy(self.requester or {}),
            "event_id": self.event_id,
        }

    @classmethod
    def restore(cls, value) -> "ProfileInvocation":
        if not isinstance(value, dict) or set(value) != {
            "workspace",
            "profile",
            "publication",
            "app",
            "operation",
            "skill_path",
            "requester",
            "event_id",
        }:
            raise InsufficientPermissionsError("Invalid profile invocation")
        return cls(**{**value, "skill_path": tuple(value["skill_path"])})


async def current_invocation():
    """Return only live host context or the canonical approval replay proof."""
    active = _active.get()
    if active is not None:
        invocation, admitted = active
        if not await admitted():
            raise InsufficientPermissionsError("Profile channel admission changed")
        return invocation
    # Only the canonical approval executor can establish this replay proof.
    from app.services.approved_effect import _current

    replay = await _current()
    if replay and replay.app_operation.get("profile_invocation"):
        return ProfileInvocation.restore(replay.app_operation["profile_invocation"])
    return None


async def current_profile_grant(invocation):
    """Recheck publication, current permission and its exact rooted Policy."""
    from app.agentive.services.profile_grants import current_grant

    grant = await current_grant(
        invocation.workspace,
        invocation.profile,
        invocation.app,
        invocation.operation,
        skill_path=invocation.skill_path,
        serving=True,
        allow_review=True,
    )
    return await _rooted_policy(invocation, grant)


async def catalogue_grants(invocations):
    """One fresh check for a single App at discovery or response release only."""
    from app.agentive.services.profile_grants import current_app_grants

    if not invocations:
        return ()
    if len(invocations) == 1:
        return (await current_profile_grant(invocations[0]),)
    first = invocations[0]
    if any(
        item.workspace != first.workspace
        or item.profile != first.profile
        or item.publication != first.publication
        or item.app != first.app
        or item.event_id
        or item.requester is not None
        for item in invocations
    ):
        raise InsufficientPermissionsError("Expected a single App catalogue")
    decisions = await current_app_grants(
        first.workspace,
        first.profile,
        first.app,
        tuple((item.operation, item.skill_path) for item in invocations),
        serving=True,
        allow_review=True,
    )
    rooted = []
    for item, grant in zip(invocations, decisions, strict=True):
        rooted.append(await _rooted_policy(item, grant))
    return tuple(rooted)


async def _rooted_policy(invocation, grant):
    if grant.source.published_version != invocation.publication:
        raise InsufficientPermissionsError("Profile publication changed")
    from jvspatial.core.context import get_default_context

    from app.models.nodes import Policy
    from app.services.authority_facts import primary_node_record

    policy = await primary_node_record(
        get_default_context().database, Policy, grant.policy_id
    )
    expected = {
        "subject_kind": "agent",
        "subject_id": grant.source.profile_principal_id,
        "scope": f"app:{invocation.app}",
        "actions": [f"app:{invocation.app}:{invocation.operation}"],
        "is_active": True,
        "created_by": grant.source.manager_id,
        "requires_human_approval": grant.mode == "review" or grant.kind == "staged",
    }
    if policy is None or any(
        policy["context"].get(k) != v for k, v in expected.items()
    ):
        raise InsufficientPermissionsError("Profile policy changed")
    from app.models.edges import HAS_POLICY

    roots = await get_default_context().database.find(
        "edge",
        {"target": grant.policy_id, "entity": HAS_POLICY._entity_name()},
        limit=2,
    )
    if len(roots) != 1 or roots[0].get("source") != grant.source.profile_principal_id:
        raise InsufficientPermissionsError("Profile policy attachment changed")
    return grant


async def current_profile_policy(subject):
    """Select the exact host-bound policy without scanning retired policy history."""
    from app.models.nodes import Policy

    invocation = await current_invocation()
    if invocation is None:
        return None
    grant = await current_profile_grant(invocation)
    if subject.kind != "agent" or subject.id != grant.source.profile_principal_id:
        raise InsufficientPermissionsError("Profile subject changed")
    policy = await Policy.get(grant.policy_id)
    if policy is None:
        raise InsufficientPermissionsError("Profile policy unavailable")
    return policy


async def profile_policy_allowed(policy, subject, action, resource):
    """A materialized Policy never outlives or broadens its exact owner grant."""
    invocation = await current_invocation()
    if invocation is None:
        return False
    grant = await current_profile_grant(invocation)
    return bool(
        subject.kind == "agent"
        and subject.id == grant.source.profile_principal_id
        and policy.id == grant.policy_id
        and policy.created_by == grant.source.manager_id
        and policy.requires_human_approval
        == (grant.mode == "review" or grant.kind == "staged")
        and action == f"app:{invocation.app}:{invocation.operation}"
        and resource.kind == "app"
        and resource.id == invocation.app
        and resource.scope == f"app:{invocation.app}"
    )


async def profile_subject_current(subject, row):
    """Validate the rooted, non-login principal without manufacturing a login."""
    if subject.kind != "agent" or not is_profile_user_id(subject.id):
        return False
    from app.agentive.services import profile_management
    from app.agentive.services.profile_principals import current_principal

    body = row["context"]
    config = await profile_management.record(body.get("service_workspace_id", ""))
    key = body.get("service_profile_key", "")
    if config is None:
        return False
    principal = await current_principal(config, key, config.profiles.get(key, {}))
    return principal is not None and principal.id == subject.id


async def replace_policies(previous, grant):
    """Replace the exact policy nodes inside the owner permission transaction."""
    from app.services.policy_registry import create_policy, update_policy

    if previous:
        for identity in previous.get("policies", {}).values():
            await update_policy(identity, is_active=False)
    if grant is None:
        return
    from app.services.app_operations.registry import get_app_operation

    policies = {}
    for operation in grant["contracts"]:
        spec = get_app_operation(grant["workspace"], grant["app"], operation)
        if not spec:
            continue
        path, seen, parent = [], set(), operation
        while parent in grant["within_skill"]:
            parent = grant["within_skill"][parent]
            if parent in seen:
                raise InsufficientPermissionsError("Cyclic capability scope")
            seen.add(parent)
            path.append(parent)
        review = any(grant["modes"][key] == "review" for key in [operation, *path])
        policy = await create_policy(
            subject_kind="agent",
            subject_id=grant["subject"],
            scope=f"app:{grant['app']}",
            actions=[f"app:{grant['app']}:{operation}"],
            requires_human_approval=review
            or (
                spec.get("kind") != "read" and spec.get("agent_invocation") != "direct"
            ),
            created_by=grant["issuer"],
        )
        policies[operation] = policy.id
    grant["policies"] = policies


@asynccontextmanager
async def profile_invocation_scope(invocation, admitted):
    """Bind one admitted host invocation without allowing nested authority."""
    if _active.get() is not None or not await admitted():
        raise InsufficientPermissionsError("Profile invocation unavailable")
    token = _active.set((invocation, admitted))
    try:
        await current_profile_grant(invocation)
        yield
    finally:
        _active.reset(token)


async def invoke_profile_operation(invocation, arguments, admitted):
    """Invoke one server-selected capability; reuse shared approval and execution."""
    from app.services.app_operations.dispatch import invoke_app_operation

    async with profile_invocation_scope(invocation, admitted):
        grant = await current_profile_grant(invocation)
        if grant.kind not in {"read", "direct", "staged"} or not grant.policy_id:
            raise InsufficientPermissionsError("Registered profile operation required")
        if not invocation.event_id:
            raise InsufficientPermissionsError("A host event identity is required")
        requester = invocation.requester or {}
        key = canonical_request_hash(
            {
                "workspace": invocation.workspace,
                "profile": invocation.profile,
                "publication": invocation.publication,
                "app": invocation.app,
                "operation": invocation.operation,
                "event": invocation.event_id,
                # Multiple read questions may share a channel event. Writes retain
                # their single event fence, including changed-payload rejection.
                **({"read_input": arguments} if grant.kind == "read" else {}),
                "requester": {
                    k: requester.get(k) for k in ("channel", "identifier", "scope")
                },
            }
        )
        result = await invoke_app_operation(
            user_id=grant.source.profile_principal_id,
            subject=Subject(kind="agent", id=grant.source.profile_principal_id),
            workspace_id=invocation.workspace,
            app_id=invocation.app,
            operation_key=invocation.operation,
            payload=deepcopy(arguments),
            idempotency_key=key,
        )
        if await current_profile_grant(invocation) != grant or not await admitted():
            raise InsufficientPermissionsError("Profile authority changed")
        return result
