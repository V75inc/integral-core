"""Workspace-scoped admitted package inventory and revocation guards."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.models.nodes import App, OperationalModel
from app.services.library_package_visibility import visible_library_model
from app.services.workspace_permissions import can_access_workspace


def _app_label(app: App) -> str:
    return str(getattr(app, "name", "") or getattr(app, "default_name", "") or app.id)


def _admitted_metadata(model: OperationalModel) -> dict[str, Any]:
    return dict(getattr(model, "metadata", None) or {})


async def installed_apps_for_package(
    *, library_id: str, workspace_id: str
) -> list[App]:
    """Return active workspace Apps still bound to this admitted library package."""
    found: dict[str, App] = {}
    for field in ("installed_from_library_id", "library_merge_source_id"):
        candidates = await App.find({f"context.{field}": library_id})
        for app in candidates:
            if str(getattr(app, "workspace_id", "") or "") != workspace_id:
                continue
            if str(getattr(app, "lifecycle_state", "") or "") == "uninstalled":
                continue
            found[app.id] = app
    return sorted(found.values(), key=_app_label)


def _requires_app_keys(model: OperationalModel) -> list[str]:
    manifest = getattr(model, "manifest", None) or {}
    app = manifest.get("app") if isinstance(manifest, dict) else None
    if isinstance(app, dict):
        for key in ("requires_apps", "requires_packages"):
            rows = app.get(key)
            if isinstance(rows, list):
                return [
                    str(row.get("key") or row.get("slug") or "")
                    for row in rows
                    if isinstance(row, dict) and not row.get("optional")
                ]
    rows = manifest.get("requires_apps") if isinstance(manifest, dict) else None
    if isinstance(rows, list):
        return [
            str(row.get("key") or row.get("slug") or "")
            for row in rows
            if isinstance(row, dict) and not row.get("optional")
        ]
    return []


async def dependent_library_models(
    *,
    slug: str,
    workspace_id: str,
    user_id: str,
    exclude_id: str,
) -> list[OperationalModel]:
    """Return visible library models that require ``slug`` (excluding ``exclude_id``)."""
    candidates = await OperationalModel.find({"context.library_package": True})
    dependents: list[OperationalModel] = []
    for model in candidates:
        if model.id == exclude_id:
            continue
        metadata = _admitted_metadata(model)
        owner = str(
            metadata.get("workspace_id") or getattr(model, "workspace_id", "") or ""
        )
        if owner not in ("", workspace_id):
            continue
        if slug not in _requires_app_keys(model):
            continue
        if await visible_library_model(model.id, workspace_id, user_id=user_id):
            dependents.append(model)
    return dependents


async def admitted_package_rows(
    *, user_id: str, workspace_id: str
) -> list[dict[str, Any]]:
    """Build inventory rows for portable ZIP admissions in one workspace."""
    role = await can_access_workspace(user_id, workspace_id)
    can_revoke = role in {"owner", "admin"}
    candidates = await OperationalModel.find({"context.library_package": True})
    rows: list[dict[str, Any]] = []
    for model in candidates:
        metadata = _admitted_metadata(model)
        if metadata.get("admitted_from") != "portable_zip":
            continue
        if str(metadata.get("workspace_id") or "") != workspace_id:
            continue
        current = await visible_library_model(model.id, workspace_id, user_id=user_id)
        if current is None:
            continue
        slug = str(metadata.get("slug") or "")
        installed = await installed_apps_for_package(
            library_id=model.id, workspace_id=workspace_id
        )
        dependents = await dependent_library_models(
            slug=slug,
            workspace_id=workspace_id,
            user_id=user_id,
            exclude_id=model.id,
        )
        bundle_dir = Path(str(metadata.get("bundle_dir_path") or ""))
        blocker = ""
        if installed:
            blocker = "installed_apps"
        elif dependents:
            blocker = "dependent_models"
        elif not can_revoke:
            blocker = "not_owner_or_admin"
        rows.append(
            {
                "id": model.id,
                "slug": slug,
                "name": str(getattr(model, "name", "") or slug),
                "version": str(getattr(model, "version", "") or ""),
                "fingerprint": str(metadata.get("bundle_fingerprint") or ""),
                "bundle_dir_path": str(bundle_dir) if bundle_dir else "",
                "bundle_exists": bool(str(bundle_dir) and bundle_dir.is_dir()),
                "signature_verified": metadata.get("signature_verified") is not False,
                "signature_reason": str(metadata.get("signature_reason") or ""),
                "admitted_unsigned": bool(metadata.get("admitted_unsigned")),
                "admitted_by": str(metadata.get("admitted_by") or ""),
                "admitted_at": str(metadata.get("admitted_at") or ""),
                "installed_apps": [
                    {"id": app.id, "name": _app_label(app)} for app in installed
                ],
                "dependent_models": [
                    {
                        "id": dep.id,
                        "name": str(getattr(dep, "name", "") or ""),
                        "version": str(getattr(dep, "version", "") or ""),
                    }
                    for dep in dependents
                ],
                "can_remove": bool(can_revoke and not installed and not dependents),
                "block_reason": blocker,
            }
        )
    rows.sort(key=lambda row: (row["name"].casefold(), row["version"]))
    return rows
