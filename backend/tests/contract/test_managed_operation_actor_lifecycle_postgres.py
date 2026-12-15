"""Actual private owner lifecycle, canonical PostgreSQL readback and audit.

No operation actor grant or execution is introduced. The test only opts in
its own disposable workspace to inert identity management.
"""

import asyncio

import pytest
from jvspatial.core.context import get_default_context

from app.agentive.services import profile_management
from app.agentive.services.managed_operation_actor import change_operation_actor
from app.config import settings
from app.models.edges import IS_MEMBER_OF
from app.models.nodes import Policy, Workspace, WorkspaceConnectionProfiles
from app.schemas.agentive.connection_profiles import ManagedOperationActorRevision
from app.services.authority_facts import primary_node_record

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]
ROOT = "/api/workspace/agent-profiles"
ACTORS = ROOT + "/operation-actors"
FLAG = "INTEGRAL_MANAGED_PROFILE_ACTOR_WORKSPACE_ALLOWLIST"


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


async def _workspace(client, name="Synthetic actor lifecycle"):
    workspace = ok(await client.post("/api/workspaces", json={"name": name}))[
        "workspace"
    ]["id"]
    return workspace, {"X-Integral-Scope": f"ws:{workspace}"}


async def _publish(client, headers, name, *, key="public"):
    before = ok(await client.get(ROOT, headers=headers))
    saved = ok(
        await client.put(
            ROOT + "/draft",
            headers=headers,
            json={
                "key": key,
                "expected_revision": before["revision"],
                "draft": {
                    **before["profiles"][key]["draft"],
                    "name": name,
                    "tools": [],
                },
            },
        )
    )
    return ok(
        await client.post(
            ROOT + "/publish",
            headers=headers,
            json={
                "key": key,
                "expected_revision": saved["revision"],
                "offer_in_workspace_chat": key == "staff",
            },
        )
    )


async def _persisted(workspace):
    config = await profile_management.record(workspace)
    raw = await primary_node_record(
        get_default_context().database, WorkspaceConnectionProfiles, config.id
    )
    assert raw is not None
    return config, raw["context"].get("managed_operation_actor_identities") or {}


async def _audit_facts(workspace):
    rows = await get_default_context().database.find(
        "object", {"entity": "OperationEventOutbox", "context.workspace_id": workspace}
    )
    return [
        row["context"]["event"]
        for row in rows
        if (row["context"]["event"].get("after") or {}).get(
            "profile_operation_actor_change"
        )
    ]


async def test_owner_persists_reads_reconfirms_and_revokes_one_inert_profile_actor(
    authenticated_client, test_user, second_user, second_user_client, monkeypatch
):
    client = authenticated_client
    workspace, headers = await _workspace(client)
    published = await _publish(client, headers, "Synthetic public profile")
    revision = published["revision"]
    before, records = await _persisted(workspace)
    assert records == {}
    channel = profile_management.current_public_profile_service_identity(
        before, "public", before.profiles["public"]["published"]["version"]
    )
    assert channel is not None
    request = {"key": "public", "expected_revision": revision}

    # Default-off, no implicit provisioning even for the actual owner.
    monkeypatch.setattr(settings, FLAG, ())
    assert (await client.get(ACTORS, headers=headers)).status_code == 403
    assert (
        await client.post(ACTORS + "/provision", headers=headers, json=request)
    ).status_code == 403
    assert (await _persisted(workspace))[1] == {}
    monkeypatch.setattr(settings, FLAG, (workspace,))
    assert ok(await client.get(ACTORS, headers=headers)) == {
        "revision": revision,
        "actors": {},
        "activation_supported": False,
    }

    await second_user.connect(
        await Workspace.get(workspace), edge=IS_MEMBER_OF, role="member"
    )
    assert (await second_user_client.get(ACTORS, headers=headers)).status_code == 403
    assert (
        await second_user_client.post(
            ACTORS + "/provision", headers=headers, json=request
        )
    ).status_code == 403
    _, other_headers = await _workspace(client, "Other synthetic actor workspace")
    assert (await client.get(ACTORS, headers=other_headers)).status_code == 403

    # Ordinary concurrent clicks, same configuration revision. Only one
    # identity can be created; a later exact current-state repeat is inert.
    responses = await asyncio.gather(
        *[
            client.post(ACTORS + "/provision", headers=headers, json=request)
            for _ in range(2)
        ]
    )
    assert sorted(response.status_code for response in responses) == [200, 400]
    result = ok(next(response for response in responses if response.status_code == 200))
    assert result == {
        "revision": revision + 1,
        "actors": {
            "public": {
                "state": "provisioned",
                "published_version": channel.published_version,
            }
        },
        "activation_supported": False,
    }
    stored, records = await _persisted(workspace)
    identity = records["public"]
    actor_id = identity["identity_id"]
    assert actor_id.startswith("mopa_")
    assert actor_id not in {
        test_user.id,
        channel.identity_id,
        before.profiles["public"]["service_principal_id"],
    }
    assert identity["workspace_id"] == workspace and identity["profile_key"] == "public"
    assert identity["created_by"] == test_user.id and identity["revoked_at"] is None
    assert len(records) == 1
    assert stored.profiles == before.profiles and stored.public_web_chat == {}
    assert (
        stored.public_profile_service_identities
        == before.public_profile_service_identities
    )
    assert actor_id not in str(result)
    assert actor_id not in (await client.get(ROOT, headers=headers)).text
    assert ok(await client.get(ACTORS, headers=headers)) == result

    repeat = ok(
        await client.post(
            ACTORS + "/provision",
            headers=headers,
            json={"key": "public", "expected_revision": result["revision"]},
        )
    )
    assert repeat == result
    assert (await _persisted(workspace))[1] == records
    assert len(await _audit_facts(workspace)) == 1

    # A new publication invalidates current identity eligibility without
    # reassigning it. Owner reconfirmation retains the same opaque actor.
    newer = await _publish(client, headers, "Revised synthetic public profile")
    stale = ok(await client.get(ACTORS, headers=headers))
    assert stale["actors"]["public"]["state"] == "stale"
    assert (await _persisted(workspace))[1]["public"]["identity_id"] == actor_id
    renewed = ok(
        await client.post(
            ACTORS + "/provision",
            headers=headers,
            json={"key": "public", "expected_revision": newer["revision"]},
        )
    )
    assert renewed["actors"]["public"] == {
        "state": "provisioned",
        "published_version": newer["profiles"]["public"]["published"]["version"],
    }
    assert (await _persisted(workspace))[1]["public"]["identity_id"] == actor_id

    # Removing operator opt-in prevents provisioning and inspection but
    # never prevents the real owner from withdrawing an existing record.
    monkeypatch.setattr(settings, FLAG, ())
    assert (await client.get(ACTORS, headers=headers)).status_code == 403
    withdrawn = ok(
        await client.post(
            ACTORS + "/revoke",
            headers=headers,
            json={"key": "public", "expected_revision": renewed["revision"]},
        )
    )
    assert withdrawn["actors"]["public"]["state"] == "revoked"
    current, persisted = await _persisted(workspace)
    revoked = persisted["public"]
    assert revoked["identity_id"] == actor_id
    assert revoked["revoked_at"] and revoked["revoked_by"] == test_user.id
    assert current.public_web_chat == {}
    assert current.profiles["public"]["published"]["tools"] == []
    assert not await Policy.find({"subject_id": actor_id})
    assert await profile_management.catalogue(test_user.id, workspace, "public") == {}

    monkeypatch.setattr(settings, FLAG, (workspace,))
    assert ok(await client.get(ACTORS, headers=headers)) == withdrawn
    denied = await client.post(
        ACTORS + "/provision",
        headers=headers,
        json={"key": "public", "expected_revision": withdrawn["revision"]},
    )
    assert denied.status_code == 400
    facts = await _audit_facts(workspace)
    assert {fact["after"]["profile_operation_actor_change"] for fact in facts} == {
        "provision",
        "reconfirm",
        "revoke",
    }
    assert len(facts) == 3
    assert all(fact["actor_id"] == test_user.id for fact in facts)
    assert actor_id not in str(facts)
    assert len((await _persisted(workspace))[1]) == 1


async def test_audit_intent_failure_rolls_back_identity_and_revision(
    authenticated_client, test_user, monkeypatch
):
    client = authenticated_client
    workspace, headers = await _workspace(client)
    published = await _publish(client, headers, "Synthetic rollback profile")
    revision = published["revision"]
    monkeypatch.setattr(settings, FLAG, (workspace,))
    from app.services.app_operations import event_outbox

    original = event_outbox.insert_revision_event

    async def fail(**kwargs):
        if (kwargs["event"].get("after") or {}).get("profile_operation_actor_change"):
            raise RuntimeError("synthetic audit intent unavailable")
        return await original(**kwargs)

    monkeypatch.setattr(event_outbox, "insert_revision_event", fail)
    with pytest.raises(RuntimeError, match="synthetic audit intent unavailable"):
        await change_operation_actor(
            test_user.id,
            workspace,
            ManagedOperationActorRevision(key="public", expected_revision=revision),
        )
    config, records = await _persisted(workspace)
    assert config.revision == revision and records == {}
    assert await _audit_facts(workspace) == []


async def test_distinct_managed_profiles_keep_independent_persisted_actors(
    authenticated_client, test_user, monkeypatch
):
    client = authenticated_client
    workspace, headers = await _workspace(client)
    await _publish(client, headers, "Same display name")
    latest = await _publish(client, headers, "Same display name", key="staff")
    monkeypatch.setattr(settings, FLAG, (workspace,))
    first = ok(
        await client.post(
            ACTORS + "/provision",
            headers=headers,
            json={"key": "public", "expected_revision": latest["revision"]},
        )
    )
    second = ok(
        await client.post(
            ACTORS + "/provision",
            headers=headers,
            json={"key": "staff", "expected_revision": first["revision"]},
        )
    )
    config, identities = await _persisted(workspace)
    assert set(identities) == {"public", "staff"}
    assert identities["public"]["identity_id"] != identities["staff"]["identity_id"]
    assert (
        identities["staff"]["identity_id"]
        != config.profiles["staff"]["service_principal_id"]
    )
    assert all(value["state"] == "provisioned" for value in second["actors"].values())

    revoked = ok(
        await client.post(
            ACTORS + "/revoke",
            headers=headers,
            json={"key": "public", "expected_revision": second["revision"]},
        )
    )
    assert revoked["actors"]["public"]["state"] == "revoked"
    assert revoked["actors"]["staff"]["state"] == "provisioned"
    _, persisted = await _persisted(workspace)
    assert persisted["staff"] == identities["staff"]
    assert not await Policy.find({"subject_id": identities["staff"]["identity_id"]})
    assert not await Policy.find({"subject_id": identities["public"]["identity_id"]})
