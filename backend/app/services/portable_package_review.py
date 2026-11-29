"""Offline preparation of portable App package candidates for operator review."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
from pathlib import Path, PureWindowsPath
from unicodedata import normalize

from app.api.errors import BadRequestError
from app.services.package_paths import resolve_package_paths
from app.services.portable_archive import MAX_ARCHIVE_BYTES
from app.services.portable_transfer import read_archive


def _review_path(name: str) -> str:
    """Return a portable comparison key for a package member path."""
    parts = name.split("/")
    for part in parts:
        if (
            part.endswith((".", " "))
            or any(char in '<>:"|?*' for char in part)
            or part.casefold() == "__pycache__"
            or PureWindowsPath(part).is_reserved()
            or any(ord(char) < 32 for char in part)
        ):
            raise BadRequestError(message="Package has a non-portable file name")
    return "/".join(normalize("NFC", part).casefold() for part in parts)


def prepare_package_review(archive_path: Path, output: Path) -> dict:
    """Write exact package bytes into a new, private review directory.

    This operation neither loads package code nor admits any package. The
    operator must review the resulting artifact and use normal host admission.
    """
    with archive_path.open("rb") as source:
        raw = source.read(MAX_ARCHIVE_BYTES + 1)
    archive, files = asyncio.run(read_archive(raw))
    if not archive.packages:
        raise BadRequestError(message="Archive does not contain a packaged App")

    output = output.expanduser().absolute()
    resolved = output.resolve()
    if any(
        resolved.is_relative_to(root.resolve())
        or root.resolve().is_relative_to(resolved)
        for root in resolve_package_paths()
    ):
        raise BadRequestError(
            message="Package review must use a separate directory outside package paths"
        )

    # Check names before creating the review directory. Distinct files may
    # otherwise refer to the same destination on case-insensitive platforms.
    paths: dict[str, bytes] = {}
    spellings: dict[str, str] = {}
    for payload in archive.packages:
        for name, data in files.items():
            if not name.startswith(payload.member_prefix):
                continue
            relative = name.removeprefix("package/")
            parts = relative.split("/")
            for index in range(1, len(parts) + 1):
                prefix = "/".join(parts[:index])
                key = _review_path(prefix)
                if spellings.setdefault(key, prefix) != prefix:
                    raise BadRequestError(message="Package has overlapping file names")
            paths[relative] = data

    output.mkdir(mode=0o700)
    try:
        for relative, data in paths.items():
            target = output / relative
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with target.open("xb") as destination:
                destination.write(data)
    except Exception:
        shutil.rmtree(output)
        raise

    return {
        "archive_sha256": hashlib.sha256(raw).hexdigest(),
        "review_directory": str(resolved),
        "packages": [
            {
                "slug": payload.slug,
                "version": payload.version,
                "fingerprint": payload.fingerprint,
            }
            for payload in archive.packages
        ],
    }
