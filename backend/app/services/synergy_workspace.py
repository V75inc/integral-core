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
from app.modules.synergy_discovery import BROAD_PURPOSE, SourceDiscovery
from app.services import native_app_notices as notices
from app.services import synergy_decisions, synergy_discovery, synergy_goals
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
    goal_ref: dict | None = None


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
    """One scoped installation. The signed input ceiling is independent of its records."""

    def __init__(
        self,
        g,
        observer,
        anchor,
        *,
        admission: ProviderAdmission | None = None,
        reviewed_inputs=None,
        inbox_allowed=True,
        signed_operations=(),
    ):
        if admission is not None and (
            (admission.workspace, admission.app, admission.provider.package)
            != (g.workspace, g.app, g.slug)
            or g.operations != signed_operations
            or any(op not in {"flag", "reserve"} for op in signed_operations)
            or (
                signed_operations
                and (not reviewed_inputs or not g.notice or not g.anchors)
            )
        ):
            raise ValueError("Unreviewed installation or operation")
        self.signed_operations = signed_operations
        self.admission = admission
        self.reviewed_inputs = reviewed_inputs
        self.inbox_allowed = inbox_allowed
        self.template = g
        self.observer = observer
        self.anchor = anchor
        self.bound = None
        self.lock = asyncio.Lock()

    @property
    def managed_catalog(self):
        if self.admission and isinstance(self.template.discovery, SourceDiscovery):
            return self.template.app
        return None

    @property
    def navigation_app_id(self):
        return self.template.app

    async def navigation_sources(self, user):
        """Only the reviewed installation can classify its own inputs."""
        g = self.template
        if (
            user != g.principal
            or not self.admission
            or not isinstance(g.discovery, SourceDiscovery)
            or getattr(g, "inputs", ())
            or not self.reviewed_inputs
            or not await self.reviewed_inputs()
        ):
            return frozenset()
        return await synergy_goals.source_tracks(g)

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
                ("context-v2", *(item.app for item in g.inputs))
                if getattr(g, "inputs", ())
                else ()
            ),
            *(("linked-requests-v1", *g.anchors) if g.linked_requests else ()),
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
        if (
            self.admission is None
            or not g.policy
            or g.operations != self.signed_operations
        ):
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
                or (
                    g.policy.execute
                    and g.policy.operation not in self.signed_operations
                )
            ):
                return False
            await get_default_context()._evict_from_cache(rid)
            receipt = await Activation.get(rid)
            if not (
                receipt
                and (
                    (receipt.goal_ref is None and g.focus_goal is None)
                    or (
                        g.focus_goal is not None
                        and await synergy_goals.resolve(g, receipt.goal_ref)
                        == g.focus_goal
                    )
                )
                and receipt.workspace == g.workspace
                and receipt.installed == g.app
                and receipt.binding == self.scope()
                and receipt.reviewed_policy is not None
                and {
                    "intent": "",
                    "cloud_review": False,
                    "watch_sources": False,
                    **receipt.reviewed_policy,
                }
                == g.policy.model_dump()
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
            or not synergy_discovery.compatible(g, policy)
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
            or (getattr(g, "workspace_purpose", False) and receipt.goal_ref is not None)
            or (
                getattr(g, "inputs", ())
                and not getattr(g, "workspace_purpose", False)
                and receipt.goal_ref
                != {"id": g.objective, "version": g.objective_revision}
            )
        ):
            return
        focus = (
            await synergy_goals.resolve(g, receipt.goal_ref)
            if receipt.goal_ref
            else None
        )
        if receipt.goal_ref and not focus:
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
            focus_goal=focus,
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
            if update is not None and "progress" in update:
                from app.services.synergy_progress import record

                return await record(self, user, update)
            if update is not None and "decision" in update:
                return await synergy_decisions.decide(self, user, update)
            if update is not None and "setup" in update:
                await synergy_goals.provision(self, user, update)
                update = None
            app = await self._app()
            if update is not None:
                if set(update).difference({"goal"}) not in (
                    {"version", "policy"},
                    {"version", "policy", "consent"},
                ):
                    raise BadRequestError(message="Unexpected configuration")
                try:
                    policy = Policy.model_validate(update["policy"])
                    # Only an explicitly empty choice selects the default. Omitted
                    # intent cannot silently broaden an existing approval.
                    if (
                        g.discovery
                        and not policy.goal_track
                        and not policy.intent
                        and "intent" in policy.model_fields_set
                    ):
                        policy = policy.model_copy(update={"intent": BROAD_PURPOSE})
                    if (
                        policy.purpose != g.purpose
                        or not synergy_discovery.compatible(g, policy)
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
                    prior_track = ((app.settings or {}).get("policy") or {}).get(
                        "goal_track"
                    )
                    if prior_track and policy.goal_track != prior_track:
                        raise BadRequestError(
                            message="Use the Goals track to change outcomes"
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
                            or (
                                policy.execute
                                and policy.operation not in self.signed_operations
                            )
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
                    previous = await synergy_decisions.fresh(
                        Activation,
                        self.observer._identifier(
                            Activation, g.workspace, g.app, app.updated_at
                        ),
                    )
                    goal_ref = await synergy_goals.approve(
                        self, policy, update, previous and previous.goal_ref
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
                            goal_ref=goal_ref,
                            reviewed_policy=(
                                policy.model_dump() if self.admission else None
                            ),
                        )
                await self.restore()
            policy = Policy.model_validate(
                (app.settings or {}).get("policy") or {"purpose": g.purpose}
            )
            running = bool(self.bound and await self.observer.active(self.bound))
            status = await self.observer.runtime(self.bound) if running else None
            profile = await profile_management.record(g.workspace)
            published = (
                (profile.profiles.get("staff", {}).get("published") or {})
                if profile
                else {}
            )
            record_options = {}
            if (
                self.admission
                and isinstance(g.discovery, SourceDiscovery)
                and not getattr(g, "workspace_purpose", False)
                and user == g.principal
            ):
                receipt = await synergy_decisions.fresh(
                    Activation,
                    self.observer._identifier(
                        Activation, g.workspace, g.app, app.updated_at
                    ),
                )
                pin = (
                    {"id": g.objective, "version": g.objective_revision}
                    if getattr(g, "inputs", ())
                    else receipt and receipt.goal_ref
                )
                record_options["records"] = await synergy_goals.options(g, pin)
                if getattr(g, "inputs", ()):
                    selected = record_options["records"].get("selected")
                    record_options["records"]["bound"] = True
                    record_options["records"]["choices"] = [
                        row
                        for row in record_options["records"]["choices"]
                        if row["id"] == selected
                    ]
            return {
                **record_options,
                "policy": policy.model_dump(),
                "version": app.updated_at,
                "owner": user == g.principal,
                "chatOffer": (
                    {"title": g.notice.title, "consent": g.notice.digest}
                    if user == g.principal and g.notice and g.notice.valid(g)
                    else None
                ),
                "linkedRequests": g.linked_requests,
                "labels": (
                    synergy_discovery.labels() if g.discovery else g.spec.display()
                ),
                **(
                    {
                        "discovery": {
                            "model": g.discovery.model,
                            "defaultIntent": BROAD_PURPOSE,
                            "calls": g.discovery.calls,
                            **(await synergy_discovery.settings(g, user)),
                        }
                    }
                    if g.discovery
                    else {}
                ),
                "running": running,
                "status": status,
                "reviewer": published.get("name") or "Scoped reviewer",
                **(
                    {"vocabularyModel": g.vocabulary_model}
                    if g.vocabulary_model
                    else {}
                ),
                "actionsAllowed": bool(g.operations),
                "operations": list(g.operations),
                "inboxAllowed": self.inbox_allowed,
                "expires": int(g.expires),
            }

    async def project(self, user):
        """Serve only the same entitled current explanation and links as Entry detail."""
        g = self.bound
        if not g or not await self.observer.active(g):
            return {"enabled": False}
        if g.discovery:
            data = await synergy_discovery.landscape(g, user)
            if self.bound != g or not await self.observer.active(g):
                return {"enabled": False}
            return {"enabled": True, **data}
        if g.linked_requests:
            from app.services.synergy_progress import landscape

            context = await landscape(g, user)
            if self.bound != g or not await self.observer.active(g):
                return {"enabled": False}
            return {"enabled": True, **context}
        items = []
        for anchor in g.anchors or (self.anchor,):
            item = await self.observer.view(g, anchor, user, include_chat=True)
            if item:
                items.append(item)
        return {
            "enabled": True,
            "proposal": items[0] if items else None,
            **({"others": items[1:]} if len(items) > 1 else {}),
        }

    async def review(self, g, proposal):
        """A historical reference may never switch to a different suggestion."""
        if self.bound != g or not await self.observer.active(g):
            return None
        if g.discovery:
            return await synergy_discovery.landscape(g, g.recipient, expected=proposal)
        if g.linked_requests:
            row = await self.observer.SynergyProposal.get(proposal)
            if (
                not row
                or row.workspace_id != g.workspace
                or row.app_id != g.app
                or row.epoch != g.epoch
            ):
                return None
            return await self.observer.view(
                g, row.anchor_id, g.recipient, expected=proposal
            )
        for anchor in g.anchors or (self.anchor,):
            item = await self.observer.view(g, anchor, g.recipient, expected=proposal)
            if item:
                return item
        return None
