"""Private, provisioned Synergy workspace. The host supplies a reviewed observer adapter."""

import asyncio
import time
from dataclasses import replace

from jvspatial.core import Object
from jvspatial.core.context import get_default_context

from app.agentive.services import profile_management
from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    ResourceConflictError,
)
from app.models.nodes import App
from app.modules.synergy import Policy, choose_channel
from app.services import native_app_notices as notices
from app.services import workspace_feature_lifecycle as feature_lifecycle
from app.services.app_lifecycle import update_app_settings
from app.services.authorization_scope import authorization_scope
from app.services.hooks.registry import unregister_bundle_registrations
from app.services.permissions import get_user_node
from app.services.workspace_feature_admission import ProviderAdmission
from app.services.workspace_feature_lifecycle import ReviewedScope
from app.services.workspace_permissions import can_access_workspace


class Activation(Object):
    """Private approval receipt for exactly one immutable installed scope."""

    epoch: str
    reviewer: str
    actor: str
    revision: str
    expires: float
    workspace: str
    installed: str
    binding: list[str]
    reviewed_policy: dict | None = None


async def valid_actor(g):
    """A display name never confers authority."""
    config = await profile_management.record(g.workspace)
    data = config.profiles.get("staff", {}) if config else {}
    if str((data.get("published") or {}).get("version")) != g.profile_version:
        return False
    principal = await profile_management.current_principal(config, "staff", data)
    return bool(
        principal
        and principal.id == g.actor
        and await can_access_workspace(g.actor, g.workspace) == "guest"
    )


class Workspace:
    """One bounded source pair and one explicit principal, provisioned by the operator."""

    def __init__(
        self,
        g,
        observer,
        anchor,
        *,
        admission: ProviderAdmission | None = None,
        reviewed_inputs=None,
        inbox_allowed=True,
    ):
        if admission is not None and (
            (admission.workspace, admission.app, admission.provider.package)
            != (g.workspace, g.app, g.slug)
            or g.operations
        ):
            raise ValueError(
                "Optional observer requires exact install and no tool authority"
            )
        self.admission = admission
        self.reviewed_inputs = reviewed_inputs
        self.inbox_allowed = inbox_allowed
        self.template = g
        self.observer = observer
        self.anchor = anchor
        self.bound = None
        self.lock = asyncio.Lock()

    def scope(self):
        """Bind the current installation, purpose, source types and operation ceiling."""
        g = self.template
        return [
            g.workspace,
            g.app,
            g.slug,
            g.purpose,
            g.principal,
            g.needs,
            g.offers,
            g.need_type,
            g.offer_type,
            g.write_to,
            g.objective,
            g.objective_revision,
            self.anchor,
            g.notice.digest if g.notice else "",
            str(g.existence_allowed),
            *sorted(g.operations),
            *(
                (
                    "optional-provider-v1",
                    self.admission.definition,
                    self.admission.manifest_fingerprint,
                    self.admission.library,
                    self.admission.artifact,
                    self.admission.provider.provider,
                    str(self.admission.provider.version),
                )
                if self.admission
                else ()
            ),
        ]

    def stop(self):
        """Remove both scheduled and read registrations without affecting other Apps."""
        if self.bound:
            notices.detach(self.bound.workspace, self.bound.app)
            self.observer.revoke(self.bound)
            unregister_bundle_registrations(self.template.workspace, self.template.slug)
            self.bound = None

    async def _app(self):
        g = self.template
        await get_default_context()._evict_from_cache(g.app)
        app = await App.get(g.app)
        if (
            not app
            or app.workspace_id != g.workspace
            or app.lifecycle_state != "active"
            or app.visibility != "private"
            or app.installed_package_slug != g.slug
        ):
            raise InsufficientPermissionsError(message="Installation unavailable")
        return app

    async def _current_optional_review(self, g):
        """Re-read the exact durable activation inside the caller's authority scope."""
        if self.admission is None or not g.policy or g.operations:
            return False
        rid = self.observer._identifier(Activation, g.workspace, g.app, g.epoch)

        async def verify(_scope):
            app = await self._app()
            owner = await get_user_node(g.principal)
            if (
                not owner
                or app.owner_user_id != owner.id
                or app.updated_at != g.epoch
                or not app.settings.get("synergy_enabled")
                or Policy.model_validate(app.settings["policy"]) != g.policy
                or await can_access_workspace(g.principal, g.workspace) != "owner"
                or not await valid_actor(g)
            ):
                return False
            await get_default_context()._evict_from_cache(rid)
            receipt = await Activation.get(rid)
            if not (
                receipt
                and receipt.workspace == g.workspace
                and receipt.installed == g.app
                and receipt.binding == self.scope()
                and receipt.reviewed_policy == g.policy.model_dump()
                and receipt.reviewer == g.principal == g.recipient
                and receipt.actor == g.actor
                and receipt.revision == g.profile_version
                and receipt.epoch == g.epoch
                and receipt.expires > time.time()
                and (not g.policy.inbox or self.inbox_allowed)
                and (self.reviewed_inputs is None or await self.reviewed_inputs())
            ):
                return False
            return g.destination != "native_chat" or bool(await notices.destination(g))

        return await feature_lifecycle.lifecycle.admit_reviewed_scope(
            ReviewedScope(self.admission, rid), verify
        )

    async def restore(self):
        """Settings without the matching server review receipt never start the clock."""
        self.stop()
        app = await self._app()
        g = self.template
        if not app.settings or not app.settings.get("synergy_enabled"):
            return
        policy = Policy.model_validate(app.settings["policy"])
        if (
            not policy.enabled
            or policy.purpose != g.purpose
            or not await valid_actor(g)
        ):
            return
        receipt = await Activation.get(
            self.observer._identifier(Activation, g.workspace, g.app, app.updated_at)
        )
        if (
            not receipt
            or receipt.binding != self.scope()
            or receipt.reviewer != g.principal
            or receipt.epoch != app.updated_at
            or receipt.actor != g.actor
            or receipt.revision != g.profile_version
            or receipt.expires <= time.time()
        ):
            return
        channels = {"inbox"} if g.existence_allowed and self.inbox_allowed else set()
        if policy.chat:
            if not g.notice or not g.notice.valid(g):
                return
            channels.add("chat")
        route = choose_channel(policy, frozenset(channels))
        self.bound = replace(
            g,
            epoch=app.updated_at,
            policy=policy,
            expires=min(g.expires, receipt.expires),
            destination={"inbox": "private_inbox", "chat": "native_chat"}.get(
                route, "field"
            ),
            recipient=receipt.reviewer,
            authority_check=self._current_optional_review if self.admission else None,
        )
        if self.admission and not await self._current_optional_review(self.bound):
            self.bound = None
            return
        if route == "chat":
            notices.attach(g.workspace, g.app, self)
        self.observer.install(self.bound)
        if not await self.observer.active(self.bound):
            self.stop()

    async def configure(self, user, update):
        """Admit only an exact policy version. An administrator can stop a stale binding."""
        g = self.template
        async with self.lock:
            app = await self._app()
            if update is not None:
                if set(update) not in (
                    {"version", "policy"},
                    {"version", "policy", "consent"},
                ):
                    raise BadRequestError(message="Unexpected configuration")
                try:
                    policy = Policy.model_validate(update["policy"])
                    if (
                        policy.purpose != g.purpose
                        or (
                            policy.chat
                            and (
                                not g.notice
                                or not g.notice.valid(g)
                                or update.get("consent") != g.notice.digest
                            )
                        )
                        or (policy.execute and policy.operation not in g.operations)
                        or policy.inbox
                        and not (g.existence_allowed and self.inbox_allowed)
                    ):
                        raise ValueError("Not provisioned")
                except ValueError as exc:
                    raise BadRequestError(
                        message="Unavailable grant, source or destination"
                    ) from exc
                async with authorization_scope(g.workspace, authority_mutation=True):
                    app = await self._app()
                    if update["version"] != app.updated_at:
                        raise ResourceConflictError(
                            message="Settings changed. Reopen this workspace."
                        )
                    if await can_access_workspace(user, g.workspace) not in (
                        "owner",
                        "admin",
                    ):
                        raise InsufficientPermissionsError(
                            message="Administration required"
                        )
                    if (
                        policy.enabled
                        and self.admission
                        and (
                            self.admission
                            != await feature_lifecycle.lifecycle.setup(
                                g.workspace, g.app, self.admission.provider.provider
                            )
                            or (
                                self.reviewed_inputs is not None
                                and not await self.reviewed_inputs()
                            )
                            or policy.execute
                            or not (owner := await get_user_node(user))
                            or app.owner_user_id != owner.id
                            or await can_access_workspace(user, g.workspace) != "owner"
                        )
                    ):
                        raise InsufficientPermissionsError(
                            message="Current provider and workspace owner approval required"
                        )
                    if policy.enabled and (
                        user != g.principal
                        or not await valid_actor(g)
                        or time.time() >= g.expires
                    ):
                        raise InsufficientPermissionsError(
                            message="Scope requires renewed owner review"
                        )
                    if policy.chat and not await notices.destination(
                        replace(g, recipient=user)
                    ):
                        raise InsufficientPermissionsError(
                            message="No authorized conversation"
                        )
                    self.stop()
                    result = await update_app_settings(
                        app_id=g.app,
                        actor_id=user,
                        settings={
                            "policy": policy.model_dump(),
                            "purpose": policy.purpose,
                            "synergy_enabled": policy.enabled,
                        },
                    )
                    app = await self._app()
                    if app.settings != result["settings"]:
                        raise ResourceConflictError(message="Settings changed")
                    if policy.enabled:
                        await Activation.create(
                            id=self.observer._identifier(
                                Activation, g.workspace, g.app, app.updated_at
                            ),
                            epoch=app.updated_at,
                            workspace=g.workspace,
                            installed=g.app,
                            reviewer=user,
                            actor=g.actor,
                            revision=g.profile_version,
                            expires=g.expires,
                            binding=self.scope(),
                            reviewed_policy=(
                                policy.model_dump() if self.admission else None
                            ),
                        )
                await self.restore()
            policy = Policy.model_validate((app.settings or {}).get("policy", {}))
            running = bool(self.bound and await self.observer.active(self.bound))
            status = await self.observer.runtime(self.bound) if running else None
            return {
                "policy": policy.model_dump(),
                "version": app.updated_at,
                "owner": user == g.principal,
                "chatOffer": (
                    {"title": g.notice.title, "consent": g.notice.digest}
                    if user == g.principal and g.notice and g.notice.valid(g)
                    else None
                ),
                "running": running,
                "status": status,
                "reviewer": "Dispatch reviewer",
                "actionsAllowed": bool(g.operations),
                "inboxAllowed": self.inbox_allowed,
                "expires": int(g.expires),
            }

    async def project(self, user):
        """Serve only the same entitled current explanation and links as Entry detail."""
        g = self.bound
        if not g or not await self.observer.active(g):
            return {"enabled": False}
        return {
            "enabled": True,
            "proposal": await self.observer.view(
                g, self.anchor, user, include_chat=True
            ),
        }

    async def review(self, g, proposal):
        """A historical reference may never switch to a different suggestion."""
        if self.bound != g or not await self.observer.active(g):
            return None
        return await self.observer.view(g, self.anchor, g.recipient, expected=proposal)
