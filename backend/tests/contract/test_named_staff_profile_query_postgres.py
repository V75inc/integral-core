"""Actual named staff profile read through the existing governed query surface.

No new service grant, capability kind, public route or mutation is admitted.
The test uses ordinary profile publication, App install and collaborator
management in an isolated PostgreSQL fixture.
"""

import pytest

from app.agentive.services import profile_management
from app.agentive.services.connection_profiles import ProfileDenied
from app.api.errors import InsufficientPermissionsError
from app.models.edges import CONTAINS, IS_MEMBER_OF
from app.models.nodes import App, User, Workspace
from app.services.app_lifecycle import install_app
from app.services.workspace_permissions import can_access_workspace
from tests.fixtures.library_models import publish_library_manifest

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]

ROOT = "/api/workspace/agent-profiles"


def _ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


async def _grant(client, resource, identity, subject, headers):
    _ok(
        await client.post(
            f"/api/{resource}/{identity}/collaborators",
            headers=headers,
            json={"collaborator_user_id": subject, "role": "viewer"},
        )
    )


async def _fixture_app(workspace, owner_id):
    library = await publish_library_manifest(
        name="Synthetic catalogue",
        manifest={
            "operational_model_schema_version": 2,
            "scope": "app",
            "package": {"slug": "synthetic-catalogue"},
            "app": {
                "tracks": [
                    {
                        "key": "products",
                        "name": "Products",
                        "description": "A synthetic product catalogue for reviewing the exact items visible to an authorized staff profile and its requester.",
                        "entry_types": [{"key": "product", "name": "Product"}],
                        "views": [
                            {
                                "key": "products-feed",
                                "name": "Products",
                                "view_type": "feed",
                                "entry_type_keys": ["product"],
                                "default_entry_type": "product",
                            }
                        ],
                    }
                ],
                "queries": [
                    {
                        "key": "catalogue",
                        "handler_key": "catalogue",
                        "input_schema": {
                            "type": "object",
                            "properties": {},
                            "additionalProperties": False,
                        },
                        "query_template": {
                            "resource": "entry",
                            "select": ["id", "title"],
                            "limit": 10,
                            "cost_ceiling": 100,
                        },
                        "output_schema": {"type": "object"},
                    }
                ],
            },
        },
    )
    result = await install_app(
        workspace_id=workspace,
        library_cp_id=library.id,
        actor_id=owner_id,
        include_seed_data=False,
    )
    app = await App.get(result["app_id"])
    tracks = await app.nodes(edge=[CONTAINS], node=["Track"], direction="out")
    assert len(tracks) == 1
    return app, tracks[0]


async def test_named_staff_query_requires_both_actor_and_requester_current_authority(
    authenticated_client, test_user, second_user, second_user_client
):
    client = authenticated_client
    workspace = _ok(
        await client.post("/api/workspaces", json={"name": "Named staff catalogue"})
    )["workspace"]["id"]
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    ws = await Workspace.get(workspace)
    await second_user.connect(ws, edge=IS_MEMBER_OF, role="member")

    app, track = await _fixture_app(workspace, test_user.id)
    entry = _ok(
        await client.post(
            "/api/entries",
            headers=headers,
            json={"track_id": track.id, "title": "Synthetic catalogue row"},
        )
    )["entry"]

    settings = _ok(await client.get(ROOT, headers=headers))
    matches = [
        key
        for key, declaration in settings["catalogue"]["staff"].items()
        if declaration.get("app_id") == app.id and declaration.get("kind") == "tool"
    ]
    assert len(matches) == 1
    key = matches[0]
    draft = {
        **settings["profiles"]["staff"]["draft"],
        "name": "Synthetic named specialist",
        "tools": [key],
    }
    saved = _ok(
        await client.put(
            ROOT + "/draft",
            headers=headers,
            json={
                "key": "staff",
                "expected_revision": settings["revision"],
                "draft": draft,
            },
        )
    )
    _ok(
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
    config = await profile_management.record(workspace)
    actor = config.profiles["staff"]["service_principal_id"]
    assert actor != test_user.id
    assert await can_access_workspace(actor, workspace) == "guest"
    service_user = await User.get(actor)
    assert not service_user.user_id
    assert service_user.service_profile_key == "staff"
    assert service_user.service_workspace_id == workspace

    async def opened(principal):
        binding, _ = await profile_management.open_published_profile(
            workspace, "native-chat", principal, native_profile_key="staff"
        )
        return binding

    async def invoke(binding, principal):
        return await binding.executor.execute(
            "native-chat", principal, binding.session, key, {}
        )

    # Selecting a capability does not by itself give the profile's guest
    # identity App/record access.
    first = await opened(test_user.id)
    with pytest.raises(ProfileDenied):
        await invoke(first, test_user.id)

    await _grant(client, "apps", app.id, actor, headers)
    await _grant(client, "tracks", track.id, actor, headers)
    binding = await opened(test_user.id)
    result = await invoke(binding, test_user.id)
    assert [row["id"] for row in result["items"]] == [entry["id"]]
    assert result["items"][0]["title"] == "Synthetic catalogue row"

    # The available read does not grant an App mutation surface. Confirm the
    # generic operation preparation boundary reports the unsupported named
    # subject before any handler can be selected or effect prepared.
    from app.schemas.policy import Subject
    from app.services.app_operations.dispatch import prepare_app_operation

    with pytest.raises(
        InsufficientPermissionsError, match="Named profile App operation unavailable"
    ):
        await prepare_app_operation(
            user_id=test_user.id,
            workspace_id=workspace,
            app_id=app.id,
            operation_key="catalogue",
            payload={},
            subject=Subject(kind="agent", id=actor),
        )

    # The actor's permission cannot be substituted for a different staff
    # member's ordinary App/record permissions.
    other = await opened(second_user.id)
    with pytest.raises(ProfileDenied):
        await invoke(other, second_user.id)

    # A distinct, now authorized requester can use the same profile identity
    # without becoming its actor or inheriting any other requester's rights.
    await _grant(client, "apps", app.id, second_user.id, headers)
    await _grant(client, "tracks", track.id, second_user.id, headers)
    authorized_other = await opened(second_user.id)
    other_result = await invoke(authorized_other, second_user.id)
    assert [row["id"] for row in other_result["items"]] == [entry["id"]]
    removed_requester = await client.delete(
        f"/api/apps/{app.id}/collaborators/{second_user.id}", headers=headers
    )
    assert removed_requester.status_code in (200, 204), removed_requester.text
    with pytest.raises(ProfileDenied):
        await invoke(authorized_other, second_user.id)

    other_workspace = _ok(
        await client.post("/api/workspaces", json={"name": "Other synthetic workspace"})
    )["workspace"]["id"]
    with pytest.raises(ProfileDenied):
        await profile_management.open_published_profile(
            other_workspace, "native-chat", test_user.id, native_profile_key="staff"
        )

    removed = await client.delete(
        f"/api/apps/{app.id}/collaborators/{actor}", headers=headers
    )
    assert removed.status_code in (200, 204), removed.text
    with pytest.raises(ProfileDenied):
        await invoke(binding, test_user.id)
    assert (await profile_management.catalogue(test_user.id, workspace, "public")) == {}
