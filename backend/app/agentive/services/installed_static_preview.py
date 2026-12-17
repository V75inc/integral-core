"""Authenticated installed App source review and literal-only private preview.

Source verification is also reused by exact profile operation grants. The preview
itself dispatches no App mutation, query or record handler.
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
    profile_principal_id: str
    app_id: str
    definition_fingerprint: str
    artifact_fingerprint: str
    reads: tuple[StaticAppRead, ...]
    audience: str = "public"
    actor_required: bool = False
    actor_binding: str | None = None
    template_keys: frozenset[str] | None = None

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
                "profile_principal_id": self.profile_principal_id,
                **(
                    {"actor_binding": self.actor_binding} if self.actor_required else {}
                ),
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


async def _signed_source(manager_id, workspace, app_id, *, audience="public"):
    """Check App administration and collect only the current signed installation."""
    app = await App.get(app_id)
    if (
        app is None
        or app.workspace_id != workspace
        or app.lifecycle_state != "active"
        or not app.installed_from_library_id
        or not app.installed_artifact_fingerprint
        or not await can_admin_app(manager_id, app.id)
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
        reads = parse_static_app_reads((manifest.get("app") or {}).get("static_reads"))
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
    eligible = index.eligible(audience, index.keys)

    return (
        app,
        definition,
        manifest,
        library.manifest,
        tuple(item for item in reads if item.key in eligible),
    )


async def draft_declaration_source(manager_id, workspace, request):
    """Owner metadata only. No published principal, operational content or grants."""
    with isolated_permissions_cache():
        await profile_management.require_profile_manager(manager_id, workspace)
        manager = await get_user_node(manager_id)
        if manager is None or not manager.user_id or is_profile_user_id(manager.id):
            raise InsufficientPermissionsError("Current authenticated manager required")
        config = await profile_management.record(workspace)
        if (config.revision if config else 0) != request.expected_revision:
            raise BadRequestError("Profiles changed. Reload and try again.")
        _, _, manifest, authored, reads = await _signed_source(
            manager.id, workspace, request.app_id
        )
        return reads, manifest, authored


async def current_review_source(
    manager_id: str,
    workspace: str,
    request: InstalledStaticReadCandidates,
    *,
    serving=False,
) -> tuple[ReviewedStaticSelection, dict, dict]:
    """One current source and audience gate shared by both management surfaces."""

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
        audience = (
            profile_management.audience_of(published)
            if isinstance(published, dict)
            else ""
        )
        if (
            not published
            or audience not in {"public", "staff"}
            or not published.get("version")
        ):
            raise BadRequestError("A current published profile is required")
        actor = await current_principal(config, request.key, item)
        identity = None
        if audience == "public":
            if not profile_management.eligible_public_web_chat_profile(published):
                raise BadRequestError("Current public profile required")
            identity = await profile_management.live_public_service_identity(
                config, request.key, published["version"]
            )
        if (
            actor is None
            or (audience == "public" and identity is None)
            or await can_access_workspace(actor.id, workspace) != "guest"
        ):
            raise InsufficientPermissionsError("Current profile identity required")
        app, definition, manifest, authored, eligible_reads = await _signed_source(
            manager.id,
            workspace,
            request.app_id,
            audience="internal" if audience == "staff" else "public",
        )
        from app.agentive.services.installed_profile_templates import requested_keys

        allowed = (
            requested_keys(item.get("template"), app.installed_package_slug, app.id)
            if item.get("template")
            else None
        )
        if allowed is not None:
            eligible_reads = tuple(
                read for read in eligible_reads if read.key in allowed
            )
        selection = ReviewedStaticSelection(
            workspace_id=workspace,
            manager_id=manager.id,
            profile_key=request.key,
            revision=config.revision,
            published_version=published["version"],
            public_actor_id=identity.identity_id if identity else actor.id,
            audience="internal" if audience == "staff" else "public",
            profile_principal_id=actor.id,
            app_id=app.id,
            definition_fingerprint=definition["context"]["manifest_fingerprint"],
            artifact_fingerprint=app.installed_artifact_fingerprint,
            reads=eligible_reads,
            template_keys=frozenset(allowed) if allowed is not None else None,
        )
        return selection, manifest, authored


async def _current_static_candidates(manager_id, workspace, request):
    selection, _, _ = await current_review_source(manager_id, workspace, request)
    return selection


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

    async def refresh():
        return await prepare_installed_static_selection(manager_id, workspace, request)

    return await _open_reviewed_literals(selection, refresh)


async def open_saved_literal_check(manager_id, workspace, request):
    """Reopen only this manager's current reviewed fixed information, privately."""
    from app.agentive.services.profile_capability_settings import automatic_literals

    async def refresh():
        source, keys, _ = await automatic_literals(manager_id, workspace, request)
        return replace(
            source, reads=tuple(item for item in source.reads if item.key in keys)
        )

    return await _open_reviewed_literals(await refresh(), refresh, automatic=True)


async def _open_reviewed_literals(selection, refresh, *, automatic=False):
    """One isolated typed host. Neither path can dispatch an executable App tool."""
    import time

    from app.schemas.agentive.profile_review_policy import (
        CapabilityRule,
        ProfileReviewPolicy,
    )

    workspace = selection.workspace_id
    connection = "private-static-preview"
    requester = "synthetic-preview-" + uuid4().hex
    profile_key = (
        f"{selection.profile_key}:{selection.published_version}:static-preview"
    )
    index = ReadCapabilityAudienceIndex(
        {
            item.key: {**item.tool_declaration(), "app_id": selection.app_id}
            for item in selection.reads
        },
        {},
    )
    # Manager preview uses its original channel identity. A saved automatic
    # rule is issued to the existing non-login profile User. Never resolve it
    # from an HTTP field, visitor identifier or an administrator's login.
    principal = (
        selection.profile_principal_id if automatic else selection.public_actor_id
    )
    policy = None
    if automatic:
        policy = ProfileReviewPolicy(
            version=1,
            revision=selection.revision,
            workspace_id=workspace,
            service_principal_id=principal,
            profile_key=profile_key,
            profile_revision=selection.fingerprint(),
            audience="public",
            contract_fingerprint=index.fingerprint,
            expires_at=int(time.time()) + 300,
            rules=tuple(
                CapabilityRule(app_id=selection.app_id, key=item.key, mode="standing")
                for item in selection.reads
            ),
        )
    grant = ConnectionGrant(
        connection,
        requester,
        workspace,
        profile_key,
        "public",
        service_principal_id=principal,
        review_policy=policy,
    )

    async def current() -> bool:
        try:
            return await refresh() == selection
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
            if automatic:
                await _audit_saved_read(selection, item.key, _session.scope_key)
                if not await current():
                    raise ProfileDenied("Current profile identity required")
            return {"text": item.text}

        return read

    executor = ConnectionProfileExecutor(
        (
            ConnectionProfile(
                profile_key,
                "public",
                index.keys,
                revision=selection.fingerprint(),
                require_review_policy=automatic,
            ),
        ),
        resolve,
        authorize,
        {item.key: handler(item) for item in selection.reads},
        read_capabilities=index,
    )
    return await NativeConnectionProfile.open(executor, connection, requester)


async def _audit_saved_read(
    selection, capability: str, session_scope: str, *, managed_grant=None
) -> None:
    """Require a durable tool audit before releasing a private automatic read."""
    from app.services.change_event import emit_change_event

    try:
        event = await emit_change_event(
            actor_kind="agent",
            actor_id=(
                managed_grant.actor_id
                if managed_grant
                else selection.profile_principal_id
            ),
            actor_capability=capability,
            action="tool.invoke",
            resource_type="Tool",
            resource_id=capability,
            scope=f"ws:{selection.workspace_id}",
            before=None,
            after=None,
            details={
                "tool_key": capability,
                "app_id": selection.app_id,
                "profile_key": selection.profile_key,
                "publication": selection.published_version,
                "configuration_revision": selection.revision,
                "issuer": selection.manager_id,
                "session_scope": session_scope,
                "source": "private_signed_literal",
                **(
                    {
                        "grant_revision": managed_grant.revision,
                        "skill_path": list(managed_grant.path),
                    }
                    if managed_grant
                    else {}
                ),
                **(
                    {"actor_binding": selection.actor_binding}
                    if selection.actor_required
                    else {}
                ),
                "decision": "standing_read_admitted",
            },
        )
    except Exception as exc:
        raise ProfileDenied("Read audit unavailable") from exc
    if not event.id:
        raise ProfileDenied("Read audit unavailable")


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
