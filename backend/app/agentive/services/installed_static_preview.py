"""Authenticated manager-only installed App literal read preview.

No visitor HTTP route or production host registration consumes this module.
A synthetic visitor gets exactly the owner-reviewed static authored text from
one current signed App; no App operation, query, credential or record handler
is dispatched. The existing live public profile remains tool-free.
"""

from dataclasses import dataclass, replace
from uuid import uuid4

from app.agentive.harness.connection_profile import NativeConnectionProfile
from app.agentive.services import profile_management
from app.agentive.services.connection_profiles import (
    ConnectionGrant,
    ConnectionProfile,
    ConnectionProfileExecutor,
    ProfileDenied,
)
from app.agentive.services.profile_principals import current_principal
from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    JVSpatialAPIException,
)
from app.contracts.operations import canonical_request_hash
from app.exceptions import AuthorizationUnavailableError
from app.middleware.permissions_cache import isolated_permissions_cache
from app.models.nodes import App, is_profile_user_id
from app.schemas.agentive.connection_profiles import (
    InstalledStaticReadCandidates,
    InstalledStaticReadPreview,
)
from app.services.access_delegation import current_definition
from app.services.capability_audiences import ReadCapabilityAudienceIndex
from app.services.entitlements import require_installed_app_entitlement
from app.services.model_authority import platform_seed_model
from app.services.permissions import can_admin_app, get_user_node
from app.services.static_app_reads import StaticAppRead, parse_static_app_reads
from app.services.workspace_permissions import can_access_workspace


@dataclass(frozen=True)
class ReviewedStaticSelection:
    """Ephemeral owner review facts, never a bearer token or a grant."""

    workspace_id: str
    manager_id: str
    profile_key: str
    revision: int
    published_version: int
    public_actor_id: str
    app_id: str
    definition_fingerprint: str
    artifact_fingerprint: str
    reads: tuple[StaticAppRead, ...]

    def fingerprint(self) -> str:
        """Bind exact selected literal content to the current installation/publication."""
        return canonical_request_hash(
            {
                "workspace_id": self.workspace_id,
                "manager_id": self.manager_id,
                "profile_key": self.profile_key,
                "revision": self.revision,
                "published_version": self.published_version,
                "public_actor_id": self.public_actor_id,
                "app_id": self.app_id,
                "definition_fingerprint": self.definition_fingerprint,
                "artifact_fingerprint": self.artifact_fingerprint,
                "reads": [item.model_dump() for item in self.reads],
            }
        )

    def owner_review(self) -> dict:
        """Return the exact content for authenticated owner review only."""
        return {
            "state": "review_required",
            "preview_only": True,
            "live_activation_supported": False,
            "profile_key": self.profile_key,
            "app_id": self.app_id,
            "revision": self.revision,
            "review_fingerprint": self.fingerprint(),
            "selected_reads": [item.model_dump() for item in self.reads],
        }


async def _current_static_candidates(
    manager_id: str, workspace: str, request: InstalledStaticReadCandidates
) -> ReviewedStaticSelection:
    """One current source and audience gate shared by picker and preview."""

    with isolated_permissions_cache():
        await profile_management.require_profile_manager(manager_id, workspace)
        manager = await get_user_node(manager_id)
        if manager is None or not manager.user_id or is_profile_user_id(manager.id):
            raise InsufficientPermissionsError("Current authenticated manager required")
        config = await profile_management.record(workspace)
        if config is None or config.revision != request.expected_revision:
            raise BadRequestError("Profiles changed. Reload and try again.")
        item = config.profiles.get(request.key, {})
        published = item.get("published")
        if (
            not profile_management.eligible_public_web_chat_profile(published)
            or not published.get("version")
            or config.public_web_chat.get("enabled")
            or request.key in config.bindings.values()
        ):
            raise BadRequestError("An unpublished-channel public profile is required")
        identity = await profile_management.live_public_service_identity(
            config, request.key, published["version"]
        )
        actor = await current_principal(config, request.key, item)
        if (
            identity is None
            or actor is None
            or await can_access_workspace(actor.id, workspace) != "guest"
        ):
            raise InsufficientPermissionsError(
                "Current isolated profile identity required"
            )
        app = await App.get(request.app_id)
        if (
            app is None
            or app.workspace_id != workspace
            or app.lifecycle_state != "active"
            or not app.installed_from_library_id
            or not app.installed_artifact_fingerprint
            or not await can_admin_app(manager.id, app.id)
        ):
            raise InsufficientPermissionsError(
                "Current installed App administration required"
            )
        await require_installed_app_entitlement(app)
        # Require active signed producer provenance and the exact installed
        # artifact. Never project a manager-edited local or unsigned definition.
        library = await platform_seed_model(app.installed_from_library_id)
        metadata = library.metadata if library else {}
        if (
            library is None
            or metadata.get("seed_status") != "active"
            or metadata.get("signature_verified") is not True
            or metadata.get("signature_reason") != "valid"
            or metadata.get("bundle_fingerprint") != app.installed_artifact_fingerprint
        ):
            raise InsufficientPermissionsError(
                "Current reviewed signed App artifact required"
            )
        _, definition = await current_definition(app.id)
        manifest = definition["context"].get("canonical_manifest") or {}
        try:
            reads = parse_static_app_reads(
                (manifest.get("app") or {}).get("static_reads")
            )
            authored = parse_static_app_reads(
                (library.manifest.get("app") or {}).get("static_reads")
            )
        except ValueError as exc:
            raise BadRequestError("Static App declaration unavailable") from exc
        if reads != authored:
            raise BadRequestError(
                "Installed static reads differ from the signed publication"
            )
        index = ReadCapabilityAudienceIndex(
            {item.key: item.tool_declaration() for item in reads}, {}
        )
        eligible = index.eligible("public", index.keys)

        return ReviewedStaticSelection(
            workspace_id=workspace,
            manager_id=manager.id,
            profile_key=request.key,
            revision=config.revision,
            published_version=published["version"],
            public_actor_id=identity.identity_id,
            app_id=app.id,
            definition_fingerprint=definition["context"]["manifest_fingerprint"],
            artifact_fingerprint=app.installed_artifact_fingerprint,
            reads=tuple(item for item in reads if item.key in eligible),
        )


async def list_installed_static_candidates(
    manager_id: str, workspace: str, request: InstalledStaticReadCandidates
) -> dict:
    """Return only reviewable metadata, not literal output, rights or a grant."""
    context = await _current_static_candidates(manager_id, workspace, request)
    return {
        "state": "candidates",
        "preview_only": True,
        "live_activation_supported": False,
        "profile_key": context.profile_key,
        "app_id": context.app_id,
        "revision": context.revision,
        "published_version": context.published_version,
        "candidates": [
            {
                "key": item.key,
                "name": item.name,
                "description": item.description,
                "audience": item.audience,
            }
            for item in context.reads
        ],
    }


async def prepare_installed_static_selection(
    manager_id: str, workspace: str, request: InstalledStaticReadPreview
) -> ReviewedStaticSelection:
    """Recheck the picker source and select only explicitly requested reads."""
    context = await _current_static_candidates(manager_id, workspace, request)
    selected = frozenset(request.selected_keys)
    if (
        len(selected) != len(request.selected_keys)
        or not selected
        or not selected <= {item.key for item in context.reads}
    ):
        raise BadRequestError("Select only declared Public or Hybrid static reads")
    return replace(
        context, reads=tuple(item for item in context.reads if item.key in selected)
    )


async def open_installed_static_preview(
    manager_id: str, workspace: str, request: InstalledStaticReadPreview
) -> NativeConnectionProfile:
    """Create a synthetic, in-process profile after explicit exact owner review.

    This function is used only by the authenticated preview control; it has
    no transport listener and accepts no visitor-supplied actor or session ID.
    """
    selection = await prepare_installed_static_selection(manager_id, workspace, request)
    if request.review_fingerprint != selection.fingerprint():
        raise BadRequestError("Review the exact current static read selection first")
    connection = "private-static-preview"
    requester = "synthetic-preview-" + uuid4().hex
    profile_key = (
        f"{selection.profile_key}:{selection.published_version}:static-preview"
    )
    grant = ConnectionGrant(
        connection,
        requester,
        workspace,
        profile_key,
        "public",
        service_principal_id=selection.public_actor_id,
    )
    index = ReadCapabilityAudienceIndex(
        {item.key: item.tool_declaration() for item in selection.reads}, {}
    )

    async def current() -> bool:
        try:
            refreshed = await prepare_installed_static_selection(
                manager_id, workspace, request
            )
            return refreshed == selection
        except (JVSpatialAPIException, AuthorizationUnavailableError):
            return False

    async def resolve(connection_id, principal_id):
        if (
            connection_id == connection
            and principal_id == requester
            and await current()
        ):
            return grant
        return None

    async def authorize(current_grant, key):
        return current_grant == grant and key in index.keys and await current()

    def handler(item):
        async def read(current_grant, _session, arguments):
            if current_grant != grant or arguments or not await current():
                raise ProfileDenied("Static preview unavailable")
            return {"text": item.text}

        return read

    executor = ConnectionProfileExecutor(
        (
            ConnectionProfile(
                profile_key, "public", index.keys, revision=selection.fingerprint()
            ),
        ),
        resolve,
        authorize,
        {item.key: handler(item) for item in selection.reads},
        read_capabilities=index,
    )
    return await NativeConnectionProfile.open(executor, connection, requester)


async def run_owner_static_preview(manager_id, workspace, request) -> dict:
    """Run reviewed literal reads in the private synthetic host, not a live visitor."""
    if request.review_fingerprint is None:
        return (
            await prepare_installed_static_selection(manager_id, workspace, request)
        ).owner_review()
    try:
        binding = await open_installed_static_preview(manager_id, workspace, request)
        outputs = {}
        for key in binding.declarations:
            outputs[key] = await binding.executor.execute(
                binding.connection_id, binding.principal_id, binding.session, key, {}
            )
        await binding.current()
    except ProfileDenied as exc:
        raise InsufficientPermissionsError("Static preview unavailable") from exc
    return {
        "state": "preview_complete",
        "preview_only": True,
        "live_activation_supported": False,
        "outputs": outputs,
    }
