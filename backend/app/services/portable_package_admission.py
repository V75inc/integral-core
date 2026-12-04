"""Workspace-approved admission of packaged App runtimes from a portable ZIP."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from app.api.errors import BadRequestError, InsufficientPermissionsError
from app.local_runtime import default_home
from app.models.nodes import OperationalModel
from app.services.operational_model_loader import (
    load_library_operational_models_with_issues,
)
from app.services.operational_model_signature import verify_bundle_signature
from app.services.portable_archive import _safe_name

logger = logging.getLogger(__name__)

SIGNATURE_FILENAME = "signature.bin"
ALLOW_UNSIGNED_ENV = "INTEGRAL_ALLOW_UNSIGNED_PACKAGES"
ADMISSION_ENABLED_ENV = "PORTABLE_ALLOW_WORKSPACE_PACKAGE_ADMISSION"


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def workspace_package_admission_enabled() -> bool:
    """Workspace-owner ZIP admission is on by default; operators can disable it."""
    return _truthy(os.environ.get(ADMISSION_ENABLED_ENV, "1"))


def allow_unsigned_packages() -> bool:
    """Whether operators permit admitting unsigned executable packages."""
    return _truthy(os.environ.get(ALLOW_UNSIGNED_ENV))


def workspace_admitted_packages_root(workspace_id: str) -> Path:
    """On-disk root for packages admitted into a workspace."""
    return default_home() / "workspaces" / workspace_id / "admitted-packages"


def _bundle_is_executable(manifest: dict[str, Any], ships_python: bool) -> bool:
    app = manifest.get("app") or {}
    return bool(ships_python or app.get("ui_components"))


def _extract_package_members(
    *, payload: Any, files: dict[str, bytes], root: Path
) -> tuple[Path, list[str]]:
    """Write only the payload's members beneath root/<slug>/; decoded archive is already safe."""
    prefix = payload.member_prefix
    if not prefix.endswith("/"):
        prefix += "/"
    bundle_dir = root / payload.slug
    bundle_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for name, data in files.items():
        if not name.startswith(prefix):
            continue
        relative = name[len(prefix) :]
        if not relative or not _safe_name(relative):
            raise BadRequestError(message="Invalid package member path")
        target = bundle_dir / PurePosixPath(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written.append(relative)
    if "operational-model.yaml" not in written:
        raise BadRequestError(
            message=f"Package {payload.slug!r} is missing operational-model.yaml"
        )
    return bundle_dir, written


def _signature_verdict(
    bundle_dir: Path, *, ships_python: bool
) -> tuple[bool, str, bool]:
    """Return (verified, reason, unsigned) for an extracted executable bundle."""
    signature_path = bundle_dir / SIGNATURE_FILENAME
    pubkey = os.environ.get("INTEGRAL_OPERATIONAL_MODEL_PUBKEY") or os.environ.get(
        "INTEGRAL_PLUGIN_PUBKEY"
    )
    if signature_path.exists() and pubkey:
        result = verify_bundle_signature(bundle_dir, pubkey)
        return bool(result.verified), result.reason, False
    reason = "missing_signature.bin" if not signature_path.exists() else "no_pubkey"
    return False, reason, True


async def _existing_library_model(
    *, user_id: str, workspace_id: str, payload: Any
) -> OperationalModel | None:
    from app.services.library_package_visibility import visible_library_model

    candidates = await OperationalModel.find(
        {
            "context.library_package": True,
            "context.metadata.slug": payload.slug,
        }
    )
    exact: list[OperationalModel] = []
    same_version: list[OperationalModel] = []
    for candidate in candidates:
        metadata = dict(candidate.metadata or {})
        if str(candidate.version or "") != str(payload.version or ""):
            continue
        if metadata.get("workspace_id") not in (None, "", workspace_id):
            continue
        current = await visible_library_model(
            candidate.id, workspace_id, user_id=user_id
        )
        if current is None:
            continue
        if metadata.get("bundle_fingerprint") == payload.fingerprint:
            exact.append(current)
        else:
            same_version.append(current)
    if exact:
        # Prefer a workspace-private copy over a platform copy.
        exact.sort(
            key=lambda model: (
                0
                if dict(model.metadata or {}).get("workspace_id") == workspace_id
                else 1
            )
        )
        return exact[0]
    if same_version:
        raise BadRequestError(
            message=(
                f"Package {payload.slug!r} {payload.version} is already admitted "
                "with a different fingerprint. Export and admit the same build."
            )
        )
    return None


async def _create_private_model(
    *,
    user_id: str,
    workspace_id: str,
    spec: Any,
    metadata: dict[str, Any],
) -> OperationalModel:
    from app.services.library_model_creation import create_private_library_model

    now = datetime.now(timezone.utc).isoformat()
    scope = str((spec.manifest or {}).get("scope") or "app")
    model = await create_private_library_model(
        user_id=user_id,
        workspace_id=workspace_id,
        name=spec.name,
        version=spec.version,
        manifest=spec.manifest,
        scope=scope,
        status="published",
        published_at=now,
        description=spec.description,
        created_at=now,
        updated_at=now,
    )
    merged = dict(model.metadata or {})
    merged.update(metadata)
    model.metadata = merged
    await model.save()
    return model


async def admit_packages_from_archive(
    *,
    user_id: str,
    workspace_id: str,
    data: bytes,
    package_slugs: list[str] | None = None,
    confirm_executable_code: bool = False,
) -> dict[str, Any]:
    """Admit selected packages from a v2 archive into a workspace-scoped library."""
    from app.services.portable_transfer import read_archive
    from app.services.workspace_permissions import can_access_workspace

    if not confirm_executable_code:
        raise BadRequestError(
            message="Explicit confirmation is required before admitting package code"
        )
    if not workspace_package_admission_enabled():
        raise BadRequestError(
            message="Workspace package admission is disabled on this host"
        )
    role = await can_access_workspace(user_id, workspace_id)
    if role not in {"owner", "admin"}:
        raise InsufficientPermissionsError(
            message="Only a workspace owner or admin can admit package code"
        )

    archive, files = await read_archive(data)
    if not archive.packages:
        raise BadRequestError(message="This archive does not contain packaged Apps")

    selected = set(package_slugs or [payload.slug for payload in archive.packages])
    payloads = [payload for payload in archive.packages if payload.slug in selected]
    missing = selected - {payload.slug for payload in payloads}
    if missing:
        raise BadRequestError(
            message=f"Archive does not contain package(s): {', '.join(sorted(missing))}"
        )

    admitted: list[dict[str, Any]] = []
    temp_root = Path(
        tempfile.mkdtemp(prefix="integral-admit-", dir=str(default_home()))
    )
    try:
        for payload in payloads:
            bundle_dir, _ = _extract_package_members(
                payload=payload, files=files, root=temp_root
            )
            specs, issues = load_library_operational_models_with_issues(
                packages_root=temp_root,
                verify_signatures=False,
                core_only=False,
            )
            spec = next(
                (item for item in specs if str(item.slug) == str(payload.slug)), None
            )
            if spec is None:
                detail = "; ".join(issue.message for issue in issues[:3])
                raise BadRequestError(
                    message=(
                        f"Package {payload.slug!r} is invalid"
                        + (f": {detail}" if detail else "")
                    )
                )
            if str(spec.bundle_fingerprint) != str(payload.fingerprint):
                raise BadRequestError(
                    message=(
                        f"Package {payload.slug!r} fingerprint does not match the archive"
                    )
                )
            executable = _bundle_is_executable(spec.manifest, spec.ships_python)
            verified, reason, unsigned = _signature_verdict(
                bundle_dir, ships_python=bool(spec.ships_python)
            )
            if not verified and not unsigned:
                raise BadRequestError(
                    message=(
                        f"Package {payload.slug!r} signature verification failed "
                        f"({reason})"
                    )
                )
            if unsigned and executable and not allow_unsigned_packages():
                raise BadRequestError(
                    message=(
                        f"Package {payload.slug!r} is unsigned executable code. "
                        f"Set {ALLOW_UNSIGNED_ENV}=1 on this host to admit it."
                    )
                )

            existing = await _existing_library_model(
                user_id=user_id, workspace_id=workspace_id, payload=payload
            )
            version_dir = (
                workspace_admitted_packages_root(workspace_id)
                / payload.slug
                / f"{payload.version or '0.0.0'}-{payload.fingerprint[:16]}"
            )
            final_bundle = version_dir / payload.slug
            existing_metadata = dict(existing.metadata or {}) if existing else {}
            existing_unsigned = bool(existing_metadata.get("admitted_unsigned"))
            if existing is not None and not existing_unsigned and unsigned:
                raise BadRequestError(
                    message=(
                        f"Package {payload.slug!r} is already admitted as signed; "
                        "an unsigned archive cannot replace it."
                    )
                )
            if existing is not None:
                recorded = str(existing_metadata.get("bundle_dir_path") or "").strip()
                workspace_owned = existing_metadata.get("workspace_id") == workspace_id
                must_refresh = bool(
                    workspace_owned and existing_unsigned and verified
                ) or bool(workspace_owned and not recorded)
                if must_refresh:
                    if recorded:
                        final_bundle = Path(recorded)
                    version_dir.mkdir(parents=True, exist_ok=True)
                    if final_bundle.exists():
                        shutil.rmtree(final_bundle)
                    shutil.move(str(bundle_dir), str(final_bundle))
                elif recorded and Path(recorded).is_dir():
                    final_bundle = Path(recorded)
                elif workspace_owned:
                    version_dir.mkdir(parents=True, exist_ok=True)
                    if final_bundle.exists():
                        shutil.rmtree(final_bundle)
                    shutil.move(str(bundle_dir), str(final_bundle))
                else:
                    # Platform copy is already admitted; reuse it without mutation.
                    final_bundle = Path(recorded) if recorded else final_bundle
            else:
                version_dir.mkdir(parents=True, exist_ok=True)
                if final_bundle.exists():
                    shutil.rmtree(final_bundle)
                shutil.move(str(bundle_dir), str(final_bundle))

            metadata = {
                "slug": payload.slug,
                "version": payload.version,
                "bundle_dir_path": str(final_bundle),
                "bundle_fingerprint": payload.fingerprint,
                "signature_verified": bool(verified),
                "signature_reason": reason,
                "admitted_unsigned": bool(unsigned),
                "ships_python": bool(spec.ships_python),
                "admitted_from": "portable_zip",
                "admitted_by": user_id,
                "admitted_at": datetime.now(timezone.utc).isoformat(),
                "workspace_id": workspace_id,
                "archive_sha256": hashlib.sha256(data).hexdigest(),
            }
            if existing is None:
                existing = await _create_private_model(
                    user_id=user_id,
                    workspace_id=workspace_id,
                    spec=spec,
                    metadata=metadata,
                )
            elif dict(existing.metadata or {}).get("workspace_id") == workspace_id:
                merged = dict(existing.metadata or {})
                merged.update(metadata)
                existing.metadata = merged
                await existing.save()
            admitted.append(
                {
                    "slug": payload.slug,
                    "version": payload.version,
                    "library_id": existing.id,
                    "fingerprint": payload.fingerprint,
                    "signature_verified": bool(verified),
                    "admitted_unsigned": bool(unsigned),
                }
            )
            logger.info(
                "Admitted package %s %s for workspace %s by %s (unsigned=%s)",
                payload.slug,
                payload.version,
                workspace_id,
                user_id,
                unsigned,
            )
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)

    return {"ok": True, "admitted": admitted}
