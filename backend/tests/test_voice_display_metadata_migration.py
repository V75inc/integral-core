"""Ordinary configuration compatibility and display-enrollment regression."""

from copy import deepcopy

import pytest
import yaml
from pydantic import ValidationError

from app.agentive.tooling.catalogue import build_voice_quick_read_catalogue
from app.agentive.tooling.manifest import DEFAULT_MANIFEST_PATH, load_manifest
from scripts.migrate_voice_quick_read_manifest import migrate


def test_legacy_custom_manifest_migrates_without_changing_other_semantics(
    tmp_path, monkeypatch
):
    current = yaml.safe_load(DEFAULT_MANIFEST_PATH.read_text())
    legacy = deepcopy(current)
    count = 0
    for domain in legacy["domains"].values():
        for tool in domain.get("tools") or []:
            if meta := tool.get("voice_quick_read"):
                meta["label_field"] = meta.pop("display_key")
                count += 1

    assert count > 0
    legacy_path = tmp_path / "legacy.yaml"
    legacy_path.write_text(yaml.safe_dump(legacy))
    monkeypatch.setenv("INTEGRAL_TOOL_MANIFEST", str(legacy_path))
    with pytest.raises(ValidationError):
        load_manifest()

    migrated, changed = migrate(legacy)
    assert changed == count
    assert migrated == current
    assert legacy == yaml.safe_load(legacy_path.read_text())
    migrated_path = tmp_path / "migrated.yaml"
    migrated_path.write_text(yaml.safe_dump(migrated))
    monkeypatch.setenv("INTEGRAL_TOOL_MANIFEST", str(migrated_path))
    canonical = load_manifest(DEFAULT_MANIFEST_PATH)
    assert load_manifest() == canonical
    assert set(build_voice_quick_read_catalogue()) == {
        "integral_list_apps",
        "integral_list_tracks",
        "integral_list_workspaces",
    }


def test_migration_rejects_mixed_spellings_and_preserves_input():
    manifest = {
        "domains": {
            "fixture": {
                "tools": [
                    {
                        "voice_quick_read": {
                            "label_field": "name",
                            "display_key": "name",
                        }
                    }
                ]
            }
        }
    }
    before = deepcopy(manifest)
    with pytest.raises(ValueError, match="Mixed"):
        migrate(manifest)
    assert manifest == before


def test_migration_cli_refuses_overwrite_and_keeps_source(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    script = (
        Path(__file__).resolve().parents[1]
        / "scripts/migrate_voice_quick_read_manifest.py"
    )
    source = tmp_path / "source.yaml"
    target = tmp_path / "target.yaml"
    original = (
        "domains: {fixture: {tools: [{voice_quick_read: {label_field: name}}]}}\n"
    )
    source.write_text(original)
    target.write_text("existing destination")
    failed = subprocess.run(
        [sys.executable, str(script), str(source), str(target)],
        capture_output=True,
        text=True,
    )
    assert failed.returncode != 0
    assert source.read_text() == original
    assert target.read_text() == "existing destination"

    fresh = tmp_path / "new.yaml"
    subprocess.run([sys.executable, str(script), str(source), str(fresh)], check=True)
    assert source.read_text() == original
    assert yaml.safe_load(fresh.read_text()) == {
        "domains": {
            "fixture": {"tools": [{"voice_quick_read": {"display_key": "name"}}]}
        }
    }
