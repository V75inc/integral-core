"""Signed App opt-in for configured profile tools and skills.

An export must identify an existing typed operation and its exact tool.
Authoring-only profile_review rows can never back a grant. This module
does not register handlers or change any audience in the staff catalogue.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.capability_audiences import CapabilityAudienceIndex, declared_contexts
from app.services.profile_capability_review import _closed

Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
Audience = Literal["internal", "public", "hybrid"]


class _Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class OperationExport(_Record):
    kind: Literal["operation"] = "operation"
    key: Key
    audience: Audience
    tool: Key
    tool_audience: Audience


class SkillExport(_Record):
    instructions: str = Field(default="", max_length=8000)
    key: Key
    name: str = Field(min_length=1, max_length=100)
    audience: Audience
    required_operations: list[Key] = Field(max_length=32)
    required_skills: list[Key] = Field(max_length=32)


class Exports(_Record):
    version: Literal[1]
    operations: list[OperationExport] = Field(max_length=32)
    skills: list[SkillExport] = Field(max_length=32)


def export_rows(raw, reads, operations, tools, *, audience="public"):
    """Crosscheck both sides of signed declarations. Missing exports stay private."""
    if raw is None:
        return {}
    spec = Exports.model_validate(raw)
    if type(raw.get("version")) is not int:
        raise ValueError("Invalid export version")
    declared = {r["key"]: r for r in reads}
    result = {}
    bound_tools = {}
    for item in spec.operations:
        matching = [o for o in operations if o["key"] == item.key]
        handlers = [t for t in tools if t["key"] == item.tool]
        if len(matching) != 1 or len(handlers) != 1 or item.key in declared:
            raise ValueError("Expected one registered operation and tool")
        op, tool = matching[0], handlers[0]
        entry = item.model_dump()
        if (
            op.get("tool") != item.tool
            or op.get("handler_ref")
            or not tool.get("handler_ref")
            or tool.get("private")
            or tool.get("agent_visible") is False
            or bound_tools.setdefault(item.tool, item.tool_audience)
            != item.tool_audience
            or not declared_contexts(entry)
            <= declared_contexts({"audience": item.tool_audience})
            or not op.get("authorization")
            or op.get("kind") not in ("read", "execute")
            or op.get("idempotency_key") not in ("required", "supported")
            or not _closed(op.get("input_schema"))
            or not _closed(op.get("output_schema"))
            or op.get("input_schema") != tool.get("parameters_schema")
        ):
            raise ValueError("Incompatible typed operation export")
        declared[item.key] = entry
        result[item.key] = {
            "key": item.key,
            "audience": item.audience,
            "name": op["name"],
            "type": (
                "read"
                if op.get("kind") == "read"
                else "direct" if op.get("agent_invocation") == "direct" else "staged"
            ),
            "dependencies": [],
            "origin": "registered",
        }
    skills = {}
    for skill in spec.skills:
        if (
            skill.key in skills
            or not (skill.required_operations or skill.required_skills)
            or not skill.name.isprintable()
        ):
            raise ValueError("Expected a unique declarative skill and its dependencies")
        skills[skill.key] = skill.model_dump()
        result[skill.key] = {
            "key": skill.key,
            "name": skill.name,
            "audience": skill.audience,
            "type": "skill",
            "dependencies": sorted(skill.required_operations + skill.required_skills),
            "origin": "registered",
        }
        result[skill.key]["instructions"] = skill.instructions
    index = CapabilityAudienceIndex(declared, skills)
    return {
        key: result[key] for key in sorted(index.in_context(audience)) if key in result
    }


def compile_profile_upgrade_baseline(*, manifest):
    """Compile historical schema for comparison, retaining opaque exposure metadata.

    Upgrade baselines are never handler registrations or permission sources.
    Older exposure metadata must remain comparable so tenant conflicts are not
    lost, but cannot block replacing it with a strictly validated current export.
    All incoming/candidate manifests and live permission reads stay strict.
    """
    from copy import deepcopy

    from app.services.operational_model_runtime import compile_canonical_manifest

    value = deepcopy(manifest)
    app = value.get("app")
    if not isinstance(app, dict) or "profile_exports" not in app:
        return compile_canonical_manifest(manifest=value)
    historical = app.pop("profile_exports")
    compiled = compile_canonical_manifest(manifest=value)
    compiled["app"]["profile_exports"] = historical
    return compiled
