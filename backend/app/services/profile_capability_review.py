"""Authoring and owner review of typed App operations and declarative skills.

The review describes the requested upper bound. No grant, tool registration,
handler import, effect or permission change occurs here. Never pass this plan
as an executable manifest. Normal compilation and installation stay gated.
"""

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.contracts.operations import canonical_request_hash
from app.schemas.access_delegation import ActionAuthorization
from app.services.capability_audiences import (
    CapabilityAudienceError,
    CapabilityAudienceIndex,
    ProfileContext,
    declared_contexts,
    normalize_audience,
)
from app.services.operational_model_import import (
    parse_manifest_bytes,
    validate_manifest_budget,
)
from app.services.operational_model_loader import _assemble_manifest


def _by_key(app, section):
    entries = app.get(section, [])
    if not isinstance(entries, list) or len(entries) > 512:
        raise CapabilityAudienceError(f"Invalid App {section}")
    result = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise CapabilityAudienceError(
                f"Expected an assembled App {section} declaration"
            )
        key = entry.get("key")
        if not isinstance(key, str) or not key or key.strip() != key or key in result:
            raise CapabilityAudienceError(f"Invalid or duplicate App {section} key")
        normalize_audience(entry)
        result[key] = entry
    return result


def _closed(schema, *, root=True):
    """Conservative simple schema subset, including nested records and lists."""
    if not isinstance(schema, dict) or set(schema) - {
        "type",
        "properties",
        "additionalProperties",
        "required",
        "items",
        "enum",
        "const",
        "description",
        "title",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
        "pattern",
        "format",
    }:
        return False
    kind = schema.get("type")
    if kind == "object":
        props = schema.get("properties")
        required = schema.get("required", [])
        return (
            schema.get("additionalProperties") is False
            and isinstance(props, dict)
            and isinstance(required, list)
            and all(isinstance(k, str) and k in props for k in required)
            and all(_closed(child, root=False) for child in props.values())
        )
    if root:
        return False
    if kind == "array":
        return _closed(schema.get("items"), root=False)
    if "const" in schema and kind is None:
        return isinstance(schema["const"], (str, bool, int, float))
    types = kind if isinstance(kind, list) else [kind]
    return bool(types) and all(
        t in ("string", "boolean", "integer", "number", "null") for t in types
    )


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _operation(entry, tools, *, query):
    kind = "read" if query else entry.get("kind", "execute")
    audience = normalize_audience(entry)
    mode = "read" if kind == "read" else entry.get("agent_invocation", "staged")
    if "public" in declared_contexts(entry):
        tool = (
            tools.get(entry.get("tool")) if isinstance(entry.get("tool"), str) else None
        )
        if not tool or entry.get("handler_ref") or not _text(tool.get("handler_ref")):
            raise CapabilityAudienceError(
                "A public operation needs one declared App tool"
            )
        if not declared_contexts(entry) <= declared_contexts(tool):
            raise CapabilityAudienceError("Incompatible underlying App tool audience")
        if (
            entry.get("agent_visible", True) is not True
            or entry.get("private", False) is not False
            or tool.get("private", False) is not False
            or (query and entry.get("kind", "read") != "read")
            or tool.get("agent_visible", True) is not True
            or kind not in ("read", "execute")
        ):
            raise CapabilityAudienceError("Unsupported or hidden public operation")
        if not (
            _closed(entry.get("input_schema"))
            and _closed(entry.get("output_schema"))
            and entry["input_schema"] == tool.get("parameters_schema")
        ):
            raise CapabilityAudienceError(
                "Public contracts require matching closed inputs and closed outputs"
            )
        if not _text(entry.get("policy_action")):
            raise CapabilityAudienceError("Missing operation policy action")
        if kind == "execute":
            try:
                ActionAuthorization.model_validate(entry.get("authorization"))
            except ValidationError as exc:
                raise CapabilityAudienceError(
                    "Invalid App operation authorization"
                ) from exc
            if (
                mode not in ("direct", "staged")
                or entry.get("staging_level", "none") != "none"
            ):
                raise CapabilityAudienceError(
                    "Missing operation authorization or review policy"
                )
            if entry.get("idempotency_key") != "supported":
                raise CapabilityAudienceError(
                    "A public command requires idempotency support"
                )
    return {"kind": kind, "audience": audience, "review_mode": mode}


@dataclass(frozen=True)
class ProfileCapabilityReview:
    """Non-executable explicit selection plan over one exact App source revision."""

    index: CapabilityAudienceIndex
    fingerprint: str

    @classmethod
    def from_yaml(cls, data: bytes) -> "ProfileCapabilityReview":
        raw = parse_manifest_bytes(data)
        if not isinstance(raw.get("package"), dict) or not _text(
            raw["package"].get("slug")
        ):
            raise CapabilityAudienceError("Expected App package metadata")
        review = cls.from_manifest(_assemble_manifest(raw))
        return cls(review.index, hashlib.sha256(data).hexdigest())

    @classmethod
    def from_manifest(cls, manifest: Mapping[str, Any]) -> "ProfileCapabilityReview":
        validate_manifest_budget(manifest)
        app = manifest.get("app")
        if manifest.get("scope") != "app" or not isinstance(app, dict):
            raise CapabilityAudienceError("Expected an App manifest")
        tools = _by_key(app, "tools")
        skills = _by_key(app, "skills")
        operations = {}
        for section in ("operations", "queries"):
            for key, entry in _by_key(app, section).items():
                if key in operations:
                    raise CapabilityAudienceError("Ambiguous operation or query key")
                operations[key] = _operation(entry, tools, query=section == "queries")
        for key, entry in [*operations.items(), *skills.items()]:
            if "public" in declared_contexts(entry) and not re.fullmatch(
                r"[a-z][a-z0-9_-]{0,63}", key
            ):
                raise CapabilityAudienceError("Expected a bounded exact App key")
        for skill in skills.values():
            if "public" in declared_contexts(skill) and (
                skill.get("private", False) is not False
                or skill.get("agent_visible", True) is not True
                or skill.get("handler_ref")
                or not isinstance(skill.get("prompt_template"), str)
                or not skill["prompt_template"].strip()
            ):
                raise CapabilityAudienceError(
                    "Public skills require a visible declarative template"
                )
        skills = {
            key: {**entry, "review_mode": "skill"} for key, entry in skills.items()
        }
        return cls(
            CapabilityAudienceIndex(operations, skills),
            canonical_request_hash(dict(manifest)),
        )

    def plan(self, context: ProfileContext, requested: frozenset[str]) -> dict:
        """Explicit owner intent. Never auto-add an operation on a skill's behalf."""
        if context not in ("public", "internal"):
            raise CapabilityAudienceError("Invalid profile audience")
        available = self.index.select(context, current=self.index.keys)
        if (
            self.index.select(context, current=available, selected=requested)
            != requested
        ):
            raise CapabilityAudienceError(
                "Selection includes an unavailable capability or missing dependency"
            )
        declarations = self.index.declarations(available)
        return {
            "audience": context,
            "manifest_fingerprint": self.fingerprint,
            "selection_fingerprint": canonical_request_hash(
                {
                    "source": self.fingerprint,
                    "context": context,
                    "selected": sorted(requested),
                }
            ),
            "candidates": [
                {
                    "key": key,
                    "audience": normalize_audience(entry),
                    "type": entry["review_mode"],
                    "dependencies": sorted(
                        [
                            *(entry.get("required_operations") or []),
                            *(entry.get("required_skills") or []),
                        ]
                    ),
                }
                for key, entry in declarations.items()
            ],
            "requested": sorted(requested),
            "activation_supported": False,
        }


def review_declarations(raw: Any, *, reserved: set[str]) -> list[dict]:
    """Validate isolated App authoring metadata without registering handlers.

    This section has no execution surface. Reject even an accidental collision
    with a live key. Every operation and its complete dependency graph must be
    declared here, never inferred from the ordinary App's registered tools.
    """
    sections = ("tools", "queries", "operations", "skills")
    if (
        type(raw) is not dict
        or type(raw.get("version")) is not int
        or raw["version"] != 1
        or set(raw) - {"version", *sections}
    ):
        raise CapabilityAudienceError("Invalid profile review version or section")
    for section in sections:
        entries = _by_key(raw, section)
        if reserved.intersection(entries):
            raise CapabilityAudienceError("Review and registered keys must be distinct")
    review = ProfileCapabilityReview.from_manifest({"scope": "app", "app": raw})
    if not 1 <= len(review.index.keys) <= 84:
        raise CapabilityAudienceError("Invalid review capability count")
    visible = review.plan("public", frozenset())["candidates"]
    details = {
        entry["key"]: entry
        for section in ("queries", "operations", "skills")
        for entry in raw.get(section, [])
    }
    for row in visible:
        item = details[row["key"]]
        name = item.get("name", row["key"])
        if (
            type(name) is not str
            or not name.strip()
            or len(name) > 120
            or not name.isprintable()
        ):
            raise CapabilityAudienceError("Invalid capability name")
        row["name"] = name
    return visible
