"""Offline package review is distinct from installation and authorization."""

import json
from copy import deepcopy

import pytest
import yaml

from app.agentive.services.connection_profiles import ConnectionProfileExecutor
from app.services.capability_audiences import (
    CapabilityAudienceError,
    ReadCapabilityAudienceIndex,
)
from app.services.profile_capability_review import ProfileCapabilityReview

SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "string", "maxLength": 100}},
    "required": ["label"],
    "additionalProperties": False,
}


def _app():
    def operation(key, audience):
        return {
            "key": key,
            "tool": key,
            "audience": audience,
            "input_schema": deepcopy(SCHEMA),
            "output_schema": deepcopy(SCHEMA),
            "policy_action": "app.read",
        }

    def skill(key, ops, skills):
        return {
            "key": key,
            "audience": "public",
            "required_operations": ops,
            "required_skills": skills,
            "prompt_template": f"skills/{key}/SKILL.md",
        }

    return {
        "scope": "app",
        "package": {"slug": "labels", "version": "1.0.0"},
        "app": {
            "tools": [
                {
                    "key": k,
                    "audience": a,
                    "parameters_schema": deepcopy(SCHEMA),
                    "handler_ref": "tools.labels:" + k,
                }
                for k, a in (("options", "hybrid"), ("save_label", "public"))
            ],
            "queries": [operation("options", "hybrid")],
            "operations": [
                {
                    **operation("save_label", "public"),
                    "kind": "execute",
                    "authorization": {"version": 1, "roles": ["filer"]},
                    "policy_action": "entry.create",
                    "agent_invocation": "direct",
                    "idempotency_key": "supported",
                },
                {"key": "staff_update", "agent_invocation": "direct"},
            ],
            "skills": [
                skill("choose", ["options"], []),
                skill("finish", ["save_label"], ["choose"]),
            ],
        },
    }


def test_audience_default_and_direct_mode_are_separate_from_authority():
    """Keep candidate metadata separate from execution and current grants."""
    source = _app()
    before = deepcopy(source)
    review = ProfileCapabilityReview.from_manifest(source)
    assert source == before
    assert review.index.in_context("internal") == {"options", "staff_update"}
    plan = review.plan("public", frozenset())
    assert {c["key"]: c["type"] for c in plan["candidates"]} == {
        "options": "read",
        "save_label": "direct",
        "choose": "skill",
        "finish": "skill",
    }
    assert not plan["activation_supported"] and not plan["requested"]
    assert "tools.labels" not in json.dumps(plan) and "SKILL.md" not in json.dumps(plan)
    with pytest.raises(CapabilityAudienceError, match="unavailable"):
        review.plan("public", frozenset({"staff_update"}))
    with pytest.raises(ValueError, match="not a read contract"):
        ConnectionProfileExecutor((), None, None, {}, read_capabilities=review.index)
    with pytest.raises(CapabilityAudienceError, match="Only read"):
        ReadCapabilityAudienceIndex({"save_label": {"kind": "execute"}}, {})


def test_version_or_selection_change_invalidates_review_even_for_identical_keys():
    """Bind the review to the entire authoring input and requested set."""
    raw = _app()
    before = ProfileCapabilityReview.from_yaml(yaml.safe_dump(raw).encode())
    raw["package"]["version"] = "1.0.1"
    after = ProfileCapabilityReview.from_yaml(yaml.safe_dump(raw).encode())
    requested = frozenset({"options", "choose"})
    assert (
        len(
            {
                rev.plan("public", selection)["selection_fingerprint"]
                for rev in (before, after)
                for selection in (requested, frozenset())
            }
        )
        == 4
    )


def test_staged_default_preserved():
    """Keep default review in force for commands without direct opt-in."""
    raw = _app()
    del raw["app"]["operations"][0]["agent_invocation"]
    plan = ProfileCapabilityReview.from_manifest(raw).plan(
        "public", frozenset({"save_label"})
    )
    assert (
        next(item["type"] for item in plan["candidates"] if item["key"] == "save_label")
        == "staged"
    )
    assert not plan["activation_supported"]


def test_no_auto_selection_or_transitive_dependency_after_withdrawal():
    """Remove every dependent skill when one prerequisite is withdrawn."""
    review = ProfileCapabilityReview.from_manifest(_app())
    all_keys = frozenset({"finish", "choose", "options", "save_label"})
    assert review.plan("public", all_keys)["requested"] == sorted(all_keys)
    for dep in ("choose", "options", "save_label"):
        missing = all_keys - {dep}
        with pytest.raises(CapabilityAudienceError, match="missing dependency"):
            review.plan("public", missing)
        assert "finish" not in review.index.select(
            "public", current=missing, selected=all_keys
        )
        assert "finish" not in review.index.select(
            "public", current=all_keys, omitted=frozenset({dep})
        )
    assert not review.index.select("public", current=frozenset())


@pytest.mark.parametrize(
    "section,fields",
    [
        ("operations", {"authorization": {"roles": []}}),
        ("operations", {"idempotency_key": "unknown"}),
        ("operations", {"agent_invocation": "unknown"}),
        ("operations", {"handler_ref": "tools.other:call"}),
        ("queries", {"audience": "internal"}),
        ("queries", {"audience": "typo"}),
        ("queries", {"agent_visible": False}),
        ("queries", {"kind": "execute"}),
        ("tools", {"private": True}),
        ("skills", {"agent_visible": False}),
        ("queries", {"input_schema": {**SCHEMA, "required": []}}),
        (
            "queries",
            {
                "output_schema": {
                    **SCHEMA,
                    "properties": {
                        "rows": {"type": "array", "items": {"type": "object"}}
                    },
                }
            },
        ),
        ("tools", {"audience": "public"}),
        ("tools", {"handler_ref": None}),
        ("skills", {"private": True}),
        ("skills", {"required_skills": ["finish"]}),
        ("skills", {"required_operations": ["staff_update"]}),
        ("skills", {"tools_required": ["options"]}),
        ("skills", {"required_operations": None}),
    ],
)
def test_invalid_or_unresolved_public_contract_is_rejected(section, fields):
    """Reject incompatible operation, backing tool and skill declarations."""
    raw = _app()
    raw["app"][section][0].update(fields)
    with pytest.raises(CapabilityAudienceError):
        ProfileCapabilityReview.from_manifest(raw)


def _review_manifest():
    from tests.test_capability_audiences import _manifest

    raw = _manifest()
    raw["app"]["profile_review"] = {"version": 1, **_app()["app"]}
    return raw


def test_review_round_trip_does_not_register_new_operations():
    """Preserve proposed metadata apart from all runtime registries."""
    from app.services.operational_model_compile import compile_canonical_manifest

    raw = _review_manifest()
    canonical = compile_canonical_manifest(manifest=raw)
    assert compile_canonical_manifest(manifest=canonical) == canonical
    assert canonical["app"]["profile_review"] == raw["app"]["profile_review"]
    for section in ("tools", "queries", "skills", "operations"):
        assert [row["key"] for row in canonical["app"].get(section, [])] == [
            row["key"] for row in raw["app"].get(section, [])
        ]


@pytest.mark.parametrize(
    "case",
    ["unknown", "boolean", "collision", "internal", "duplicate", "unknown_audience"],
)
def test_invalid_review_declaration_rejected_at_compile(case):
    """Reject malformed declarations before installation."""
    from app.exceptions import OperationalModelValidationError
    from app.services.operational_model_compile import compile_canonical_manifest

    raw = _review_manifest()
    review = raw["app"]["profile_review"]
    if case == "unknown":
        review["extra"] = []
    elif case == "boolean":
        review["version"] = True
    elif case == "collision":
        review["skills"][1]["key"] = "help"
    elif case == "internal":
        review["skills"][1]["required_operations"] = ["staff_update"]
    elif case == "duplicate":
        review["skills"][0]["required_operations"] = ["options", "options"]
    else:
        review["tools"][0]["audience"] = "all"
    with pytest.raises(OperationalModelValidationError, match="profile_review"):
        compile_canonical_manifest(manifest=raw)


def test_staged_action_cannot_be_made_automatic():
    """Preserve the minimum review level requested by the App."""
    from app.agentive.services.profile_capability_settings import validate_modes
    from app.api.errors import BadRequestError
    from app.services.profile_capability_review import review_declarations

    review = _review_manifest()["app"]["profile_review"]
    del review["operations"][0]["agent_invocation"]
    rows = {row["key"]: row for row in review_declarations(review, reserved=set())}
    modes = dict.fromkeys(rows, "review")
    validate_modes(rows, modes)
    with pytest.raises(BadRequestError, match="requires review"):
        validate_modes(rows, {**modes, "save_label": "standing"})
