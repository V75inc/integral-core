"""App installation, administrator review and published actor isolation."""

from copy import deepcopy

import pytest
from nacl.signing import SigningKey

from app.agentive.services import profile_management
from app.agentive.services.profile_principals import current_principal
from app.api.errors import BadRequestError
from app.services.app_lifecycle import (
    finalize_install,
    install_app,
    pause_app,
    resume_app,
    uninstall_app,
    update_app_from_library,
)
from app.services.operational_model_loader import (
    load_library_operational_models_with_issues,
)
from app.services.operational_model_signature import compute_bundle_payload
from app.services.workspace_permissions import can_access_workspace
from tests.contract.test_installed_static_read_preview_postgres import (
    ROOT,
    _ok,
    _signed_app,
)
from tests.fixtures.library_models import publish_library_spec

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]
TEMPLATE = {
    "key": "visitor",
    "revision": 1,
    "name": "Visitor guide",
    "audience": "public",
    "persona": "Answer visitor questions briefly.",
    "icon": "book",
    "requested_capabilities": {"synthetic-static-information": ["public_faq"]},
}


async def test_installs_create_distinct_inert_profiles(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    client = authenticated_client
    library = await publish_library_spec(
        _signed_app(tmp_path, monkeypatch, extra={"profile_templates": [TEMPLATE]})
    )
    actors = set()
    for label in ("Operations", "Support"):
        workspace = _ok(await client.post("/api/workspaces", json={"name": label}))[
            "workspace"
        ]["id"]
        headers = {"X-Integral-Scope": f"ws:{workspace}"}
        args = dict(
            workspace_id=workspace,
            actor_id=test_user.id,
            library_cp_id=library.id,
            include_seed_data=False,
        )
        installed = await install_app(**args)
        assert installed["status"] == "active"
        settings = _ok(await client.get(ROOT, headers=headers))
        [(key, item)] = [
            (k, v) for k, v in settings["profiles"].items() if v.get("template")
        ]
        assert (
            item["draft"]["persona"] == TEMPLATE["persona"] and "published" not in item
        )
        assert item["template"]["app_id"] == installed["app_id"]
        assert not settings["native_chat_profiles"] and not settings["bindings"]
        config = await profile_management.record(workspace)
        assert (
            not config.public_profile_service_identities
            and not config.profile_operation_grants
        )
        owner = config.profiles[key]["service_principal_id"]
        assert (
            owner not in actors
            and await can_access_workspace(owner, workspace) == "none"
        )
        actors.add(owner)
        assert not await current_principal(config, key, config.profiles[key])
        assert (await install_app(**args))["app_id"] == installed["app_id"]
        assert (
            _ok(await client.get(ROOT, headers=headers))["revision"]
            == settings["revision"]
        )
        body = {"key": key, "expected_revision": settings["revision"]}
        rejected = await client.put(
            ROOT + "/draft",
            headers=headers,
            json={**body, "draft": {**item["draft"], "audience": "staff"}},
        )
        assert rejected.status_code == 400
        edited = _ok(
            await client.put(
                ROOT + "/draft",
                headers=headers,
                json={**body, "draft": {**item["draft"], "name": label + " guide"}},
            )
        )
        published = _ok(
            await client.post(
                ROOT + "/publish",
                headers=headers,
                json={**body, "expected_revision": edited["revision"]},
            )
        )
        assert published["profiles"][key]["service_identity_ready"] is True
        assert published["profiles"][key]["published"]["name"] == label + " guide"
        candidates = _ok(
            await client.post(
                ROOT + "/installed-static-read-candidates",
                headers=headers,
                json={
                    **body,
                    "app_id": installed["app_id"],
                    "expected_revision": published["revision"],
                },
            )
        )
        assert [row["key"] for row in candidates["candidates"]] == ["public_faq"]
        config = await profile_management.record(workspace)
        assert (await current_principal(config, key, config.profiles[key])).id == owner
        assert not config.profile_operation_grants and not config.public_web_chat.get(
            "enabled"
        )
        await pause_app(app_id=installed["app_id"], actor_id=test_user.id)
        assert not await current_principal(config, key, config.profiles[key])
        await resume_app(app_id=installed["app_id"], actor_id=test_user.id)
        assert (await current_principal(config, key, config.profiles[key])).id == owner
        await uninstall_app(
            app_id=installed["app_id"], actor_id=test_user.id, archive=True
        )
        assert key not in _ok(await client.get(ROOT, headers=headers))["profiles"]


async def test_upgrade_preserves_edits_and_requires_review_for_new_scope(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    keypair = SigningKey.generate()
    client = authenticated_client
    ws = _ok(await client.post("/api/workspaces", json={"name": "Template upgrade"}))[
        "workspace"
    ]["id"]
    headers = {"X-Integral-Scope": f"ws:{ws}"}

    async def edition(number, templates):
        root = tmp_path / str(number)
        root.mkdir()
        spec = _signed_app(
            root,
            monkeypatch,
            extra={"profile_templates": templates},
            signing_key=keypair,
        )
        bundle = root / spec.slug
        manifest = bundle / "operational-model.yaml"
        manifest.write_text(
            manifest.read_text().replace("version: 1.0.0", f"version: {number}.0.0")
        )
        (bundle / "signature.bin").write_bytes(
            keypair.sign(compute_bundle_payload(bundle)).signature
        )
        specs, issues = load_library_operational_models_with_issues(
            package_paths=[root], core_only=False, verify_signatures=True
        )
        assert not issues
        return await publish_library_spec(
            next(row for row in specs if row.slug == spec.slug)
        )

    library = await edition(1, [TEMPLATE])
    installed = await install_app(
        workspace_id=ws,
        library_cp_id=library.id,
        actor_id=test_user.id,
        include_seed_data=False,
    )
    app = installed["app_id"]

    async def settings():
        return _ok(await client.get(ROOT, headers=headers))

    state = await settings()
    key = next(k for k, v in state["profiles"].items() if v.get("template"))

    async def save_name():
        state = await settings()
        return _ok(
            await client.put(
                ROOT + "/draft",
                headers=headers,
                json={
                    "key": key,
                    "expected_revision": state["revision"],
                    "draft": {
                        **state["profiles"][key]["draft"],
                        "name": "My local name",
                    },
                },
            )
        )

    state = await save_name()
    state = _ok(
        await client.post(
            ROOT + "/publish",
            headers=headers,
            json={"key": key, "expected_revision": state["revision"]},
        )
    )
    original = (await profile_management.record(ws)).profiles[key][
        "service_principal_id"
    ]
    changed = deepcopy(TEMPLATE)
    changed.update(
        revision=2, name="New package name", persona="Updated visitor guide."
    )
    changed["requested_capabilities"]["synthetic-static-information"].append(
        "other_public"
    )
    await edition(2, [changed])
    await update_app_from_library(app_id=app, actor_id=test_user.id)
    state = await settings()
    revised = state["profiles"][key]
    assert revised["draft"]["name"] == "My local name"
    assert revised["draft"]["persona"] == changed["persona"]
    assert (
        "published" not in revised and revised["template"]["defaults"]["revision"] == 2
    )
    config = await profile_management.record(ws)
    assert (
        config.profiles[key]["service_principal_id"] == original
        and not config.profile_operation_grants
    )
    await edition(3, [])
    await update_app_from_library(app_id=app, actor_id=test_user.id)
    assert key not in (await settings())["profiles"]


async def test_settings_pause_has_no_profile_until_finalized(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    client = authenticated_client
    workspace = _ok(
        await client.post("/api/workspaces", json={"name": "Pending install"})
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    library = await publish_library_spec(
        _signed_app(
            tmp_path,
            monkeypatch,
            extra={
                "profile_templates": [TEMPLATE],
                "settings_schema": {
                    "type": "object",
                    "properties": {"desk": {"type": "string"}},
                    "required": ["desk"],
                },
            },
        )
    )
    pending = await install_app(
        workspace_id=workspace,
        library_cp_id=library.id,
        actor_id=test_user.id,
        include_seed_data=False,
    )
    assert pending["status"] == "awaiting_settings"
    state = _ok(await client.get(ROOT, headers=headers))
    assert not any(item.get("template") for item in state["profiles"].values())
    active = await finalize_install(
        app_id=pending["app_id"],
        install_token=pending["install_token"],
        settings={"desk": "Visitor desk"},
        actor_id=test_user.id,
    )
    assert active["status"] == "active"
    state = _ok(await client.get(ROOT, headers=headers))
    [item] = [item for item in state["profiles"].values() if item.get("template")]
    assert item["template"]["app_id"] == pending["app_id"] and "published" not in item


async def test_unsigned_profile_only_package_cannot_create_drafts(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    client = authenticated_client
    workspace = _ok(
        await client.post("/api/workspaces", json={"name": "Unsigned package"})
    )["workspace"]["id"]
    spec = _signed_app(
        tmp_path,
        monkeypatch,
        extra={"static_reads": [], "profile_templates": [TEMPLATE]},
    )
    (tmp_path / spec.slug / "signature.bin").unlink()
    specs, issues = load_library_operational_models_with_issues(
        package_paths=[tmp_path], core_only=False, verify_signatures=True
    )
    assert not any(row.slug == spec.slug for row in specs)
    assert any(
        issue.slug == spec.slug and issue.code == "signature_verification_failed"
        for issue in issues
    )
    specs, issues = load_library_operational_models_with_issues(
        package_paths=[tmp_path], core_only=False, verify_signatures=False
    )
    library = await publish_library_spec(
        next(row for row in specs if row.slug == spec.slug)
    )
    with pytest.raises(BadRequestError, match="signed App package"):
        await install_app(
            workspace_id=workspace,
            library_cp_id=library.id,
            actor_id=test_user.id,
            include_seed_data=False,
        )
    state = _ok(await client.get(ROOT, headers={"X-Integral-Scope": f"ws:{workspace}"}))
    assert not any(item.get("template") for item in state["profiles"].values())
