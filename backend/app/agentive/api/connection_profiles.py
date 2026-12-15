"""Workspace admin and owner profile lifecycle; no model-supplied authority."""

from fastapi import Request
from jvspatial.api import endpoint

from app.agentive.services import profile_management as service
from app.api.errors import BadRequestError, MissingAuthenticationError
from app.api.utils import resolve_principal_id
from app.schemas.agentive.connection_profiles import (
    BindProfile,
    CreateProfile,
    NativeChatAllowlist,
    ProfileRevision,
    PublishProfile,
    RenameWorkspaceAssistant,
    SaveProfileDraft,
)
from app.services.permissions import get_user_node
from app.services.request_scope import resolve_workspace_id_from_request


async def scope(request):
    """Resolve and authorize the workspace profile manager."""
    user = await get_user_node(resolve_principal_id(request))
    if user is None:
        raise MissingAuthenticationError("Authentication required")
    workspace = await resolve_workspace_id_from_request(request, user.id)
    await service.require_profile_manager(user.id, workspace)
    return user.id, workspace


async def body(request, schema):
    """Parse a request body against the supplied profile schema."""
    try:
        return schema.model_validate(await request.json())
    except ValueError:
        raise BadRequestError("Invalid profile request") from None


@endpoint("/workspace/agent-profiles", methods=["GET"], auth=True, tags=["Agentive"])
async def get_profiles(request: Request) -> dict:
    """List the workspace profile settings and capabilities."""
    return await service.describe(*(await scope(request)))


@endpoint(
    "/workspace/agent-profiles/operation-actors",
    methods=["GET"],
    auth=True,
    tags=["Agentive"],
)
async def get_managed_operation_actors(request: Request) -> dict:
    """Private manager readback of inert operation actor lifecycle."""
    from app.agentive.services.managed_operation_actor import inspect_operation_actors

    actor, workspace = await scope(request)
    return await inspect_operation_actors(actor, workspace)


@endpoint(
    "/workspace/agent-profiles/operation-actors/provision",
    methods=["POST"],
    auth=True,
    tags=["Agentive"],
)
async def provision_managed_operation_actor(request: Request) -> dict:
    """Explicitly provision a private identity, never an execution grant."""
    from app.agentive.services.managed_operation_actor import change_operation_actor
    from app.schemas.agentive.connection_profiles import ManagedOperationActorRevision

    actor, workspace = await scope(request)
    return await change_operation_actor(
        actor, workspace, await body(request, ManagedOperationActorRevision)
    )


@endpoint(
    "/workspace/agent-profiles/operation-actors/revoke",
    methods=["POST"],
    auth=True,
    tags=["Agentive"],
)
async def revoke_managed_operation_actor(request: Request) -> dict:
    """Withdraw the private profile-bound identity."""
    from app.agentive.services.managed_operation_actor import change_operation_actor
    from app.schemas.agentive.connection_profiles import ManagedOperationActorRevision

    actor, workspace = await scope(request)
    return await change_operation_actor(
        actor,
        workspace,
        await body(request, ManagedOperationActorRevision),
        revoke=True,
    )


@endpoint(
    "/workspace/agent-profiles/draft", methods=["PUT"], auth=True, tags=["Agentive"]
)
async def save_profile_draft(request: Request) -> dict:
    """Save a profile draft at the expected revision."""
    actor, workspace = await scope(request)
    return await service.save_draft(
        actor, workspace, await body(request, SaveProfileDraft)
    )


@endpoint(
    "/workspace/agent-profiles/test", methods=["POST"], auth=True, tags=["Agentive"]
)
async def test_profile_draft(request: Request) -> dict:
    """Test the profile draft without producing live effects."""
    actor, workspace = await scope(request)
    return await service.test_draft(
        actor, workspace, await body(request, ProfileRevision)
    )


@endpoint(
    "/workspace/agent-profiles/installed-static-read-candidates",
    methods=["POST"],
    auth=True,
    tags=["Agentive"],
)
async def installed_static_read_candidates(request: Request) -> dict:
    """Private owner metadata projection, not a persisted grant or live catalogue."""
    from app.agentive.services.installed_static_preview import (
        list_installed_static_candidates,
    )
    from app.schemas.agentive.connection_profiles import InstalledStaticReadCandidates

    actor, workspace = await scope(request)
    return await list_installed_static_candidates(
        actor, workspace, await body(request, InstalledStaticReadCandidates)
    )


@endpoint(
    "/workspace/agent-profiles/installed-static-read-preview",
    methods=["POST"],
    auth=True,
    tags=["Agentive"],
)
async def preview_installed_static_reads(request: Request) -> dict:
    """Private manager-only static App review; never a public visitor route."""
    from app.agentive.services.installed_static_preview import run_owner_static_preview
    from app.schemas.agentive.connection_profiles import InstalledStaticReadPreview

    actor, workspace = await scope(request)
    return await run_owner_static_preview(
        actor, workspace, await body(request, InstalledStaticReadPreview)
    )


@endpoint(
    "/workspace/agent-profiles/publish", methods=["POST"], auth=True, tags=["Agentive"]
)
async def publish_profile(request: Request) -> dict:
    """Publish a tested workspace profile."""
    actor, workspace = await scope(request)
    return await service.publish(actor, workspace, await body(request, PublishProfile))


@endpoint(
    "/workspace/agent-profiles/bind", methods=["POST"], auth=True, tags=["Agentive"]
)
async def bind_profile(request: Request) -> dict:
    """Assign an eligible connection to a published profile."""
    actor, workspace = await scope(request)
    return await service.bind(actor, workspace, await body(request, BindProfile))


@endpoint("/workspace/agent-profiles", methods=["POST"], auth=True, tags=["Agentive"])
async def create_profile(request: Request) -> dict:
    """Create a new workspace profile draft."""
    actor, workspace = await scope(request)
    return await service.create_profile(
        actor, workspace, await body(request, CreateProfile)
    )


@endpoint(
    "/workspace/agent-profiles/native-chat",
    methods=["PUT"],
    auth=True,
    tags=["Agentive"],
)
async def set_native_chat_profiles(request: Request) -> dict:
    """Set the published profiles offered in workspace chat."""
    actor, workspace = await scope(request)
    return await service.set_native_chat_profiles(
        actor, workspace, await body(request, NativeChatAllowlist)
    )


@endpoint(
    "/workspace/agent-profiles/workspace-assistant",
    methods=["PUT"],
    auth=True,
    tags=["Agentive"],
)
async def rename_workspace_assistant(request: Request) -> dict:
    """Update the default workspace assistant identity."""
    actor, workspace = await scope(request)
    return await service.rename_workspace_assistant(
        actor, workspace, await body(request, RenameWorkspaceAssistant)
    )


@endpoint(
    "/workspace/agent-profiles/capability-settings",
    methods=["POST"],
    auth=True,
    tags=["Agentive"],
)
async def get_profile_capability_settings(request: Request) -> dict:
    """Inspect signed App declarations and the existing owner's review settings."""
    from app.agentive.services.profile_capability_settings import describe_settings
    from app.schemas.agentive.connection_profiles import InstalledStaticReadCandidates

    actor, workspace = await scope(request)
    return await describe_settings(
        actor, workspace, await body(request, InstalledStaticReadCandidates)
    )


@endpoint(
    "/workspace/agent-profiles/capability-settings",
    methods=["PUT"],
    auth=True,
    tags=["Agentive"],
)
async def set_profile_capability_settings(request: Request) -> dict:
    """Save review limits only. No grant, App invocation or channel activation."""
    from app.agentive.services.profile_capability_settings import save_settings
    from app.schemas.agentive.connection_profiles import SaveCapabilitySettings

    actor, workspace = await scope(request)
    return await save_settings(
        actor, workspace, await body(request, SaveCapabilitySettings)
    )


@endpoint(
    "/workspace/agent-profiles/public-app-declarations",
    methods=["POST"],
    auth=True,
    tags=["Agentive"],
)
async def get_public_app_declarations(request: Request) -> dict:
    """Manager-only discovery during editing. No publication or invocation."""
    from app.agentive.services.profile_capability_settings import describe_declarations
    from app.schemas.agentive.connection_profiles import PublicAppDeclarations

    actor, workspace = await scope(request)
    return await describe_declarations(
        actor, workspace, await body(request, PublicAppDeclarations)
    )


@endpoint(
    "/workspace/agent-profiles/permissions",
    methods=["PUT"],
    auth=True,
    tags=["Agentive"],
)
async def save_profile_permissions(request: Request) -> dict:
    """One authenticated owner transaction. No channel activation."""
    from app.agentive.services.profile_grants import save_permissions
    from app.schemas.agentive.connection_profiles import SaveProfilePermissions

    actor, workspace = await scope(request)
    return await save_permissions(
        actor, workspace, await body(request, SaveProfilePermissions)
    )
