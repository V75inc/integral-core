"""Unit tests for workspace-approved ZIP package admission helpers."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.api.errors import BadRequestError
from app.services import portable_package_admission as admission


def test_admission_is_enabled_by_default(monkeypatch):
    monkeypatch.delenv(admission.ADMISSION_ENABLED_ENV, raising=False)
    assert admission.workspace_package_admission_enabled() is True


def test_admission_can_be_disabled(monkeypatch):
    monkeypatch.setenv(admission.ADMISSION_ENABLED_ENV, "0")
    assert admission.workspace_package_admission_enabled() is False


def test_unsigned_packages_require_explicit_flag(monkeypatch):
    monkeypatch.delenv(admission.ALLOW_UNSIGNED_ENV, raising=False)
    assert admission.allow_unsigned_packages() is False
    monkeypatch.setenv(admission.ALLOW_UNSIGNED_ENV, "1")
    assert admission.allow_unsigned_packages() is True


def test_extract_package_members_rejects_traversal(tmp_path):
    payload = SimpleNamespace(slug="example-app", member_prefix="package/example-app/")
    files = {
        "package/example-app/operational-model.yaml": b"package: {slug: example-app}\n",
        "package/example-app/../../../escape.py": b"x",
    }
    with pytest.raises(BadRequestError):
        admission._extract_package_members(payload=payload, files=files, root=tmp_path)


def test_extract_package_members_keeps_bundle_shape(tmp_path):
    payload = SimpleNamespace(slug="example-app", member_prefix="package/example-app/")
    files = {
        "package/example-app/operational-model.yaml": b"package: {slug: example-app}\n",
        "package/example-app/tools/run.py": b"async def run(input, ctx):\n    return {}\n",
        "package/example-app/signature.bin": b"sig",
    }
    bundle, written = admission._extract_package_members(
        payload=payload, files=files, root=tmp_path
    )
    assert bundle == tmp_path / "example-app"
    assert set(written) == {"operational-model.yaml", "tools/run.py", "signature.bin"}
    assert (bundle / "tools" / "run.py").is_file()
    assert (bundle / "signature.bin").read_bytes() == b"sig"


def test_signature_verdict_marks_missing_signature_unsigned(tmp_path, monkeypatch):
    monkeypatch.delenv("INTEGRAL_OPERATIONAL_MODEL_PUBKEY", raising=False)
    monkeypatch.delenv("INTEGRAL_PLUGIN_PUBKEY", raising=False)
    bundle = tmp_path / "example-app"
    (bundle / "tools").mkdir(parents=True)
    (bundle / "tools" / "run.py").write_text("x = 1\n")
    verified, reason, unsigned = admission._signature_verdict(bundle, ships_python=True)
    assert verified is False
    assert unsigned is True
    assert reason == "missing_signature.bin"


def test_signature_verdict_marks_no_pubkey_unsigned(tmp_path, monkeypatch):
    monkeypatch.delenv("INTEGRAL_OPERATIONAL_MODEL_PUBKEY", raising=False)
    monkeypatch.delenv("INTEGRAL_PLUGIN_PUBKEY", raising=False)
    bundle = tmp_path / "example-app"
    bundle.mkdir()
    (bundle / "signature.bin").write_bytes(b"sig")
    verified, reason, unsigned = admission._signature_verdict(bundle, ships_python=True)
    assert verified is False
    assert unsigned is True
    assert reason == "no_pubkey"
