"""Exact requester review of a real synthetic App draft; no operation dispatch.

The signed App owns the draft and its typed operation declaration. The existing
native route supplies the named actor/requester attribution. The test invokes
the private review contract as a stand-in for the future authenticated review
control; it does not assert end-to-end consent UI or CRM filing.
"""

import asyncio
from dataclasses import replace

import pytest
import yaml
from jvspatial.core.context import get_default_context
from nacl.encoding import Base64Encoder
from nacl.signing import SigningKey

from app.agentive.services.connection_profiles import ProfileDenied
from app.agentive.services.execution_runs import (
    AgentRun,
    export_qualification_run,
    finish_run,
)
from app.agentive.services.named_profile_review import (
    AppDraftForReview,
    confirm_named_staff_review,
    prepare_named_staff_review,
)
from app.contracts.operations import canonical_request_hash
from app.models.edges import CONTAINS, IS_MEMBER_OF
from app.models.nodes import App, Entry, Workspace
from app.services.app_lifecycle import install_app
from app.services.entry_type_resolver import resolve_entry_type_id_by_key
from app.services.hooks.errors import ToolValidationFailedError
from app.services.operational_model_loader import (
    load_library_operational_models_with_issues,
)
from app.services.operational_model_signature import compute_bundle_payload
from tests.contract.test_named_staff_run_attribution_postgres import (
    accepted_turn,
    ok,
    provider,
    publish_staff,
)
from tests.fixtures.library_models import publish_library_spec

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]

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


def _signed_quote_app(tmp_path, monkeypatch):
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
                    "agent_invocation": "staged",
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


async def _fixture(client, user, native, tmp_path, monkeypatch):
    workspace = ok(
        await client.post("/api/workspaces", json={"name": "Synthetic quote review"})
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    library = await publish_library_spec(_signed_quote_app(tmp_path, monkeypatch))
    installed = await install_app(
        workspace_id=workspace,
        library_cp_id=library.id,
        actor_id=user.id,
        include_seed_data=False,
    )
    app = await App.get(installed["app_id"])
    tracks = await app.nodes(edge=[CONTAINS], node=["Track"], direction="out")
    assert len(tracks) == 1
    track = tracks[0]
    type_id = await resolve_entry_type_id_by_key(track.id, "draft")
    proposal = ok(
        await client.post(
            "/api/entries",
            headers=headers,
            json={
                "track_id": track.id,
                "type_id": type_id,
                "title": "Synthetic customer quote draft",
                "custom_fields": FIELDS,
            },
        )
    )["entry"]
    await publish_staff(client, headers, "Synthetic Tris")
    ctx, _, run, _ = await accepted_turn(client, user, workspace, headers)
    result = await native._prepare_current(ctx)
    assert result.text == "Draft review only; no record filed."
    await finish_run(run.run_id, status="succeeded")
    return workspace, headers, app.id, proposal["id"], ctx.user_id, run.run_id


async def _current_draft(app_id, draft_id):
    # A test-only App-side producer: reload the authoritative draft record
    # after the authorized staff changes, never accept its fields from chat.
    entry = await Entry.get(draft_id)
    return AppDraftForReview(
        app_id=app_id,
        operation_key="file_quote",
        draft_id=draft_id,
        draft_revision=entry.record_revision,
        payload={
            "draft_id": draft_id,
            **{key: entry.custom_fields[key] for key in FIELDS},
        },
    )


async def test_exact_typed_review_confirms_once_without_any_filing(
    authenticated_client, test_user, provider, tmp_path, monkeypatch
):
    native, _ = provider
    _, _, app, draft_id, requester, run_id = await _fixture(
        authenticated_client, test_user, native, tmp_path, monkeypatch
    )
    draft = await _current_draft(app, draft_id)
    pending = await prepare_named_staff_review(run_id, requester, draft)
    assert pending["state"] == "pending"
    assert pending["intent"]["request_hash"] == canonical_request_hash(draft.payload)
    run = await AgentRun.find_one({"run_id": run_id})
    assert pending["intent"]["actor_id"] == run.named_profile_attribution["actor_id"]
    assert pending["intent"]["actor_id"] != requester
    assert pending["intent"]["requester_id"] == requester
    assert pending["intent"]["draft_revision"] == draft.draft_revision
    assert "test-customer@example.test" not in str(pending)
    assert await prepare_named_staff_review(run_id, requester, draft) == pending

    async def confirm():
        return await confirm_named_staff_review(
            run_id,
            requester,
            await _current_draft(app, draft_id),
            pending["fingerprint"],
        )

    first, second = await asyncio.gather(confirm(), confirm())
    assert first == second
    assert first["state"] == "confirmed"
    assert first["confirmed_at"]
    assert (await AgentRun.find_one({"run_id": run_id})).named_profile_review == first
    entry = await Entry.get(draft_id)
    assert not entry.custom_fields.get("state")
    assert entry.record_revision == draft.draft_revision
    # No CRM status or operation result is fabricated, even on repeated approval.
    assert "receipt" not in first
    db = get_default_context().database
    assert not await db.find(
        "object", {"entity": "OperationExecutionReceipt", "context.app_id": app}
    )
    exported = await export_qualification_run(
        run_id, user_id=requester, workspace_id=run.workspace_id
    )
    assert exported is not None
    assert "named_profile_review" not in exported
    assert pending["fingerprint"] not in str(exported)


async def test_revised_draft_requires_new_exact_review(
    authenticated_client, test_user, provider, tmp_path, monkeypatch
):
    native, _ = provider
    workspace, headers, app, draft_id, requester, run_id = await _fixture(
        authenticated_client, test_user, native, tmp_path, monkeypatch
    )
    draft = await _current_draft(app, draft_id)
    old = await prepare_named_staff_review(run_id, requester, draft)
    ok(
        await authenticated_client.put(
            f"/api/entries/{draft_id}",
            headers=headers,
            json={
                "custom_fields": {**FIELDS, "quantity": 14, "unit": "each"},
                "expected_record_revision": draft.draft_revision,
            },
        )
    )
    changed = await _current_draft(app, draft_id)
    assert changed.draft_revision > draft.draft_revision
    assert changed.payload["quantity"] == 14 and changed.payload["unit"] == "each"
    with pytest.raises(ProfileDenied):
        await confirm_named_staff_review(run_id, requester, draft, old["fingerprint"])
    with pytest.raises(ProfileDenied):
        await confirm_named_staff_review(run_id, requester, changed, old["fingerprint"])
    assert (await AgentRun.find_one({"run_id": run_id})).named_profile_review == old

    ctx, _, revised_run, _ = await accepted_turn(
        authenticated_client, test_user, workspace, headers
    )
    await native._prepare_current(ctx)
    await finish_run(revised_run.run_id, status="succeeded")
    new = await prepare_named_staff_review(revised_run.run_id, requester, changed)
    assert new["fingerprint"] != old["fingerprint"]
    confirmed = await confirm_named_staff_review(
        revised_run.run_id, requester, changed, new["fingerprint"]
    )
    assert confirmed["state"] == "confirmed"
    assert confirmed["intent"]["draft_revision"] == changed.draft_revision
    assert not (await Entry.get(draft_id)).custom_fields.get("state")


async def test_review_requires_complete_typed_draft_and_current_requester_profile(
    authenticated_client,
    test_user,
    second_user,
    second_user_client,
    provider,
    tmp_path,
    monkeypatch,
):
    native, _ = provider
    workspace, headers, app, draft_id, requester, run_id = await _fixture(
        authenticated_client, test_user, native, tmp_path, monkeypatch
    )
    draft = await _current_draft(app, draft_id)
    incomplete = replace(
        draft, payload={key: v for key, v in draft.payload.items() if key != "unit"}
    )
    with pytest.raises(ToolValidationFailedError):
        await prepare_named_staff_review(run_id, requester, incomplete)
    assert not (await AgentRun.find_one({"run_id": run_id})).named_profile_review
    pending = await prepare_named_staff_review(run_id, requester, draft)

    await second_user.connect(
        await Workspace.get(workspace), edge=IS_MEMBER_OF, role="member"
    )
    second_ctx, _, _, _ = await accepted_turn(
        second_user_client, second_user, workspace, headers
    )
    with pytest.raises(ProfileDenied):
        await confirm_named_staff_review(
            run_id, second_ctx.user_id, draft, pending["fingerprint"]
        )
    await publish_staff(authenticated_client, headers, "Synthetic Tris updated")
    with pytest.raises(ProfileDenied):
        await confirm_named_staff_review(
            run_id, requester, draft, pending["fingerprint"]
        )
    assert (await AgentRun.find_one({"run_id": run_id})).named_profile_review == pending
    assert not (await Entry.get(draft_id)).custom_fields.get("state")
