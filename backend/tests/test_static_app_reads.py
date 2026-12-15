"""A literal App authoring contract never registers executable capabilities."""

import pytest

from app.services.operational_model_compile import compile_canonical_manifest
from app.services.static_app_reads import parse_static_app_reads


def manifest(reads):
    return {
        "operational_model_schema_version": 2,
        "scope": "app",
        "app": {"static_reads": reads},
    }


BASE = {
    "key": "faq",
    "name": "FAQ",
    "description": "Read approved information.",
    "text": "Synthetic fixed information.",
}


def test_static_read_authoring_roundtrips_without_operation_registration():
    result = compile_canonical_manifest(manifest=manifest([BASE]))
    reads = result["app"]["static_reads"]
    assert reads[0]["audience"] == "internal"
    assert reads[0]["kind"] == "read"
    assert not result["app"]["operations"] and not result["app"]["queries"]
    assert compile_canonical_manifest(manifest=result)["app"]["static_reads"] == reads


@pytest.mark.parametrize("audience", ["public", "hybrid", "internal"])
def test_exact_audience_is_preserved(audience):
    (item,) = parse_static_app_reads([{**BASE, "audience": audience}])
    assert item.audience == audience


@pytest.mark.parametrize(
    "changes",
    [
        {"audience": "unknown"},
        {"kind": "execute"},
        {"handler_ref": "tool:call"},
        {"required_skills": []},
        {"text": "{{settings.some_value}}"},
        {"text": "<b>HTML</b>"},
        {"input_schema": {"type": "object"}},
    ],
)
def test_nonliteral_or_executable_declarations_rejected(changes):
    with pytest.raises(ValueError):
        parse_static_app_reads([{**BASE, **changes}])


def test_duplicate_key_and_oversized_text_rejected():
    with pytest.raises(ValueError):
        parse_static_app_reads([BASE, BASE])
    with pytest.raises(ValueError):
        parse_static_app_reads([{**BASE, "text": "a" * 1201}])


def test_static_content_requires_valid_signature_even_without_code(
    tmp_path, monkeypatch
):
    import yaml
    from nacl.encoding import Base64Encoder
    from nacl.signing import SigningKey

    from app.services.operational_model_loader import (
        load_library_operational_models_with_issues,
    )
    from app.services.operational_model_signature import compute_bundle_payload

    slug = "synthetic-static-document"
    bundle = tmp_path / slug
    bundle.mkdir()
    raw = {
        "integral_operational_model_version": 3,
        "scope": "app",
        "package": {
            "slug": slug,
            "name": "Synthetic static document",
            "version": "1.0.0",
            "class": "community_app",
        },
        "app": {"static_reads": [{**BASE, "audience": "public"}]},
    }
    (bundle / "operational-model.yaml").write_text(yaml.safe_dump(raw))
    signing = SigningKey.generate()
    monkeypatch.setenv(
        "INTEGRAL_OPERATIONAL_MODEL_PUBKEY",
        signing.verify_key.encode(encoder=Base64Encoder).decode(),
    )
    specs, issues = load_library_operational_models_with_issues(
        package_paths=[tmp_path], core_only=False, verify_signatures=True
    )
    assert not any(spec.slug == slug for spec in specs)
    assert any(
        issue.slug == slug and issue.code == "signature_verification_failed"
        for issue in issues
    )
    (bundle / "signature.bin").write_bytes(
        signing.sign(compute_bundle_payload(bundle)).signature
    )
    specs, issues = load_library_operational_models_with_issues(
        package_paths=[tmp_path], core_only=False, verify_signatures=True
    )
    assert not any(issue.slug == slug for issue in issues)
    admitted = [spec for spec in specs if spec.slug == slug]
    assert len(admitted) == 1
    assert admitted[0].signature_reason == "valid"
    assert not admitted[0].ships_python
