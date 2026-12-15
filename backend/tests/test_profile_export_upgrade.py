"""Historical exposure metadata must permit safe replacement, never execution."""

from copy import deepcopy

import pytest

from app.exceptions import OperationalModelValidationError
from app.services.application_definitions import preview_three_way_package_upgrade
from app.services.operational_model_runtime import compile_canonical_manifest
from app.services.profile_exports import compile_profile_upgrade_baseline, export_rows


def manifests():
    old = {
        "operational_model_schema_version": 2,
        "scope": "app",
        "app": {
            "tracks": [],
            "profile_exports": {"version": 0, "retired_contract": {"label": "old"}},
        },
    }
    new = deepcopy(old)
    new["app"]["profile_exports"] = {"version": 1, "operations": [], "skills": []}
    return old, new


def test_replaced_metadata_does_not_block_upgrade_or_become_a_permission():
    old, new = manifests()
    baseline = compile_profile_upgrade_baseline(manifest=old)
    assert baseline["app"]["profile_exports"] == old["app"]["profile_exports"]
    with pytest.raises(OperationalModelValidationError):
        compile_canonical_manifest(manifest=old)
    with pytest.raises(ValueError):
        export_rows(baseline["app"]["profile_exports"], [], [], [])
    result = preview_three_way_package_upgrade(
        base_package_manifest=old, effective_manifest=old, incoming_package_manifest=new
    )
    assert result["status"] == "ready" and not result["conflicts"]


def test_local_metadata_conflicts_are_not_discarded():
    old, new = manifests()
    changed = deepcopy(old)
    changed["app"]["profile_exports"]["retired_contract"]["label"] = "local"
    result = preview_three_way_package_upgrade(
        base_package_manifest=old,
        effective_manifest=changed,
        incoming_package_manifest=new,
    )
    assert result["conflicts"]


def test_incoming_metadata_remains_strict():
    old, new = manifests()
    new["app"]["profile_exports"]["unexpected"] = True
    with pytest.raises(OperationalModelValidationError):
        preview_three_way_package_upgrade(
            base_package_manifest=old,
            effective_manifest=old,
            incoming_package_manifest=new,
        )
