"""Read-only preparation of a managed staff profile operation authority contract.

This is an admin authoring preview, not an active grant. The generic Policy
management and execution contracts remain unchanged. A future reviewed actor
lifecycle must revalidate these facts at issuance and at each effect; no
consumer can use this descriptor as an execution permission.
"""

from dataclasses import asdict, dataclass

from pydantic import ValidationError

from app.agentive.services import profile_management
from app.agentive.services.profile_principals import current_principal
from app.api.errors import BadRequestError, InsufficientPermissionsError
from app.contracts.operations import canonical_request_hash
from app.middleware.permissions_cache import isolated_permissions_cache
from app.models.nodes import App, is_profile_user_id
from app.schemas.access_delegation import ActionAuthorization
from app.schemas.agentive.connection_profiles import ManagedOperationProvisioningPreview
from app.services.access_delegation import action_role_delegable, current_definition
from app.services.app_operations.dispatch import operation_declaration_fingerprint
from app.services.app_operations.registry import get_app_operation
from app.services.entitlements import require_installed_app_entitlement
from app.services.permissions import get_user_node
from app.services.workspace_permissions import can_access_workspace


@dataclass(frozen=True)
class OperationProvisioningCandidate:
    """Exact server-resolved authoring facts; no authority or bearer credential."""

    workspace_id: str
    profile_key: str
    profile_revision: int
    published_revision: int
    service_actor_id: str
    issuer_id: str
    app_id: str
    operation_key: str
    declaration_fingerprint: str
    author_invocation: str

    def preview(self) -> dict:
        """Safe manager projection; no raw service-principal identifiers."""
        return {
            "state": "preview_only",
            "activation_supported": False,
            "profile_key": self.profile_key,
            "profile_revision": self.profile_revision,
            "published_revision": self.published_revision,
            "scope": f"app:{self.app_id}",
            "action": f"app:{self.app_id}:{self.operation_key}",
            "app_id": self.app_id,
            "operation_key": self.operation_key,
            "app_review_mode": self.author_invocation,
            "declaration_fingerprint": self.declaration_fingerprint,
            "candidate_fingerprint": canonical_request_hash(asdict(self)),
            "reason": "managed_profile_operation_actor_contract_required",
        }


def _narrow_authoring_contract(spec: dict) -> str:
    """First preview slice: one explicitly declared existing-Entry update.

    Neither arbitrary CRUD nor operations that run external effects/target
    resolvers are eligible here. Author review mode is not overridden.
    """
    schema = spec.get("input_schema") or {}
    mode = spec.get("agent_invocation", "staged")
    if (
        spec.get("kind") != "execute"
        or spec.get("idempotency_key") != "required"
        or mode not in {"direct", "staged"}
        or not spec.get("authorization")
        or schema.get("type") != "object"
        or schema.get("additionalProperties") is not False
    ):
        raise BadRequestError("Operation is not eligible for this provisioning preview")
    try:
        declaration = ActionAuthorization.model_validate(spec["authorization"])
    except ValidationError as exc:
        raise BadRequestError(
            "Current operation authorization declaration required"
        ) from exc
    target = declaration.targets[0] if len(declaration.targets) == 1 else None
    mutation = declaration.mutations[0] if len(declaration.mutations) == 1 else None
    if (
        declaration.effects
        or declaration.target_resolver
        or target is None
        or target.kind != "entry"
        or target.input not in schema.get("required", [])
        or schema.get("properties", {}).get(target.input, {}).get("type") != "string"
        or mutation is None
        or mutation.kind != "update"
        or not (mutation.fields or mutation.top_level)
    ):
        raise BadRequestError("Operation is not eligible for this provisioning preview")
    return mode


async def prepare_operation_candidate(
    manager_id: str, workspace: str, request: ManagedOperationProvisioningPreview
) -> OperationProvisioningCandidate:
    """Bind a current admin, named actor and exact installed App declaration.

    No policy is written, no call is dispatched and no grant can be activated
    by this function. Existing role delegation is checked for authoring
    eligibility only; any eventual operation still needs full target authority.
    """
    with isolated_permissions_cache():
        await profile_management.require_profile_manager(manager_id, workspace)
        manager = await get_user_node(manager_id)
        if manager is None or not manager.user_id or is_profile_user_id(manager.id):
            raise InsufficientPermissionsError("Current authenticated manager required")
        found = await profile_management.record(workspace)
        if found is None or found.revision != request.expected_revision:
            raise BadRequestError("Profiles changed. Reload and try again.")
        item = found.profiles.get(request.key, {})
        published = item.get("published")
        if (
            not published
            or profile_management.audience_of(published) != "staff"
            or request.key not in found.native_chat_profiles
            or found.public_web_chat.get("profile_key") == request.key
        ):
            raise BadRequestError("A published native staff profile is required")
        service_actor = await current_principal(found, request.key, item)
        if (
            service_actor is None
            or not is_profile_user_id(service_actor.id)
            or await can_access_workspace(service_actor.id, workspace) != "guest"
        ):
            raise InsufficientPermissionsError("Current managed profile actor required")
        app = await App.get(request.app_id)
        if (
            app is None
            or app.workspace_id != workspace
            or app.lifecycle_state != "active"
        ):
            raise InsufficientPermissionsError("Current App in this workspace required")
        await require_installed_app_entitlement(app)
        spec = get_app_operation(workspace, app.id, request.operation_key)
        if not spec:
            raise BadRequestError("Declared App operation unavailable")
        _, definition = await current_definition(app.id)
        if spec.get("_definition_fingerprint") != definition["context"].get(
            "manifest_fingerprint"
        ):
            raise BadRequestError("Current App declaration required")
        mode = _narrow_authoring_contract(spec)
        if not await action_role_delegable(
            principal_id=manager.id,
            app_id=app.id,
            operation_key=request.operation_key,
        ):
            raise InsufficientPermissionsError("Current delegable App role required")
        return OperationProvisioningCandidate(
            workspace_id=workspace,
            profile_key=request.key,
            profile_revision=found.revision,
            published_revision=published["version"],
            service_actor_id=service_actor.id,
            issuer_id=manager.id,
            app_id=app.id,
            operation_key=request.operation_key,
            declaration_fingerprint=operation_declaration_fingerprint(spec, app),
            author_invocation=mode,
        )
