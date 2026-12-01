"""The operator review command prepares artifacts without admitting packages."""

import hashlib
import json

import pytest

from app.api.errors import BadRequestError
from app.cli import main
from app.schemas.portable_transfer import PackagePayload, PortableApp, PortableArchive
from app.services.portable_archive import encode_archive
from app.services.portable_package import fingerprint_members, member_prefix_for_slug
from app.services.portable_package_review import prepare_package_review


@pytest.fixture
def portable_package_archive(tmp_path):
    files = {}
    packages = []
    apps = []
    for slug in ("notes", "tasks"):
        prefix = member_prefix_for_slug(slug)
        files[prefix + "operational-model.yaml"] = (
            f"package:\n  slug: {slug}\n".encode()
        )
        files[prefix + "README.md"] = f"Review {slug}".encode()
        files[prefix + "signature.bin"] = b"signature-fixture"
        packages.append(
            PackagePayload(
                slug=slug,
                member_prefix=prefix,
                version="1.0.0",
                fingerprint=fingerprint_members(files, prefix),
            )
        )
        apps.append(PortableApp(ref=slug, name=slug.capitalize(), package_slug=slug))
    descriptor = PortableArchive(
        version=2, mode="configuration", kind="app", apps=apps, packages=packages
    )
    path = tmp_path / "transfer.integral.zip"
    path.write_bytes(encode_archive(descriptor.wire_dict(), files))
    return path, files, packages


def test_review_multiple_packages(portable_package_archive, tmp_path, capsys):
    archive, files, packages = portable_package_archive
    output = tmp_path / "review"
    assert main(["portable-package-review", str(archive), "--output", str(output)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["archive_sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()
    assert result["review_directory"] == str(output.resolve())
    assert result["packages"] == [
        {"slug": p.slug, "version": p.version, "fingerprint": p.fingerprint}
        for p in packages
    ]
    assert {
        f.relative_to(output).as_posix(): f.read_bytes()
        for f in output.rglob("*")
        if f.is_file()
    } == {key.removeprefix("package/"): data for key, data in files.items()}


def test_review_does_not_overwrite(portable_package_archive, tmp_path):
    archive, _, _ = portable_package_archive
    output = tmp_path / "existing"
    output.mkdir()
    existing = output / "notes.txt"
    existing.write_text("existing operator work")
    assert main(["portable-package-review", str(archive), "--output", str(output)]) == 1
    assert list(output.iterdir()) == [existing]
    assert existing.read_text() == "existing operator work"


def test_review_uses_separate_directory(
    portable_package_archive, tmp_path, monkeypatch
):
    archive, _, _ = portable_package_archive
    packages = tmp_path / "serving-packages"
    packages.mkdir()
    monkeypatch.setenv("INTEGRAL_PACKAGE_PATHS", str(packages))
    output = packages / "review"
    assert main(["portable-package-review", str(archive), "--output", str(output)]) == 1
    assert list(packages.iterdir()) == []


def test_declarative_archive_needs_no_package_review(tmp_path):
    archive = tmp_path / "transfer.integral.zip"
    descriptor = PortableArchive(
        mode="configuration", kind="app", apps=[PortableApp(ref="app", name="App")]
    )
    archive.write_bytes(encode_archive(descriptor.wire_dict(), {}))
    output = tmp_path / "review"
    with pytest.raises(BadRequestError, match="does not contain"):
        prepare_package_review(archive, output)
    assert not output.exists()
