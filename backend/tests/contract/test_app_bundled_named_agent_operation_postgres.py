"""Prove the existing App-bundled service actor and exact operation contract.

This is NOT a named managed-profile User, public capability, or Tris CRM
operation. It uses a separate, signed synthetic App artifact and the current
App-bound AgentConfig registration/ordinary policy APIs.
"""

import pytest
import yaml
from nacl.encoding import Base64Encoder
from nacl.signing import SigningKey

from app.agentive.nodes import AgentConfig
from app.api.errors import InsufficientPermissionsError
from app.exceptions import AuthorizationUnavailableError
from app.models.edges import CONTAINS
from app.models.nodes import App, Entry
from app.schemas.policy import Subject
from app.services.app_lifecycle import install_app
from app.services.app_operations.dispatch import (
    invoke_app_operation,
    prepare_app_operation,
)
from app.services.entry_type_resolver import resolve_entry_type_id_by_key
from app.services.operational_model_loader import (
    load_library_operational_models_with_issues,
)
from app.services.operational_model_signature import compute_bundle_payload
from tests.fixtures.library_models import publish_library_spec

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]


def _ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def _signed_synthetic_app(tmp_path, monkeypatch):
    """A new domain-neutral App fixture, not a changed protected App record."""
    slug = "synthetic-note-actor"
    bundle = tmp_path / slug
    bundle.mkdir()
    (bundle / "tools").mkdir()
    (bundle / "tools" / "actions.py").write_text(
        "async def edit(payload, ctx):\n"
        "    changed = await ctx.update_entry_fields(\n"
        "        payload['entry_id'], {'editor_note': payload['value']}\n"
        "    )\n"
        "    return {'changed': changed}\n"
    )
    (bundle / "agents").mkdir()
    (bundle / "agents" / "editor.md").write_text(
        "Assist staff with one reviewed synthetic editor note.\n"
    )
    input_schema = {
        "type": "object",
        "properties": {
            "entry_id": {"type": "string"},
            "value": {"type": "string", "maxLength": 128},
        },
        "required": ["entry_id", "value"],
        "additionalProperties": False,
    }
    manifest = {
        "integral_operational_model_version": 3,
        "scope": "app",
        "package": {
            "slug": slug,
            "name": "Synthetic note actor",
            "version": "1.0.0",
            "class": "community_app",
            "trust_tier": "trusted",
        },
        "app": {
            "tracks": [
                {
                    "key": "notes",
                    "name": "Notes",
                    "description": "Stores synthetic notes for testing one governed editor operation and its durable receipt.",
                    "entry_types": [
                        {
                            "key": "note",
                            "name": "Note",
                            "fields": [
                                {
                                    "key": "editor_note",
                                    "name": "Editor note",
                                    "type": "text",
                                }
                            ],
                        }
                    ],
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
            "tools": [
                {
                    "key": "edit",
                    "name": "Edit one note",
                    "handler_ref": "tools.actions:edit",
                    "parameters_schema": input_schema,
                }
            ],
            "operations": [
                {
                    "key": "edit",
                    "name": "Edit one note",
                    "kind": "execute",
                    "tool": "edit",
                    "policy_action": "entry.update",
                    "agent_invocation": "direct",
                    "idempotency_key": "required",
                    "input_schema": input_schema,
                    "authorization": {
                        "version": 1,
                        "roles": ["editor"],
                        "targets": [{"input": "entry_id", "kind": "entry"}],
                        "mutations": [
                            {
                                "entry_type": "note",
                                "kind": "update",
                                "fields": ["editor_note"],
                            }
                        ],
                    },
                }
            ],
            "agents": [
                {
                    "key": "synthetic_note_editor",
                    "name": "Synthetic note editor",
                    "persona_ref": "agents/editor.md",
                    "scope": "app",
                    "skills": [],
                }
            ],
        },
    }
    (bundle / "operational-model.yaml").write_text(yaml.safe_dump(manifest))
    signing_key = SigningKey.generate()
    (bundle / "signature.bin").write_bytes(
        signing_key.sign(compute_bundle_payload(bundle)).signature
    )
    monkeypatch.setenv(
        "INTEGRAL_OPERATIONAL_MODEL_PUBKEY",
        signing_key.verify_key.encode(encoder=Base64Encoder).decode(),
    )
    monkeypatch.setenv("INTEGRAL_PACKAGE_PATHS", str(tmp_path))
    monkeypatch.setenv("INTEGRAL_CORE_ONLY", "0")
    specs, issues = load_library_operational_models_with_issues(
        package_paths=[tmp_path], core_only=False, verify_signatures=True
    )
    assert not issues, issues
    spec = next(item for item in specs if item.slug == slug)
    assert spec.signature_verified is True
    return spec


@pytest.mark.parametrize("requires_review", [False, True])
async def test_app_bundled_named_agent_owns_one_exact_operation_receipt(
    authenticated_client, test_user, monkeypatch, tmp_path, requires_review
):
    library = await publish_library_spec(_signed_synthetic_app(tmp_path, monkeypatch))

    client = authenticated_client
    workspace = _ok(
        await client.post("/api/workspaces", json={"name": "Synthetic App actor"})
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    installed = await install_app(
        workspace_id=workspace,
        library_cp_id=library.id,
        actor_id=test_user.id,
        include_seed_data=False,
    )
    app = await App.get(installed["app_id"])
    tracks = await app.nodes(edge=[CONTAINS], node=["Track"], direction="out")
    assert len(tracks) == 1
    track = tracks[0]
    type_id = await resolve_entry_type_id_by_key(track.id, "note")
    entry = _ok(
        await client.post(
            "/api/entries",
            headers=headers,
            json={
                "track_id": track.id,
                "type_id": type_id,
                "title": "Synthetic review note",
            },
        )
    )["entry"]

    # The named legacy App-owned actor is registered by normal App install;
    # no separate human or generic service actor is fabricated as a proxy.
    agents = await AgentConfig.find({"context.app_id": app.id})
    assert len(agents) == 1
    agent = agents[0]
    assert agent.preferences["agent_key"] == "synthetic_note_editor"
    assert agent.app_id == app.id and agent.workspace_id == workspace
    assert agent.id != test_user.id and not agent.user_id
    assert not agent.scheduled_runs

    # An authorized human has the App function role, but that role alone
    # grants no authority to the independently registered service actor.
    _ok(
        await client.post(
            f"/api/apps/{app.id}/action-bindings",
            headers=headers,
            json={
                "subject_kind": "human",
                "subject_id": test_user.id,
                "role": "editor",
                "conditions": [],
            },
        )
    )
    invocation = {
        "user_id": test_user.id,
        "subject": Subject(kind="agent", id=agent.id),
        "workspace_id": workspace,
        "app_id": app.id,
        "operation_key": "edit",
        "payload": {"entry_id": entry["id"], "value": "Reviewed synthetic note"},
        "idempotency_key": "synthetic-editor-receipt",
    }
    preparation = {
        key: value for key, value in invocation.items() if key != "idempotency_key"
    }
    with pytest.raises(InsufficientPermissionsError):
        await prepare_app_operation(**preparation)
    assert not (await Entry.get(entry["id"])).custom_fields.get("editor_note")

    policy = _ok(
        await client.post(
            "/api/policies",
            headers=headers,
            json={
                "subject_kind": "agent",
                "subject_id": agent.id,
                "scope": f"app:{app.id}",
                "actions": [f"app:{app.id}:edit"],
                "requires_human_approval": requires_review,
                "is_active": True,
            },
        )
    )

    # A fresh installation gets its own named actor, not the first one's grant.
    other_workspace = _ok(
        await client.post("/api/workspaces", json={"name": "Second synthetic actor"})
    )["workspace"]["id"]
    other_install = await install_app(
        workspace_id=other_workspace,
        library_cp_id=library.id,
        actor_id=test_user.id,
        include_seed_data=False,
    )
    other_agents = await AgentConfig.find({"context.app_id": other_install["app_id"]})
    assert len(other_agents) == 1
    assert other_agents[0].id != agent.id
    with pytest.raises(InsufficientPermissionsError):
        await prepare_app_operation(**{**preparation, "workspace_id": other_workspace})
    with pytest.raises((InsufficientPermissionsError, AuthorizationUnavailableError)):
        await prepare_app_operation(
            **{
                **preparation,
                "subject": Subject(kind="agent", id=other_agents[0].id),
            }
        )
    assert not (await Entry.get(entry["id"])).custom_fields.get("editor_note")

    result = await invoke_app_operation(**invocation)
    if requires_review:
        from app.services.approval_executor import execute_approval

        assert result["output"]["status"] == "pending"
        approval_id = result["output"]["approval_id"]
        pending_retry = await invoke_app_operation(**invocation)
        assert pending_retry["output"]["approval_id"] == approval_id
        assert not (await Entry.get(entry["id"])).custom_fields.get("editor_note")
        result = await execute_approval(
            approval_id=approval_id, approver_user_id=test_user.id
        )
    else:
        duplicate = await invoke_app_operation(**invocation)
        assert duplicate["operation_receipt"]["id"] == result["operation_receipt"]["id"]
        assert duplicate["operation_receipt"]["replayed"] is True

    assert result["output"]["changed"] is True
    assert (await Entry.get(entry["id"])).custom_fields["editor_note"] == (
        "Reviewed synthetic note"
    )
    from jvspatial.core.context import get_default_context

    database = get_default_context().database
    receipt = await database.get("object", result["operation_receipt"]["id"])
    assert receipt["context"]["principal_id"] == agent.id
    events = await database.find(
        "object",
        {
            "entity": "OperationEventOutbox",
            "context.event.resource_id": entry["id"],
            "context.event.action": "entry.update",
        },
    )
    # The ordinary human fixture creation is a separate event. The reviewed
    # service edit, including any duplicate delivery, has just one effect.
    assert len(events) == 1
    assert all(
        event["context"]["event"]["actor_kind"] == "agent"
        and event["context"]["event"]["actor_id"] == agent.id
        for event in events
    )
    _ok(
        await client.patch(
            f"/api/policies/{policy['id']}",
            headers=headers,
            json={"is_active": False},
        )
    )
    with pytest.raises(InsufficientPermissionsError):
        await prepare_app_operation(**preparation)
    assert (await Entry.get(entry["id"])).custom_fields["editor_note"] == (
        "Reviewed synthetic note"
    )
