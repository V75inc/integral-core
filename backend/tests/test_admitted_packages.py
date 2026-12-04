"""Tests for admitted-package inventory and revocation guards."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app.services import admitted_packages


def test_optional_requires_do_not_block_revocation():
    model = SimpleNamespace(
        manifest={
            "app": {
                "requires_apps": [
                    {"key": "tcs-crm", "optional": True},
                    {"key": "tcs-inventory", "optional": False},
                ]
            }
        }
    )
    assert admitted_packages._requires_app_keys(model) == ["tcs-inventory"]


def test_legacy_requires_apps_are_read():
    model = SimpleNamespace(
        manifest={"requires_apps": [{"key": "billing", "optional": False}]}
    )
    assert admitted_packages._requires_app_keys(model) == ["billing"]


def test_installed_apps_filters_workspace_and_uninstalled(monkeypatch):
    active = SimpleNamespace(
        id="n.WorkspaceApp.active",
        name="Active",
        workspace_id="ws-1",
        lifecycle_state="active",
        default_name="",
    )
    other = SimpleNamespace(
        id="n.WorkspaceApp.other",
        name="Other",
        workspace_id="ws-2",
        lifecycle_state="active",
        default_name="",
    )
    removed = SimpleNamespace(
        id="n.WorkspaceApp.removed",
        name="Removed",
        workspace_id="ws-1",
        lifecycle_state="uninstalled",
        default_name="",
    )

    async def fake_find(query):
        field = next(iter(query))
        if field.endswith("installed_from_library_id"):
            return [active, other, removed]
        return []

    monkeypatch.setattr(admitted_packages.App, "find", fake_find)
    rows = asyncio.run(
        admitted_packages.installed_apps_for_package(
            library_id="n.OperationalModel.pkg", workspace_id="ws-1"
        )
    )
    assert [row.id for row in rows] == ["n.WorkspaceApp.active"]
