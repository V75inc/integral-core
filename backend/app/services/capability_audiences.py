"""Pure vocabulary and dependency checks for proposed App capability audiences.

This module does not grant access, register tools, resolve requester authority
or admit public execution. The current public profile catalogue remains empty.
A future reviewed catalogue and invocation integration must use these same
semantics and its existing current actor/requester/operation checks.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

Audience = Literal["internal", "public", "hybrid"]
ProfileContext = Literal["internal", "public"]
AudienceContexts = frozenset[ProfileContext]

_CONTEXTS: Mapping[Audience, AudienceContexts] = {
    "internal": frozenset({"internal"}),
    "public": frozenset({"public"}),
    "hybrid": frozenset({"internal", "public"}),
}


class CapabilityAudienceError(ValueError):
    """Invalid or indeterminate explicit capability declaration."""


def normalize_audience(declaration: Mapping[str, Any]) -> Audience:
    """Only omission gets the Internal default; do not mutate old manifests."""
    value = declaration.get("audience", "internal")
    if not isinstance(value, str) or value not in _CONTEXTS:
        raise CapabilityAudienceError(
            "Capability audience must be internal, public or hybrid"
        )
    return value  # type: ignore[return-value]


def declared_contexts(declaration: Mapping[str, Any]) -> AudienceContexts:
    """The audience ceiling alone, not a permission decision."""
    return _CONTEXTS[normalize_audience(declaration)]


def allows_context(declaration: Mapping[str, Any], context: ProfileContext) -> bool:
    """Check audience eligibility only; a current grant remains required."""
    return context in declared_contexts(declaration)


def _references(declaration: Mapping[str, Any], field: str) -> tuple[str, ...] | None:
    if field not in declaration:
        return None
    value = declaration[field]
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item or item != item.strip() for item in value
    ):
        raise CapabilityAudienceError(f"{field} must list exact declared keys")
    if len(set(value)) != len(value):
        raise CapabilityAudienceError(f"{field} must not repeat a key")
    return tuple(value)


def validate_skill_audiences(
    operations: Mapping[str, Mapping[str, Any]],
    skills: Mapping[str, Mapping[str, Any]],
) -> dict[str, AudienceContexts]:
    """Check an independently supplied, bounded App declaration graph.

    The proposed dependency metadata is a list of exact owning-App keys under
    `required_operations` and `required_skills`. Both lists must be explicit
    for a Public/Hybrid skill, including an explicitly empty instruction-only
    graph. Existing untagged skills can retain their internal ceiling even
    when legacy dependency metadata is absent. A raw/unknown tool dependency
    is not a proven public operation. This validator never certifies actual
    handler behavior or grants execution; integration must enforce the reviewed
    dependencies on every call.

    Unknown references, cycles, invalid explicit metadata and incompatible
    explicit contexts reject. No silent audience downgrade.
    """
    operation_contexts = {
        key: declared_contexts(declaration) for key, declaration in operations.items()
    }
    own_contexts = {
        key: declared_contexts(declaration) for key, declaration in skills.items()
    }
    result: dict[str, AudienceContexts] = {}
    visiting: set[str] = set()

    def resolve(key: str) -> AudienceContexts:
        if key in result:
            return result[key]
        if key in visiting:
            raise CapabilityAudienceError("Cyclic skill audience dependencies")
        if key not in skills:
            raise CapabilityAudienceError("Unknown required App skill")

        declaration = skills[key]
        own = own_contexts[key]
        ops = _references(declaration, "required_operations")
        deps = _references(declaration, "required_skills")
        if "public" in own and (
            ops is None
            or deps is None
            or declaration.get("kind", "declarative") != "declarative"
            or declaration.get("tools_required")
        ):
            raise CapabilityAudienceError(
                "Public or Hybrid skill requires determinate App operation dependencies"
            )

        visiting.add(key)
        effective = own
        try:
            for operation in ops or ():
                if operation not in operation_contexts:
                    raise CapabilityAudienceError("Unknown required App operation")
                effective &= operation_contexts[operation]
            for dependency in deps or ():
                effective &= resolve(dependency)
            if "audience" in declaration and effective != own:
                raise CapabilityAudienceError(
                    "Skill audience is incompatible with a required dependency"
                )
            result[key] = effective
            return effective
        finally:
            visiting.remove(key)

    for key in skills:
        resolve(key)
    return result


class CapabilityAudienceIndex:
    """App metadata only. Never an executable binding, policy decision or grant."""

    def __init__(
        self,
        operations: Mapping[str, Mapping[str, Any]],
        skills: Mapping[str, Mapping[str, Any]],
    ) -> None:
        from copy import deepcopy

        from app.contracts.operations import canonical_request_hash

        if operations.keys() & skills.keys():
            raise CapabilityAudienceError("Duplicate capability key")
        self._operations = deepcopy(dict(operations))
        self._skills = deepcopy(dict(skills))
        self._effective = {
            **{
                key: declared_contexts(declaration)
                for key, declaration in self._operations.items()
            },
            **validate_skill_audiences(self._operations, self._skills),
        }
        self.fingerprint = canonical_request_hash(
            {"operations": self._operations, "skills": self._skills}
        )

    @property
    def keys(self) -> frozenset[str]:
        return frozenset(self._effective)

    def in_context(self, context: ProfileContext) -> frozenset[str]:
        """Audience ceiling, independent of any host permission."""
        return frozenset(
            key for key, contexts in self._effective.items() if context in contexts
        )

    def eligible(
        self, context: ProfileContext, admitted_keys: frozenset[str]
    ) -> frozenset[str]:
        """Intersect grants and recursively require every selected dependency.

        A missing or revoked required operation/skill withholds the dependent
        skill. Filter before disclosure, ranking or invocation.
        """
        candidates = self.in_context(context) & admitted_keys
        resolved: dict[str, bool] = {}

        def admitted(key: str) -> bool:
            if key not in candidates:
                return False
            if key not in self._skills:
                return True
            if key not in resolved:
                skill = self._skills[key]
                dependencies = [
                    *(_references(skill, "required_operations") or ()),
                    *(_references(skill, "required_skills") or ()),
                ]
                resolved[key] = all(admitted(dep) for dep in dependencies)
            return resolved[key]

        return frozenset(key for key in candidates if admitted(key))

    def declarations(self, keys: frozenset[str]) -> dict[str, dict]:
        """Project a server-selected subset (caller must already authorize it)."""
        from copy import deepcopy

        combined = {**self._operations, **self._skills}
        return {key: deepcopy(dict(combined[key])) for key in sorted(keys)}

    def select(
        self,
        context: ProfileContext,
        *,
        current: frozenset[str],
        selected: frozenset[str] | None = None,
        omitted: frozenset[str] = frozenset(),
    ) -> frozenset[str]:
        """Apply dependency closure after every intersection, even on a nested call."""
        allowed = current - omitted
        if selected is not None:
            allowed &= selected
        return self.eligible(context, allowed)


class ReadCapabilityAudienceIndex(CapabilityAudienceIndex):
    """Only the narrow read subset can be bound to the existing read executor."""

    def __init__(
        self,
        operations: Mapping[str, Mapping[str, Any]],
        skills: Mapping[str, Mapping[str, Any]],
    ) -> None:
        if any(
            declaration.get("kind") != "read" for declaration in operations.values()
        ) or any(
            declaration.get("kind", "declarative") != "declarative"
            for declaration in skills.values()
        ):
            raise CapabilityAudienceError(
                "Only read projections and declarative skills"
            )
        super().__init__(operations, skills)
