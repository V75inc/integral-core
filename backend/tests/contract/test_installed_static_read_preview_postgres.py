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


def _signed_app(tmp_path, monkeypatch):
    slug = "synthetic-static-information"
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
    (bundle / "operational-model.yaml").write_text(yaml.safe_dump(manifest))
    key = SigningKey.generate()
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


async def _setup(client, user, tmp_path, monkeypatch):
    workspace = _ok(
        await client.post("/api/workspaces", json={"name": "Synthetic installed read"})
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    library = await publish_library_spec(_signed_app(tmp_path, monkeypatch))
    installed = await install_app(
        workspace_id=workspace,
        library_cp_id=library.id,
        actor_id=user.id,
        include_seed_data=False,
    )
    app = installed["app_id"]
    _, definition = await current_definition(app)
    assert set(
        read["key"]
        for read in definition["context"]["canonical_manifest"]["app"]["static_reads"]
    ) == {item["key"] for item in STATIC}
    before = _ok(await client.get(ROOT, headers=headers))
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
    assert set(
        tool.name for tool in model.last_model_request_parameters.function_tools
    ) == set(request["selected_keys"])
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
