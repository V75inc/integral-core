"""Real signed App/profile lifecycle, read-only authority authoring preview."""

import pytest
import yaml
from nacl.encoding import Base64Encoder
from nacl.signing import SigningKey

from app.agentive.services import profile_management
from app.models.edges import IS_MEMBER_OF
from app.models.nodes import Policy, Workspace
from app.services.app_lifecycle import install_app
from app.services.operational_model_loader import (
    load_library_operational_models_with_issues,
)
from app.services.operational_model_signature import compute_bundle_payload
from tests.fixtures.library_models import publish_library_spec

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]
ROOT = "/api/workspace/agent-profiles"
PREVIEW = ROOT + "/operation-provisioning-preview"


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


QUOTE_FIELDS = [
    {"key": "sku", "name": "SKU", "type": "text"},
    {"key": "quantity", "name": "Quantity", "type": "number"},
    {"key": "unit", "name": "Selling unit", "type": "text"},
    {"key": "contact", "name": "Contact email", "type": "text"},
]
FIELDS = {
    "sku": "SYN-042",
    "quantity": 12,
    "unit": "case",
    "contact": "test-customer@example.test",
}


def _signed_quote_app(tmp_path, monkeypatch, *, mode="direct"):
    slug = "synthetic-reviewed-quote"
    bundle = tmp_path / slug
    bundle.mkdir()
    (bundle / "tools").mkdir()
    (bundle / "tools" / "actions.py").write_text(
        "async def file_quote(payload, ctx):\n"
        "    raise RuntimeError('Review-only fixture — no effect')\n"
    )
    schema = {
        "type": "object",
        "properties": {
            "draft_id": {"type": "string"},
            "sku": {"type": "string", "minLength": 1},
            "quantity": {"type": "integer", "minimum": 1},
            "unit": {"type": "string", "enum": ["case", "each"]},
            "contact": {"type": "string", "minLength": 1},
        },
        "required": ["draft_id", "sku", "quantity", "unit", "contact"],
        "additionalProperties": False,
    }
    manifest = {
        "integral_operational_model_version": 3,
        "scope": "app",
        "package": {
            "slug": slug,
            "version": "1.0.0",
            "name": "Synthetic quote review",
            "class": "community_app",
            "trust_tier": "trusted",
        },
        "app": {
            "tracks": [
                {
                    "key": "quotes",
                    "name": "Draft quotes",
                    "description": "Synthetic draft records for exact review qualification; the draft is not a submitted or filed quote.",
                    "entry_types": [
                        {
                            "key": "draft",
                            "name": "Draft",
                            "fields": [
                                *QUOTE_FIELDS,
                                {"key": "state", "name": "State", "type": "text"},
                            ],
                        }
                    ],
                    "views": [
                        {
                            "key": "draft-feed",
                            "name": "Draft quotes",
                            "view_type": "feed",
                            "entry_type_keys": ["draft"],
                            "default_entry_type": "draft",
                        }
                    ],
                }
            ],
            "tools": [
                {
                    "key": "file_quote",
                    "name": "File reviewed quote",
                    "handler_ref": "tools.actions:file_quote",
                    "parameters_schema": schema,
                }
            ],
            "operations": [
                {
                    "key": "file_quote",
                    "name": "File reviewed quote",
                    "kind": "execute",
                    "tool": "file_quote",
                    "policy_action": "entry.update",
                    "agent_invocation": mode,
                    "idempotency_key": "required",
                    "input_schema": schema,
                    "authorization": {
                        "version": 1,
                        "roles": ["filer"],
                        "targets": [{"input": "draft_id", "kind": "entry"}],
                        "mutations": [
                            {
                                "entry_type": "draft",
                                "kind": "update",
                                "fields": ["state"],
                            }
                        ],
                    },
                }
            ],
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
    assert spec.signature_verified
    return spec


async def _setup(client, user, tmp_path, monkeypatch, *, mode="direct"):
    workspace = ok(
        await client.post("/api/workspaces", json={"name": "Synthetic grant preview"})
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    library = await publish_library_spec(
        _signed_quote_app(tmp_path, monkeypatch, mode=mode)
    )
    installed = await install_app(
        workspace_id=workspace,
        library_cp_id=library.id,
        actor_id=user.id,
        include_seed_data=False,
    )
    settings = ok(await client.get(ROOT, headers=headers))
    saved = ok(
        await client.put(
            ROOT + "/draft",
            headers=headers,
            json={
                "key": "staff",
                "expected_revision": settings["revision"],
                "draft": {
                    **settings["profiles"]["staff"]["draft"],
                    "name": "Synthetic staff specialist",
                    "tools": [],
                },
            },
        )
    )
    published = ok(
        await client.post(
            ROOT + "/publish",
            headers=headers,
            json={
                "key": "staff",
                "expected_revision": saved["revision"],
                "offer_in_workspace_chat": True,
            },
        )
    )
    return workspace, headers, installed["app_id"], published["revision"]


async def _role(client, user, headers, app):
    return ok(
        await client.post(
            f"/api/apps/{app}/action-bindings",
            headers=headers,
            json={
                "subject_kind": "human",
                "subject_id": user.id,
                "role": "filer",
                "conditions": [],
            },
        )
    )


async def test_owner_previews_exact_operation_without_creating_policy(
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
        "expected_revision": revision,
        "key": "staff",
        "app_id": app,
        "operation_key": "file_quote",
    }
    # Workspace management alone isn't the declared App function role.
    assert (
        await client.post(PREVIEW, headers=headers, json=request)
    ).status_code == 403
    binding = await _role(client, test_user, headers, app)
    config = await profile_management.record(workspace)
    service_identity = config.profiles["staff"]["service_principal_id"]
    result = ok(await client.post(PREVIEW, headers=headers, json=request))
    assert result["state"] == "preview_only" and not result["activation_supported"]
    assert result["scope"] == f"app:{app}"
    assert result["action"] == f"app:{app}:file_quote"
    assert result["app_review_mode"] == "direct"
    assert (
        result["published_revision"] == config.profiles["staff"]["published"]["version"]
    )
    assert service_identity not in str(result)
    assert result == ok(await client.post(PREVIEW, headers=headers, json=request))
    after = await profile_management.record(workspace)
    assert after.revision == revision and after.public_web_chat == {}
    assert after.profiles == config.profiles
    assert not await Policy.find(
        {"subject_kind": "agent", "subject_id": service_identity}
    )

    await second_user.connect(
        await Workspace.get(workspace), edge=IS_MEMBER_OF, role="member"
    )
    assert (
        await second_user_client.post(PREVIEW, headers=headers, json=request)
    ).status_code == 403
    # Removing the issuer's existing App role invalidates another preview.
    assert ok(
        await client.delete(f"/api/action-bindings/{binding['id']}", headers=headers)
    ) == {"active": False}
    assert (
        await client.post(PREVIEW, headers=headers, json=request)
    ).status_code == 403
    assert not await Policy.find(
        {"subject_kind": "agent", "subject_id": service_identity}
    )


async def test_preview_preserves_staged_author_mode_and_current_staff_lifecycle(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    client = authenticated_client
    workspace, headers, app, revision = await _setup(
        client, test_user, tmp_path, monkeypatch, mode="staged"
    )
    await _role(client, test_user, headers, app)
    request = {
        "expected_revision": revision,
        "key": "staff",
        "app_id": app,
        "operation_key": "file_quote",
    }
    result = ok(await client.post(PREVIEW, headers=headers, json=request))
    assert result["app_review_mode"] == "staged"
    assert not result["activation_supported"]
    # Ordinary unavailable selections cannot create a preview.
    for changes in (
        {"expected_revision": revision - 1},
        {"operation_key": "not_declared"},
        {"key": "public"},
        {"scope": "*"},
    ):
        response = await client.post(
            PREVIEW, headers=headers, json={**request, **changes}
        )
        assert response.status_code == 400, response.text
    removed = ok(
        await client.put(
            ROOT + "/native-chat",
            headers=headers,
            json={"expected_revision": revision, "profiles": []},
        )
    )
    assert (
        await client.post(
            PREVIEW,
            headers=headers,
            json={**request, "expected_revision": removed["revision"]},
        )
    ).status_code == 400
    config = await profile_management.record(workspace)
    actor = config.profiles["staff"]["service_principal_id"]
    assert not await Policy.find({"subject_kind": "agent", "subject_id": actor})
    assert not config.public_web_chat
