"""Actual signed installed App to an authenticated private synthetic public read.

No deployed visitor host, App handler, user record access, effect or owner
credential is lent to the synthetic requester. The approved literal projection
is the entire callable capability.
"""

import pytest
import yaml
from nacl.encoding import Base64Encoder
from nacl.signing import SigningKey
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness.step_persistence import InMemoryStepStore

from app.agentive.harness.contracts import HarnessExecutionScope
from app.agentive.harness.runtime import build_native_runtime
from app.agentive.services import profile_management
from app.agentive.services.connection_profiles import ProfileDenied
from app.agentive.services.installed_static_preview import open_installed_static_preview
from app.models.edges import IS_MEMBER_OF
from app.models.nodes import Policy, Workspace
from app.schemas.agentive.connection_profiles import InstalledStaticReadPreview
from app.services.access_delegation import current_definition
from app.services.app_lifecycle import install_app
from app.services.app_operations.registry import get_app_operation
from app.services.operational_model_loader import (
    load_library_operational_models_with_issues,
)
from app.services.operational_model_signature import compute_bundle_payload
from tests.fixtures.library_models import publish_library_spec

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]

ROOT = "/api/workspace/agent-profiles"
PREVIEW = ROOT + "/installed-static-read-preview"
CANDIDATES = ROOT + "/installed-static-read-candidates"


def _read(key, audience, text):
    return {
        "key": key,
        **({"audience": audience} if audience else {}),
        "name": key.replace("_", " ").capitalize(),
        "description": "Read the approved synthetic App information.",
        "text": text,
    }


STATIC = [
    _read("public_faq", "public", "Synthetic showroom open weekdays."),
    _read("hybrid_hours", "hybrid", "Synthetic reception hours 9 to 5."),
    _read("internal_note", "internal", "Synthetic internal-only note."),
    _read("legacy_note", None, "Synthetic legacy internal note."),
    _read("other_public", "public", "Synthetic unselected public information."),
]


def _ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def _signed_app(
    tmp_path,
    monkeypatch,
    review=None,
    *,
    exports=None,
    slug="synthetic-static-information",
    extra=None,
    signing_key=None,
    files=None,
):
    bundle = tmp_path / slug
    bundle.mkdir()
    manifest = {
        "integral_operational_model_version": 3,
        "scope": "app",
        "package": {
            "slug": slug,
            "version": "1.0.0",
            "name": "Synthetic static information",
            "class": "community_app",
            "trust_tier": "trusted",
        },
        "app": {
            "tracks": [
                {
                    "key": "notes",
                    "name": "Private notes",
                    "description": "An ordinary private fixture track not accessible through the literal published App information capability.",
                    "entry_types": [{"key": "note", "name": "Note"}],
                    "views": [
                        {
                            "key": "notes-feed",
                            "name": "Notes",
                            "view_type": "feed",
                            "entry_type_keys": ["note"],
                            "default_entry_type": "note",
                        }
                    ],
                }
            ],
            "static_reads": STATIC,
        },
    }
    if exports is not None:
        manifest["app"]["profile_exports"] = exports
    if extra:
        manifest["app"].update(extra)
    if review is not None:
        manifest["app"]["profile_review"] = review
    (bundle / "operational-model.yaml").write_text(yaml.safe_dump(manifest))
    for dest, content in (files or {}).items():
        target = bundle / dest
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    key = signing_key or SigningKey.generate()
    (bundle / "signature.bin").write_bytes(
        key.sign(compute_bundle_payload(bundle)).signature
    )
    monkeypatch.setenv(
        "INTEGRAL_OPERATIONAL_MODEL_PUBKEY",
        key.verify_key.encode(encoder=Base64Encoder).decode(),
    )
    monkeypatch.setenv("INTEGRAL_PACKAGE_PATHS", str(tmp_path))
    monkeypatch.setenv("INTEGRAL_CORE_ONLY", "0")
    specs, issues = load_library_operational_models_with_issues(
        package_paths=[tmp_path], core_only=False, verify_signatures=True
    )
    assert not issues, issues
    spec = next(item for item in specs if item.slug == slug)
    assert spec.signature_verified and spec.signature_reason == "valid"
    return spec


async def _setup(client, user, tmp_path, monkeypatch, review=None, **kwargs):
    workspace = _ok(
        await client.post("/api/workspaces", json={"name": "Synthetic installed read"})
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    library = await publish_library_spec(
        _signed_app(tmp_path, monkeypatch, review, **kwargs)
    )
    installed = await install_app(
        workspace_id=workspace,
        library_cp_id=library.id,
        actor_id=user.id,
        include_seed_data=False,
    )
    app = installed["app_id"]
    _, definition = await current_definition(app)
    assert {
        read["key"]
        for read in definition["context"]["canonical_manifest"]["app"]["static_reads"]
    } == {item["key"] for item in STATIC}
    before = _ok(await client.get(ROOT, headers=headers))
    assert before["public_capability_mode"] == "text_only"
    assert before["catalogue"]["public"] == {}
    saved = _ok(
        await client.put(
            ROOT + "/draft",
            headers=headers,
            json={
                "key": "public",
                "expected_revision": before["revision"],
                "draft": {
                    **before["profiles"]["public"]["draft"],
                    "name": "Synthetic visitor preview",
                    "tools": [],
                },
            },
        )
    )
    published = _ok(
        await client.post(
            ROOT + "/publish",
            headers=headers,
            json={"key": "public", "expected_revision": saved["revision"]},
        )
    )
    return workspace, headers, app, published["revision"]


@pytest.mark.asyncio
async def test_signed_installed_app_static_read_in_private_public_native_preview(
    authenticated_client,
    test_user,
    second_user,
    second_user_client,
    tmp_path,
    monkeypatch,
):
    """Verify the approved static projection remains separate from live Apps."""
    client = authenticated_client
    workspace, headers, app, revision = await _setup(
        client, test_user, tmp_path, monkeypatch
    )
    request = {
        "key": "public",
        "expected_revision": revision,
        "app_id": app,
        "selected_keys": ["public_faq", "hybrid_hours"],
    }
    config = await profile_management.record(workspace)
    identity = profile_management.current_public_profile_service_identity(
        config, "public", config.profiles["public"]["published"]["version"]
    )
    assert identity is not None and config.public_web_chat == {}
    assert config.profiles["public"]["published"]["tools"] == []
    assert await profile_management.catalogue(test_user.id, workspace, "public") == {}
    for read in STATIC:
        assert get_app_operation(workspace, app, read["key"]) is None

    candidate_request = {
        key: request[key] for key in ("key", "expected_revision", "app_id")
    }
    candidates = _ok(
        await client.post(CANDIDATES, headers=headers, json=candidate_request)
    )
    assert candidates == {
        "state": "candidates",
        "preview_only": True,
        "live_activation_supported": False,
        "profile_key": "public",
        "app_id": app,
        "revision": revision,
        "published_version": config.profiles["public"]["published"]["version"],
        "candidates": [
            {key: item[key] for key in ("key", "name", "description", "audience")}
            for item in STATIC
            if item.get("audience") in {"public", "hybrid"}
        ],
    }
    assert all("text" not in item for item in candidates["candidates"])
    assert identity.identity_id not in str(candidates)
    assert await profile_management.catalogue(test_user.id, workspace, "public") == {}
    assert (await profile_management.record(workspace)).revision == revision

    review = _ok(await client.post(PREVIEW, headers=headers, json=request))
    assert review["state"] == "review_required"
    assert review["preview_only"] and not review["live_activation_supported"]
    assert {item["key"] for item in review["selected_reads"]} == set(
        request["selected_keys"]
    )
    assert identity.identity_id not in str(review)
    confirmed = {**request, "review_fingerprint": review["review_fingerprint"]}
    changed = await client.post(
        PREVIEW, headers=headers, json={**confirmed, "selected_keys": ["other_public"]}
    )
    assert changed.status_code == 400
    result = _ok(await client.post(PREVIEW, headers=headers, json=confirmed))
    assert result == {
        "state": "preview_complete",
        "preview_only": True,
        "live_activation_supported": False,
        "outputs": {
            "public_faq": {"text": STATIC[0]["text"]},
            "hybrid_hours": {"text": STATIC[1]["text"]},
        },
    }

    # Actual native Harness execution on the same installed, reviewed projection.
    binding = await open_installed_static_preview(
        test_user.id, workspace, InstalledStaticReadPreview.model_validate(confirmed)
    )
    assert binding.principal_id not in {test_user.id, identity.identity_id}
    assert set(binding.declarations) == set(request["selected_keys"])
    grant = await binding.executor.current_grant(
        binding.connection_id, binding.principal_id, binding.session
    )
    assert grant.service_principal_id == identity.identity_id
    scope = binding.bind_scope(
        HarnessExecutionScope(
            tenant_id=workspace,
            workspace_id=workspace,
            principal_id=binding.principal_id,
            thread_id="synthetic-private-preview",
            session_id="synthetic-private-preview",
            run_id="synthetic-run",
            permission_revision="1",
            capability_version="1",
        )
    )
    model = TestModel()
    agent, _ = build_native_runtime(
        model=model,
        instructions="Read the approved synthetic App information.",
        tools=[],
        scope=scope,
        agent_name="synthetic-installed-read",
        step_store_backend=InMemoryStepStore(),
        connection_profile=binding,
    )
    response = await agent.run(
        "What are the approved hours?", conversation_id="synthetic-private-preview"
    )
    assert {
        tool.name for tool in model.last_model_request_parameters.function_tools
    } == set(request["selected_keys"])
    assert STATIC[0]["text"] in str(response.output)
    assert STATIC[1]["text"] in str(response.output)
    assert STATIC[2]["text"] not in str(response.output)
    assert STATIC[4]["text"] not in str(response.output)

    # Ordinary owner and selected capability policy: unselected and internal
    # entries do not become part of this public preview.
    for keys in (["internal_note"], ["legacy_note"], []):
        denied = await client.post(
            PREVIEW, headers=headers, json={**request, "selected_keys": keys}
        )
        assert denied.status_code == 400
    await second_user.connect(
        await Workspace.get(workspace), edge=IS_MEMBER_OF, role="member"
    )
    denied = await second_user_client.post(PREVIEW, headers=headers, json=confirmed)
    assert denied.status_code == 403
    denied_candidates = await second_user_client.post(
        CANDIDATES, headers=headers, json=candidate_request
    )
    assert denied_candidates.status_code == 403
    unchanged = await profile_management.record(workspace)
    assert unchanged.revision == revision and unchanged.public_web_chat == {}
    assert unchanged.profiles == config.profiles
    assert not await Policy.find(
        {
            "subject_kind": "agent",
            "subject_id": config.profiles["public"]["service_principal_id"],
        }
    )

    # Ordinary republication withdraws the prior reviewed preview scope.
    settings = _ok(await client.get(ROOT, headers=headers))
    saved = _ok(
        await client.put(
            ROOT + "/draft",
            headers=headers,
            json={
                "key": "public",
                "expected_revision": settings["revision"],
                "draft": {
                    **settings["profiles"]["public"]["draft"],
                    "name": "Revised preview",
                },
            },
        )
    )
    _ok(
        await client.post(
            ROOT + "/publish",
            headers=headers,
            json={"key": "public", "expected_revision": saved["revision"]},
        )
    )
    with pytest.raises(ProfileDenied):
        await binding.current()
    stale = await client.post(PREVIEW, headers=headers, json=confirmed)
    assert stale.status_code == 400
    stale_candidates = await client.post(
        CANDIDATES, headers=headers, json=candidate_request
    )
    assert stale_candidates.status_code == 400
    assert (await profile_management.record(workspace)).public_web_chat == {}


async def test_signed_owner_review_settings(
    authenticated_client,
    test_user,
    tmp_path,
    monkeypatch,
    second_user_client,
):
    """Save, reload and revoke exact rules on a published isolated profile."""
    from app.agentive.services.profile_capability_settings import automatic_literals
    from app.api.errors import InsufficientPermissionsError
    from app.schemas.agentive.connection_profiles import InstalledStaticReadCandidates

    client = authenticated_client
    ws, h, app, r = await _setup(client, test_user, tmp_path, monkeypatch)
    route = ROOT + "/capability-settings"
    base = {"key": "public", "app_id": app, "expected_revision": r}
    page = _ok(await client.post(route, headers=h, json=base))
    assert page["activation_supported"] is False and page["state"] == "unset"
    assert {c["key"]: c["mode"] for c in page["candidates"]} == {
        "public_faq": "off",
        "hybrid_hours": "off",
        "other_public": "off",
    }
    modes = {"public_faq": "standing", "hybrid_hours": "review", "other_public": "off"}
    command = dict(**base, source_fingerprint=page["source_fingerprint"], modes=modes)
    denied = await second_user_client.put(route, headers=h, json=command)
    assert denied.status_code in (400, 403, 404)
    for change in (
        {"source_fingerprint": "0" * 64},
        {"modes": {**modes, "internal_note": "standing"}},
        {"modes": {"public_faq": "standing"}},
        {"modes": {**modes, "hybrid_hours": "other"}},
    ):
        assert (
            await client.put(route, headers=h, json={**command, **change})
        ).status_code == 400
    result = _ok(await client.put(route, headers=h, json=command))
    assert result["revision"] == r + 1
    assert (
        result["catalogue"]["public"] == {}
        and "capability_review_settings" not in result
    )
    assert (await client.put(route, headers=h, json=command)).status_code == 400
    base.update(expected_revision=r + 1)
    page = _ok(await client.post(route, headers=h, json=base))
    assert page["state"] == "saved"
    assert {c["key"]: c["mode"] for c in page["candidates"]} == modes
    _, keys, rev = await automatic_literals(
        test_user.id, ws, InstalledStaticReadCandidates(**base)
    )
    assert keys == {"public_faq"} and rev == r + 1
    from app.agentive.services.installed_static_preview import open_saved_literal_check

    binding = await open_saved_literal_check(
        test_user.id, ws, InstalledStaticReadCandidates(**base)
    )
    assert set(binding.declarations) == keys
    from app.agentive.services.profile_principals import current_principal
    from app.services.change_event_logger import get_change_event_logger

    config = await profile_management.record(ws)
    profile_user = await current_principal(config, "public", config.profiles["public"])
    channel = await profile_management.live_public_service_identity(
        config, "public", page["published_version"]
    )
    assert page["profile_name"] == "Synthetic visitor preview"
    assert profile_user and not profile_user.user_id
    grant = await binding.executor.current_grant(
        binding.connection_id, binding.principal_id, binding.session
    )
    assert (
        grant.service_principal_id
        == grant.review_policy.service_principal_id
        == profile_user.id
    )
    assert profile_user.id not in {
        test_user.id,
        channel.identity_id,
        binding.principal_id,
    }
    assert (
        config.capability_review_settings["public"][app]["subject"] == profile_user.id
    )
    assert profile_user.id not in str(page)

    async def invoke(key):
        return await binding.executor.execute(
            binding.connection_id, binding.principal_id, binding.session, key, {}
        )

    with monkeypatch.context() as context:
        context.setattr(
            "app.services.change_event.is_change_event_enabled", lambda: False
        )
        with pytest.raises(ProfileDenied, match="audit unavailable"):
            await invoke("public_faq")
    assert await invoke("public_faq") == {"text": STATIC[0]["text"]}
    for name in ("hybrid_hours", "other_public", "internal_note"):
        with pytest.raises(ProfileDenied):
            await invoke(name)

    result = _ok(
        await client.put(
            route,
            headers=h,
            json={**command, **base, "modes": dict.fromkeys(modes, "off")},
        )
    )
    base.update(expected_revision=r + 2)
    with pytest.raises(ProfileDenied):
        await invoke("public_faq")
    with pytest.raises(InsufficientPermissionsError):
        await automatic_literals(
            test_user.id, ws, InstalledStaticReadCandidates(**base)
        )
    assert result["profiles"]["public"]["published"]["tools"] == []
    assert await Policy.find({"workspace_id": ws}) == []
    from jvspatial.core.context import get_default_context

    events = await get_default_context().database.find(
        "object",
        {
            "entity": "OperationEventOutbox",
            "context.event.resource_id": ws,
            "context.event.after.profile_capability_review": "public",
        },
    )
    assert len(events) == 2
    by_revision = {
        e["context"]["event"]["after"]["configuration_revision"]: e["context"]["event"]
        for e in events
    }
    assert by_revision[r + 1]["after"]["modes"] == modes
    assert by_revision[r + 1]["actor_kind"] == "human"
    assert by_revision[r + 1]["after"]["profile_principal_id"] == profile_user.id
    entries = await get_change_event_logger().find_after_checkpoint(limit=100)
    facts = [
        e.log_data
        for e in entries
        if e.log_data.get("actor_id") == profile_user.id
        and e.log_data.get("message") == "tool.invoke"
    ]
    assert len(facts) == 1
    event = facts[0]
    assert event["actor_kind"] == "agent" and event["actor_capability"] == "public_faq"
    assert event["workspace_id"] == ws and event["details"]["app_id"] == app
    assert event["details"]["issuer"] == by_revision[r + 1]["actor_id"]
    assert event["details"]["session_scope"] == binding.session.scope_key
    assert STATIC[0]["text"] not in str(event)

    assert by_revision[r + 2]["before"]["modes"] == modes
    assert set(by_revision[r + 2]["after"]["modes"].values()) == {"off"}


async def test_signed_tool_skill_rules_without_runtime_registration(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    """Choose a signed proposed command and dependent skill without enabling either."""
    from tests.test_profile_capability_review import _app

    client = authenticated_client
    review = {"version": 1, **_app()["app"]}
    workspace, headers, app, revision = await _setup(
        client, test_user, tmp_path, monkeypatch, review
    )
    endpoint = ROOT + "/capability-settings"
    req = {"key": "public", "app_id": app, "expected_revision": revision}
    page = _ok(await client.post(endpoint, headers=headers, json=req))
    rows = {row["key"]: row for row in page["candidates"]}
    assert set(rows) == {
        "public_faq",
        "other_public",
        "hybrid_hours",
        "options",
        "choose",
        "finish",
        "save_label",
    }
    declarations = ROOT + "/public-app-declarations"
    draft = {"app_id": app, "expected_revision": revision}
    metadata = _ok(await client.post(declarations, headers=headers, json=draft))
    assert set(metadata) == {"app_id", "revision", "activation_supported", "candidates"}
    assert metadata["activation_supported"] is False
    assert {row["key"] for row in metadata["candidates"]} == set(rows)
    for row in metadata["candidates"]:
        assert set(row) == {"key", "name", "dependencies", "type", "audience"}
        assert row["audience"] in ("public", "hybrid")
    for invalid in (req, {**draft, "expected_revision": revision + 1}):
        assert (
            await client.post(declarations, headers=headers, json=invalid)
        ).status_code == 400
    assert rows["finish"]["dependencies"] == ["choose", "save_label"]
    assert (
        rows["save_label"]["type"] == "direct"
        and rows["options"]["audience"] == "hybrid"
    )
    modes = dict.fromkeys(rows, "standing")
    data = {**req, "source_fingerprint": page["source_fingerprint"], "modes": modes}
    for key in ("options", "choose", "save_label"):
        for mode in ("off", "review"):
            invalid = {**data, "modes": {**modes, key: mode}}
            assert (
                await client.put(endpoint, headers=headers, json=invalid)
            ).status_code == 400
    for invalid in (
        {"options": "finish"},
        {"choose": "options"},
        {"unknown": "finish"},
    ):
        assert (
            await client.put(
                endpoint, headers=headers, json={**data, "within_skill": invalid}
            )
        ).status_code == 400
    boundaries = {"choose": "finish", "options": "choose", "save_label": "finish"}
    data["within_skill"] = boundaries
    result = _ok(await client.put(endpoint, headers=headers, json=data))
    req["expected_revision"] = result["revision"]
    saved = _ok(await client.post(endpoint, headers=headers, json=req))
    assert saved["within_skill"] == boundaries
    old_request = {**data, **req}
    del old_request["within_skill"]
    assert (
        await client.put(endpoint, headers=headers, json=old_request)
    ).status_code == 400
    assert all(row["mode"] == "standing" for row in saved["candidates"])
    assert saved["activation_supported"] is False
    assert result["catalogue"]["public"] == {}
    assert get_app_operation(workspace, app, "save_label") is None

    draft = _ok(
        await client.put(
            ROOT + "/draft",
            headers=headers,
            json={
                "key": "public",
                "expected_revision": result["revision"],
                "draft": {
                    **result["profiles"]["public"]["draft"],
                    "name": "Revised rules",
                },
            },
        )
    )
    published = _ok(
        await client.post(
            ROOT + "/publish",
            headers=headers,
            json={"key": "public", "expected_revision": draft["revision"]},
        )
    )
    req["expected_revision"] = published["revision"]
    stale = _ok(await client.post(endpoint, headers=headers, json=req))
    assert (
        stale["state"] == "stale"
        and stale["source_fingerprint"] != page["source_fingerprint"]
    )
    assert all(row["mode"] == "off" for row in stale["candidates"])
    assert (
        await client.put(endpoint, headers=headers, json={**data, **req})
    ).status_code == 400


async def test_bound_profile_actor_save_invoke_withdraw(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    """One persisted actor + one non-login profile principal through existing private reads."""
    from app.agentive.services.installed_static_preview import open_saved_literal_check
    from app.agentive.services.managed_operation_actor import private_actor_binding
    from app.agentive.services.profile_capability_settings import (
        reviewed_operation_identity,
    )
    from app.api.errors import InsufficientPermissionsError
    from app.config import settings
    from app.schemas.agentive.connection_profiles import InstalledStaticReadCandidates
    from app.services.change_event_logger import get_change_event_logger
    from tests.test_profile_capability_review import _app

    client = authenticated_client
    ws, h, app, revision = await _setup(
        client, test_user, tmp_path, monkeypatch, {"version": 1, **_app()["app"]}
    )
    flag = "INTEGRAL_MANAGED_PROFILE_ACTOR_WORKSPACE_ALLOWLIST"
    monkeypatch.setattr(settings, flag, (ws,))
    route = ROOT + "/capability-settings"
    actor_route = ROOT + "/operation-actors"
    params = dict(app_id=app, key="public", expected_revision=revision)
    modes = dict(
        public_faq="standing",
        hybrid_hours="standing",
        other_public="off",
        options="standing",
        choose="standing",
        finish="standing",
        save_label="standing",
    )

    async def page():
        return _ok(await client.post(route, headers=h, json=params))

    async def change(path):
        state = _ok(
            await client.post(
                actor_route + path,
                headers=h,
                json={
                    "key": "public",
                    "expected_revision": params["expected_revision"],
                },
            )
        )
        params["expected_revision"] = state["revision"]
        return state

    first = await page()
    assert (
        await client.put(
            route,
            headers=h,
            json={
                **params,
                "source_fingerprint": first["source_fingerprint"],
                "modes": modes,
            },
        )
    ).status_code == 400
    assert (await change("/provision"))["actors"]["public"]["state"] == "provisioned"
    prepared = await page()
    assert prepared["source_fingerprint"] != first["source_fingerprint"]
    saved = _ok(
        await client.put(
            route,
            headers=h,
            json={
                **params,
                "source_fingerprint": prepared["source_fingerprint"],
                "modes": modes,
            },
        )
    )
    params["expected_revision"] = saved["revision"]
    cfg = await profile_management.record(ws)
    actor = cfg.managed_operation_actor_identities["public"]
    user = cfg.profiles["public"]["service_principal_id"]
    record = cfg.capability_review_settings["public"][app]
    assert actor["profile_principal_id"] == user == record["subject"]
    assert user not in (test_user.id, actor["identity_id"])
    assert record["issuer"] == test_user.id
    assert await private_actor_binding(cfg, "public") == (True, record["actor_binding"])
    checked = await page()
    assert checked["state"] == "saved" and checked["activation_supported"] is False
    for secret in (user, actor["identity_id"], record["actor_binding"]):
        assert secret not in str(checked) and secret not in str(saved)

    async def open_check():
        return await open_saved_literal_check(
            test_user.id, ws, InstalledStaticReadCandidates(**params)
        )

    async def journal_identity(key):
        return await reviewed_operation_identity(
            test_user.id,
            ws,
            InstalledStaticReadCandidates(**params),
            operation_key=key,
            idempotency_key="review-one",
        )

    identity = await journal_identity("save_label")
    assert identity.principal_id == actor["identity_id"]
    assert identity.app_id == app and identity.workspace_id == ws
    assert identity == await journal_identity("save_label")
    for key in ("finish", "other_public", "internal_note"):
        with pytest.raises(InsufficientPermissionsError):
            await journal_identity(key)

    bound = await open_check()

    async def invoke(key):
        return await bound.executor.execute(
            bound.connection_id, bound.principal_id, bound.session, key, {}
        )

    for key in ("public_faq", "hybrid_hours"):
        assert (await invoke(key))["text"]
    for key in ("internal_note", "other_public"):
        with pytest.raises(ProfileDenied):
            await invoke(key)
    events = await get_change_event_logger().find_after_checkpoint(limit=100)
    facts = [
        e.log_data
        for e in events
        if e.log_data.get("actor_id") == user
        and e.log_data.get("message") == "tool.invoke"
    ]
    assert len(facts) == 2
    assert all(
        fact["details"]["actor_binding"] == record["actor_binding"]
        and fact["details"]["issuer"] == test_user.id
        for fact in facts
    )
    monkeypatch.setattr(settings, flag, ())
    assert (await page())["state"] == "stale"
    with pytest.raises(ProfileDenied):
        await invoke("public_faq")
    monkeypatch.setattr(settings, flag, (ws,))
    assert (await change("/revoke"))["actors"]["public"]["state"] == "revoked"
    assert (await page())["state"] == "stale"
    with pytest.raises(ProfileDenied):
        await invoke("hybrid_hours")

    with pytest.raises(InsufficientPermissionsError):
        await open_check()
    with pytest.raises(InsufficientPermissionsError):
        await journal_identity("save_label")
    monkeypatch.setattr(settings, flag, ())
    assert (await page())["state"] == "stale"
    assert (
        saved["catalogue"]["public"] == {}
        and await Policy.find({"workspace_id": ws}) == []
    )
