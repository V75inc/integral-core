"""Private persistent lifecycle of an inert profile-bound operation actor.

No policy resolver, App dispatcher, tool catalogue, visitor or service login
uses these records. This slice establishes a canonical owner-managed identity
only. A future reviewed grant/effect contract must separately admit it.
"""

from uuid import uuid4

from jvspatial.core.context import get_default_context
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.agentive.services import profile_management
from app.agentive.services.profile_principals import current_principal
from app.api.errors import BadRequestError, InsufficientPermissionsError
from app.config import settings
from app.exceptions import AuthorizationUnavailableError
from app.middleware.permissions_cache import isolated_permissions_cache
from app.models.nodes import is_profile_user_id
from app.schemas.agentive.connection_profiles import (
    ManagedOperationActorRevision,
    ProfileKey,
)
from app.services.app_operations.transaction_scope import graph_transaction_available
from app.services.permissions import get_user_node
from app.services.sharing_write_scope import emit_sharing_change, sharing_write_scope
from app.services.workspace_permissions import can_access_workspace
from app.utils.time import utc_now_iso


class ManagedOperationActorIdentity(BaseModel):
    """Opaque identity bound one-to-one to one exact workspace/profile lifecycle."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    identity_id: str = Field(pattern=r"^mopa_[a-f0-9]{32}$", repr=False)
    workspace_id: str = Field(min_length=1, max_length=256)
    profile_key: ProfileKey
    published_version: int = Field(gt=0)
    created_by: str = Field(min_length=1, max_length=256)
    created_at: str = Field(min_length=1, max_length=64)
    updated_by: str = Field(min_length=1, max_length=256)
    updated_at: str = Field(min_length=1, max_length=64)
    revoked_by: str | None = Field(default=None, min_length=1, max_length=256)
    revoked_at: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def consistent_revocation(self) -> "ManagedOperationActorIdentity":
        """An incomplete lifecycle record is unavailable, not silently repaired."""
        if (self.revoked_by is None) != (self.revoked_at is None):
            raise ValueError("Incomplete managed operation actor revocation")
        return self


def _enabled(workspace: str) -> bool:
    return (
        bool(workspace)
        and workspace in settings.INTEGRAL_MANAGED_PROFILE_ACTOR_WORKSPACE_ALLOWLIST
    )


async def _manager(actor: str, workspace: str):
    await profile_management.require_profile_manager(actor, workspace)
    user = await get_user_node(actor)
    if user is None or not user.user_id or is_profile_user_id(user.id):
        raise InsufficientPermissionsError("Current authenticated manager required")
    return user


def _records(config) -> dict[str, ManagedOperationActorIdentity]:
    raw = config.managed_operation_actor_identities
    if not isinstance(raw, dict) or len(raw) > 100:
        raise AuthorizationUnavailableError()
    try:
        identities = {
            key: ManagedOperationActorIdentity.model_validate(value)
            for key, value in raw.items()
        }
    except ValidationError as exc:
        raise AuthorizationUnavailableError() from exc
    if any(
        key != identity.profile_key
        or identity.workspace_id != config.workspace_id
        or identity.published_version > config.revision
        for key, identity in identities.items()
    ) or len({identity.identity_id for identity in identities.values()}) != len(
        identities
    ):
        raise AuthorizationUnavailableError()
    return identities


async def _eligible_publication(config, key: str) -> int | None:
    """Resolve an explicit current profile; no active public channel is admitted."""
    item = config.profiles.get(key, {})
    published = item.get("published")
    if not isinstance(published, dict) or published.get("key") != key:
        return None
    version = published.get("version")
    if type(version) is not int or not 0 < version <= config.revision:
        return None
    if key in config.bindings.values():
        return None
    if profile_management.audience_of(published) == "public":
        if (
            config.public_web_chat.get("enabled")
            or not profile_management.eligible_public_web_chat_profile(published)
            or await profile_management.live_public_service_identity(
                config, key, version
            )
            is None
        ):
            return None
    elif (
        profile_management.audience_of(published) != "staff"
        or key not in config.native_chat_profiles
    ):
        return None
    principal = await current_principal(config, key, item)
    if (
        principal is None
        or await can_access_workspace(principal.id, config.workspace_id) != "guest"
    ):
        return None
    return version


async def _projection(config) -> dict:
    identities = _records(config) if config is not None else {}
    result = {}
    for key, identity in identities.items():
        if identity.revoked_at is not None:
            state = "revoked"
        elif (
            not _enabled(config.workspace_id)
            or await _eligible_publication(config, key) != identity.published_version
        ):
            state = "stale"
        else:
            state = "provisioned"
        result[key] = {"state": state, "published_version": identity.published_version}
    return {
        "revision": config.revision if config else 0,
        "actors": result,
        "activation_supported": False,
    }


async def _change_reply(config, key: str) -> dict:
    result = await _projection(config)
    # A manager can withdraw an existing identity after opt-in is removed,
    # but this does not reopen the disabled inspection surface.
    if not _enabled(config.workspace_id):
        result["actors"] = {key: result["actors"][key]}
    return result


async def inspect_operation_actors(actor: str, workspace: str) -> dict:
    """Return manager-only status; opaque identity values never leave Core."""
    with isolated_permissions_cache():
        await _manager(actor, workspace)
        if not _enabled(workspace):
            raise InsufficientPermissionsError(
                "Managed operation actor preview is disabled"
            )
        return await _projection(await profile_management.record(workspace))


async def change_operation_actor(
    actor: str,
    workspace: str,
    request: ManagedOperationActorRevision,
    *,
    revoke: bool = False,
) -> dict:
    """Persist or revoke one inert identity under canonical owner/graph fences.

    Creation and renewal need exact workspace operator opt-in. Withdrawal of
    an existing identity remains available to its workspace manager after
    opt-in is removed. Revoked identities cannot be reused in this slice.
    """
    if not graph_transaction_available(get_default_context().database):
        raise AuthorizationUnavailableError()
    async with sharing_write_scope(
        workspace, principal_ids=(actor,), active_principal_ids=(actor,)
    ):
        manager = await _manager(actor, workspace)
        config = await profile_management.record(workspace)
        if config is None or config.revision != request.expected_revision:
            raise BadRequestError("Profiles changed. Reload and try again.")
        identities = _records(config)
        previous = identities.get(request.key)
        now = utc_now_iso()
        if revoke:
            if previous is None:
                raise BadRequestError("Managed operation actor unavailable")
            if previous.revoked_at is not None:
                return await _change_reply(config, request.key)
            identity = previous.model_copy(
                update={
                    "revoked_at": now,
                    "revoked_by": manager.id,
                    "updated_at": now,
                    "updated_by": manager.id,
                }
            )
            change = "revoke"
        else:
            if not _enabled(workspace):
                raise InsufficientPermissionsError(
                    "Managed operation actor preview is disabled"
                )
            version = await _eligible_publication(config, request.key)
            if version is None:
                raise BadRequestError("Current isolated published profile required")
            if previous is not None:
                if previous.revoked_at is not None:
                    raise BadRequestError("Revoked actor cannot be provisioned again")
                if previous.published_version == version:
                    return await _change_reply(config, request.key)
                identity = previous.model_copy(
                    update={
                        "published_version": version,
                        "updated_at": now,
                        "updated_by": manager.id,
                    }
                )
                change = "reconfirm"
            else:
                identity = ManagedOperationActorIdentity(
                    identity_id="mopa_" + uuid4().hex,
                    workspace_id=workspace,
                    profile_key=request.key,
                    published_version=version,
                    created_at=now,
                    created_by=manager.id,
                    updated_at=now,
                    updated_by=manager.id,
                )
                change = "provision"
        identities[request.key] = identity
        revision = config.revision + 1
        database = get_default_context().database
        updated = await database.find_one_and_update(
            "node",
            {"id": config.id, "context.revision": config.revision},
            {
                "$set": {
                    "context.revision": revision,
                    "context.managed_operation_actor_identities": {
                        key: item.model_dump() for key, item in identities.items()
                    },
                }
            },
        )
        if updated is None:
            raise BadRequestError("Profiles changed. Reload and try again.")

        # Reuse the canonical relationship lifecycle outbox. Audit is a
        # workspace configuration fact, not a Policy grant or App effect.
        from app.services.change_event import emit_change_event

        await emit_sharing_change(
            clock={"id": config.id, "context": {"revision": revision}},
            emitter=emit_change_event,
            actor_kind="human",
            actor_id=manager.id,
            action="workspace.update",
            resource_type="Workspace",
            resource_id=workspace,
            scope=f"ws:{workspace}",
            before=None,
            after={
                "profile_operation_actor_change": change,
                "profile_key": request.key,
                "published_version": identity.published_version,
                "configuration_revision": revision,
            },
        )
    # Read the committed graph, not the prepared candidate or uncommitted row.
    with isolated_permissions_cache():
        await _manager(actor, workspace)
        committed = await profile_management.record(workspace)
        if committed is None:
            raise AuthorizationUnavailableError()
        return await _change_reply(committed, request.key)
