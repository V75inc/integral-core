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
