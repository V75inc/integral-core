"""Functional declaration vocabulary tests; no grants or runtime admission."""

import pytest

from app.services.capability_audiences import (
    CapabilityAudienceError,
    allows_context,
    declared_contexts,
    normalize_audience,
    validate_skill_audiences,
)


@pytest.mark.parametrize(
    "declaration, expected, internal, public",
    [
        ({}, "internal", True, False),
        ({"audience": "internal"}, "internal", True, False),
        ({"audience": "public"}, "public", False, True),
        ({"audience": "hybrid"}, "hybrid", True, True),
    ],
)
def test_exact_context_vocabulary_does_not_rewrite_declaration(
    declaration, expected, internal, public
):
    original = dict(declaration)
    assert normalize_audience(declaration) == expected
    assert allows_context(declaration, "internal") is internal
    assert allows_context(declaration, "public") is public
    assert declaration == original


@pytest.mark.parametrize("value", ["", None, "staff", "Hybrid", [], True])
def test_invalid_explicit_audience_is_not_a_legacy_omission(value):
    with pytest.raises(CapabilityAudienceError):
        normalize_audience({"audience": value})


def _skill(audience, operations=(), skills=()):
    return {
        "audience": audience,
        "required_operations": list(operations),
        "required_skills": list(skills),
    }


def test_author_declared_compatible_direct_and_indirect_skill_dependencies():
    operations = {
        "shared_catalogue": {"audience": "hybrid"},
        "visitor_inquiry": {"audience": "public"},
        "staff_lookup": {},
    }
    skills = {
        "legacy": {},
        "shared": _skill("hybrid", ["shared_catalogue"]),
        "visitor": _skill("public", ["visitor_inquiry"], ["shared"]),
        "staff": _skill("internal", ["staff_lookup"], ["shared"]),
        "instructions": _skill("public"),
    }
    assert validate_skill_audiences(operations, skills) == {
        "legacy": frozenset({"internal"}),
        "shared": frozenset({"internal", "public"}),
        "visitor": frozenset({"public"}),
        "staff": frozenset({"internal"}),
        "instructions": frozenset({"public"}),
    }


@pytest.mark.parametrize(
    "skill_audience, operation_audience",
    [
        ("hybrid", "public"),
        ("hybrid", "internal"),
        ("public", "internal"),
        ("internal", "public"),
    ],
)
def test_incompatible_explicit_declaration_never_downgrades(
    skill_audience, operation_audience
):
    with pytest.raises(CapabilityAudienceError, match="incompatible"):
        validate_skill_audiences(
            {"quote": {"audience": operation_audience}},
            {"prepare": _skill(skill_audience, ["quote"])},
        )


def test_indirect_dependency_cannot_broaden_its_audience():
    with pytest.raises(CapabilityAudienceError, match="incompatible"):
        validate_skill_audiences(
            {"staff_quote": {}},
            {
                "staff": _skill("internal", ["staff_quote"]),
                "visitor": _skill("public", [], ["staff"]),
            },
        )


@pytest.mark.parametrize(
    "declaration",
    [
        {"audience": "public"},
        {"audience": "hybrid", "required_operations": []},
        {"audience": "public", "required_skills": []},
        {
            **_skill("hybrid", ["quote"]),
            "tools_required": ["unresolved_tool"],
        },
        {**_skill("public"), "kind": "custom"},
    ],
)
def test_explicit_public_or_hybrid_requires_determinate_dependencies(declaration):
    with pytest.raises(CapabilityAudienceError, match="determinate"):
        validate_skill_audiences({}, {"prepare": declaration})


def test_required_references_are_exact_and_must_resolve():
    with pytest.raises(CapabilityAudienceError, match="Unknown required App operation"):
        validate_skill_audiences({}, {"prepare": _skill("public", ["quote"])})
    with pytest.raises(CapabilityAudienceError, match="Unknown required App skill"):
        validate_skill_audiences({}, {"prepare": _skill("public", [], ["absent"])})
    with pytest.raises(CapabilityAudienceError, match="Cyclic"):
        validate_skill_audiences(
            {}, {"a": _skill("hybrid", [], ["b"]), "b": _skill("hybrid", [], ["a"])}
        )


def test_legacy_omission_stays_internal_even_with_unknown_tool_metadata():
    assert validate_skill_audiences(
        {}, {"legacy": {"tools_required": ["old_tool"]}}
    ) == {"legacy": declared_contexts({})}


def _manifest():
    return {
        "operational_model_schema_version": 2,
        "scope": "app",
        "package": {"name": "Audience fixture", "slug": "audience-fixture"},
        "app": {
            "operations": [
                {
                    "key": "lookup",
                    "name": "Lookup",
                    "kind": "read",
                    "handler_ref": "tools.lookup:read",
                }
            ],
            "skills": [{"key": "help", "prompt_template": "skills/help/SKILL.md"}],
        },
    }


def test_existing_manifest_omission_retains_legacy_compilation():
    from app.services.operational_model_compile import compile_canonical_manifest

    manifest = _manifest()
    canonical = compile_canonical_manifest(manifest=manifest)
    assert "audience" not in canonical["app"]["operations"][0]
    assert "audience" not in canonical["app"]["skills"][0]
    assert normalize_audience(canonical["app"]["operations"][0]) == "internal"
    assert compile_canonical_manifest(manifest=canonical) == canonical


@pytest.mark.parametrize("section", ["operations", "skills"])
@pytest.mark.parametrize("value", ["internal", "public", "hybrid"])
def test_compiler_does_not_admit_audience_it_cannot_enforce_yet(section, value):
    from app.exceptions import OperationalModelValidationError
    from app.services.operational_model_compile import compile_canonical_manifest

    manifest = _manifest()
    manifest["app"][section][0]["audience"] = value
    with pytest.raises(
        OperationalModelValidationError, match="explicit capability audience authoring"
    ):
        compile_canonical_manifest(manifest=manifest)


def test_compiler_rejects_invalid_metadata_instead_of_silently_ignoring_it():
    from app.exceptions import OperationalModelValidationError
    from app.services.operational_model_compile import compile_canonical_manifest

    manifest = _manifest()
    manifest["app"]["operations"][0]["audience"] = None
    with pytest.raises(OperationalModelValidationError, match="Capability audience"):
        compile_canonical_manifest(manifest=manifest)


def test_v3_app_authoring_does_not_drop_explicit_audience():
    from app.exceptions import OperationalModelValidationError
    from app.services.operational_model_compile import compile_canonical_manifest
    from app.services.operational_model_loader import _assemble_manifest

    manifest = _manifest()
    manifest.pop("operational_model_schema_version")
    manifest["integral_operational_model_version"] = 3
    manifest["app"]["skills"][0]["audience"] = "public"
    with pytest.raises(
        OperationalModelValidationError, match="explicit capability audience authoring"
    ):
        compile_canonical_manifest(manifest=_assemble_manifest(manifest))


def test_inline_workspace_app_reports_unsupported_audience_at_compile_time():
    from app.exceptions import OperationalModelValidationError
    from app.services.operational_model_compile import compile_canonical_manifest

    manifest = _manifest()
    manifest["app"]["operations"][0]["audience"] = "hybrid"
    workspace = {
        "operational_model_schema_version": 2,
        "scope": "workspace",
        "package": {"name": "Workspace fixture"},
        "workspace": {"apps": [{"slug": "audience-fixture", "profile": manifest}]},
    }
    with pytest.raises(
        OperationalModelValidationError, match="explicit capability audience authoring"
    ):
        compile_canonical_manifest(manifest=workspace)


@pytest.mark.parametrize("example", ["reference-review-queue", "asset-register"])
def test_independent_existing_app_artifacts_keep_legacy_audience(example):
    from pathlib import Path

    import yaml

    from app.services.operational_model_compile import compile_canonical_manifest
    from app.services.operational_model_loader import _assemble_manifest

    source = Path(__file__).resolve().parents[2] / "examples" / example
    manifest = yaml.safe_load((source / "operational-model.yaml").read_text())
    canonical = compile_canonical_manifest(manifest=_assemble_manifest(manifest))
    for section in ("operations", "skills"):
        for declaration in canonical["app"][section]:
            assert "audience" not in declaration
            assert normalize_audience(declaration) == "internal"
    assert compile_canonical_manifest(manifest=canonical) == canonical
