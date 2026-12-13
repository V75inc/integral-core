"""Server-owned execution boundary for explicitly provisioned connection profiles.

This opt-in boundary is independent of model, persona and transport. Hosts supply
current authenticated grants and narrow handlers; it does not confer substrate
permissions or bypass a handler's canonical policy/staging checks. No public
connection is provisioned by Core's personal WhatsApp bridge.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Literal, Mapping

from app.schemas.agentive.profile_review_policy import ProfileReviewPolicy
from app.services.capability_audiences import ReadCapabilityAudienceIndex

# Context comes only from an authorized handler on this executor and task.
# Never accept the parent skill as a model or transport argument.
_active_read: ContextVar[tuple | None] = ContextVar("active_profile_read", default=None)


class ProfileDenied(PermissionError):
    """The connection's current server policy does not admit this operation."""


@dataclass(frozen=True)
class ConnectionProfile:
    """A server declaration; omissions always win over the allowlist."""

    key: str
    audience: Literal["public", "staff"]
    tools: frozenset[str]
    omitted_tools: frozenset[str] = frozenset()
    revision: str = "1"
    human_only_tools: frozenset[str] = frozenset()
    require_review_policy: bool = False


@dataclass(frozen=True)
class ConnectionGrant:
    """Current host authority, resolved without trusting message/profile claims."""

    connection_id: str
    principal_id: str
    workspace_id: str
    profile_key: str
    audience: Literal["public", "staff"]
    verified_staff: bool = False
    enabled: bool = True
    service_principal_id: str = ""
    review_policy: ProfileReviewPolicy | None = None


@dataclass(frozen=True)
class ProfileSession:
    """Opaque scope token; history and retrieval must use this complete scope."""

    scope_key: str


GrantResolver = Callable[[str, str], Awaitable[ConnectionGrant | None]]
Handler = Callable[[ConnectionGrant, ProfileSession, Mapping[str, Any]], Awaitable[Any]]
Authorizer = Callable[[ConnectionGrant, str], Awaitable[bool]]


class ConnectionProfileExecutor:
    """Intersect server profile and fresh host authority on every operation.

    The host's handlers retain normal resource policy and write review. Public
    handlers must be separate published projections or narrow create-only flows;
    never register generic workspace tools for a public profile. This registry
    is deliberately not populated from prompts, tool arguments or App personas.
    """

    def __init__(
        self,
        profiles: tuple[ConnectionProfile, ...],
        resolve_grant: GrantResolver,
        authorize: Authorizer,
        handlers: Mapping[str, Handler],
        *,
        read_capabilities: ReadCapabilityAudienceIndex | None = None,
    ) -> None:
        self._profiles = {profile.key: profile for profile in profiles}
        if len(self._profiles) != len(profiles):
            raise ValueError("Duplicate profile key")
        self._resolve_grant = resolve_grant
        self._authorize = authorize
        self._handlers = dict(handlers)
        if read_capabilities is not None and not isinstance(
            read_capabilities, ReadCapabilityAudienceIndex
        ):
            raise ValueError("A draft capability plan is not a read contract")
        self._read_capabilities = read_capabilities
        if (
            read_capabilities is not None
            and read_capabilities.keys != self._handlers.keys()
        ):
            raise ValueError("Every read capability requires its exact trusted handler")
        for profile in profiles:
            if (
                type(profile.require_review_policy) is not bool
                or (profile.require_review_policy and read_capabilities is None)
                or not profile.key
                or not profile.revision
                or profile.audience not in {"public", "staff"}
                or not profile.human_only_tools <= profile.tools
                or not profile.tools <= self._handlers.keys()
            ):
                raise ValueError("Invalid profile declaration")

    async def _current(self, connection_id: str, principal_id: str):
        grant = await self._resolve_grant(connection_id, principal_id)
        if (
            grant is None
            or not grant.enabled
            or not connection_id
            or not principal_id
            or grant.connection_id != connection_id
            or grant.principal_id != principal_id
            or not grant.workspace_id
        ):
            raise ProfileDenied("Connection unavailable")
        profile = self._profiles.get(grant.profile_key)
        if (
            profile is None
            or grant.audience != profile.audience
            or (profile.audience == "staff" and not grant.verified_staff)
            or (
                self._read_capabilities is not None
                and (
                    not grant.service_principal_id
                    or grant.service_principal_id == principal_id
                )
            )
        ):
            raise ProfileDenied("Profile unavailable")
        policy = grant.review_policy
        if profile.require_review_policy or policy is not None:
            if (
                not profile.require_review_policy
                or not isinstance(policy, ProfileReviewPolicy)
                or self._read_capabilities is None
                or policy.workspace_id != grant.workspace_id
                or policy.service_principal_id != grant.service_principal_id
                or policy.profile_key != profile.key
                or policy.profile_revision != profile.revision
                or policy.audience != profile.audience
                or policy.contract_fingerprint != self._read_capabilities.fingerprint
                or policy.expires_at <= time.time()
            ):
                raise ProfileDenied("Current profile review policy required")
        # JSON encoding avoids delimiter collisions; profile revision invalidates
        # history/confirmation state when policy changes. No phone number is a
        # principal here: identity establishment belongs to the trusted host.
        scope = json.dumps(
            [
                connection_id,
                principal_id,
                grant.workspace_id,
                profile.key,
                profile.audience,
                profile.revision,
                grant.service_principal_id,
                *([policy.fingerprint()] if policy is not None else []),
                *(
                    [self._read_capabilities.fingerprint]
                    if self._read_capabilities is not None
                    else []
                ),
            ],
            separators=(",", ":"),
        )
        session = ProfileSession(hashlib.sha256(scope.encode()).hexdigest())
        return grant, profile, session

    async def open(self, connection_id: str, principal_id: str) -> ProfileSession:
        """Resolve the server-selected profile; callers cannot select a persona."""
        _, _, session = await self._current(connection_id, principal_id)
        return session

    async def execute(
        self,
        connection_id: str,
        principal_id: str,
        session: ProfileSession,
        tool: str,
        arguments: Mapping[str, Any],
        *,
        origin: Literal["agent", "human"] = "agent",
    ) -> Any:
        """Re-resolve scope and authority, including for reads and confirmations.

        ``origin`` is supplied by authenticated host routing, never deserialized
        from model arguments. Human-only operations cannot run on the default
        agent execution path, even if their arguments claim confirmation.
        """
        grant = await self.authorize_operation(
            connection_id, principal_id, session, tool, origin=origin
        )
        token = _active_read.set((self, asyncio.current_task(), grant, session, tool))
        try:
            result = await self._handlers[tool](grant, session, arguments)
        finally:
            _active_read.reset(token)
        if grant.review_policy is not None:
            # A read may suspend. Recheck before releasing even a completed result.
            await self.authorize_operation(
                connection_id, principal_id, session, tool, origin=origin
            )
        return result

    async def current_grant(
        self, connection_id: str, principal_id: str, session: ProfileSession
    ) -> ConnectionGrant:
        """Revalidate the bound session before native history/model access."""
        grant, _, current = await self._current(connection_id, principal_id)
        if session != current:
            raise ProfileDenied("Session unavailable")
        return grant

    @property
    def has_read_capability_contract(self) -> bool:
        return self._read_capabilities is not None

    async def _eligible_read_keys(
        self,
        grant: ConnectionGrant,
        profile: ConnectionProfile,
        *,
        selected_only: bool,
        parent_skill: str | None = None,
        origin: Literal["agent", "human"] = "agent",
    ) -> frozenset[str]:
        index = self._read_capabilities
        if index is None:
            raise ProfileDenied("No typed read capability contract")
        context: Literal["internal", "public"] = (
            "public" if grant.audience == "public" else "internal"
        )
        candidates = index.in_context(context) - profile.omitted_tools
        if selected_only:
            candidates &= profile.tools
        if origin != "human":
            candidates -= profile.human_only_tools
        if profile.require_review_policy:
            policy = grant.review_policy
            if policy is None:
                raise ProfileDenied("Current profile review policy required")
            candidates &= policy.automatic_read_keys(index.declarations(candidates))
        granted = frozenset(
            [key for key in candidates if await self._authorize(grant, key)]
        )
        if profile.require_review_policy:
            # Authority lookup can suspend. Do not release a stale projection.
            current, _, _ = await self._current(grant.connection_id, grant.principal_id)
            if current != grant:
                raise ProfileDenied("Profile review policy changed")
        selected = index.select(
            context,
            current=granted,
            selected=profile.tools if selected_only else None,
            omitted=profile.omitted_tools,
        )
        if not profile.require_review_policy or grant.review_policy is None:
            return selected
        restrictions = {
            rule.key: rule.within_skill
            for rule in grant.review_policy.rules
            if rule.within_skill is not None
        }
        if not restrictions:
            return selected
        details = index.declarations(selected)
        # A skill can only consume dependencies available on that exact edge.
        # Apply dependency closure again after removal, including nested skills.
        incompatible = {
            key
            for key, row in details.items()
            if any(
                dep in restrictions and restrictions[dep] != key
                for dep in [
                    *(row.get("required_operations") or ()),
                    *(row.get("required_skills") or ()),
                ]
            )
        }
        selected = index.eligible(context, selected - incompatible)
        visible = set(selected) - restrictions.keys()
        if parent_skill is not None and parent_skill in selected:
            parent = details[parent_skill]
            if parent.get("kind") == "declarative":
                direct = {
                    *(parent.get("required_operations") or ()),
                    *(parent.get("required_skills") or ()),
                }
                visible.update(
                    key
                    for key in selected & direct
                    if restrictions.get(key) == parent_skill
                )
        return frozenset(visible)

    async def selectable_read_capabilities(
        self,
        connection_id: str,
        principal_id: str,
        session: ProfileSession,
    ) -> dict[str, dict]:
        """Trusted authoring picker for this typed host contract, not a visitor route."""
        grant, profile, current = await self._current(connection_id, principal_id)
        if session != current or self._read_capabilities is None:
            raise ProfileDenied("Session unavailable")
        keys = await self._eligible_read_keys(grant, profile, selected_only=False)
        return self._read_capabilities.declarations(keys)

    async def current_read_declarations(
        self,
        connection_id: str,
        principal_id: str,
        session: ProfileSession,
    ) -> dict[str, dict]:
        """Current selected, permitted declaration projection for native disclosure."""
        grant, profile, current = await self._current(connection_id, principal_id)
        if session != current or self._read_capabilities is None:
            raise ProfileDenied("Session unavailable")
        keys = await self._eligible_read_keys(grant, profile, selected_only=True)
        return self._read_capabilities.declarations(keys)

    async def search_read_capabilities(
        self, connection_id: str, principal_id: str, session: ProfileSession, query: str
    ) -> list[str]:
        """Search a current authorized projection, never rank an ungranted key."""
        visible = await self.current_read_declarations(
            connection_id, principal_id, session
        )
        query = query.strip().casefold()
        return [
            key
            for key, spec in visible.items()
            if query in f"{key} {spec.get('description', '')}".casefold()
        ]

    async def authorize_operation(
        self,
        connection_id: str,
        principal_id: str,
        session: ProfileSession,
        tool: str,
        *,
        origin: Literal["agent", "human"] = "agent",
    ) -> ConnectionGrant:
        """Check native disclosure/execution without invoking a handler."""
        grant, profile, current_session = await self._current(
            connection_id, principal_id
        )
        if (
            session != current_session
            or origin not in {"agent", "human"}
            or (tool in profile.human_only_tools and origin != "human")
            or tool not in profile.tools
            or tool in profile.omitted_tools
        ):
            raise ProfileDenied("Operation unavailable")
        if self._read_capabilities is not None:
            active = _active_read.get()
            parent = None
            if (
                active
                and active[0] is self
                and active[1] is asyncio.current_task()
                and active[2] == grant
                and active[3] == session
            ):
                parent = active[4]
            if tool not in await self._eligible_read_keys(
                grant, profile, selected_only=True, origin=origin, parent_skill=parent
            ):
                raise ProfileDenied("Operation unavailable")
        elif not await self._authorize(grant, tool):
            raise ProfileDenied("Operation unavailable")
        return grant
