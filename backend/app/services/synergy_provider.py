"""Host provisioning for the reviewed optional Synergy bundle.

A root-owned directory and independent scope verification key are service
configuration, not App settings. Loading a scope does not activate it.
"""

import json
import os
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.synergy import PURPOSES, Purpose, PurposeId
from app.modules.synergy_discovery import Discovery, SourceDiscovery
from app.modules.synergy_presets import DEFAULT, LINKED_PRESETS
from app.services.workspace_feature_admission import ProviderAdmission, ReviewedProvider

PROVIDER = ReviewedProvider("synergy-observer", "synergy")


class Scope(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    workspace: str
    app: str
    owner: str
    actor: str
    actor_revision: str
    artifact: str
    definition: str
    needs: str
    offers: str
    need_type: str
    offer_type: str
    objective: str
    objective_revision: str
    anchor: str | None = Field(default=None, min_length=1, max_length=128)
    discovery: Discovery | SourceDiscovery | None = None
    purpose: PurposeId = DEFAULT
    relation: Purpose | None = None
    linked_requests: bool = False
    additional_requests: list[str] = Field(default_factory=list, max_length=3)
    private_operations: list[Literal["flag", "reserve"]] = Field(
        default_factory=list, max_length=2
    )
    aliases: dict[str, str] = Field(default_factory=dict, max_length=32)
    public_alias_review: Literal["deepseek-v4.1-flash"] | None = None
    chat_thread: str
    chat_title: str
    inbox: bool = False
    expires: float = Field(allow_inf_nan=False)

    @model_validator(mode="after")
    def bounded_review(self):
        """A signed plan may narrow matching to explicit names, never grant a wildcard."""
        if self.discovery:
            if (
                self.purpose in PURPOSES
                or self.anchor
                or self.additional_requests
                or self.relation
                or self.linked_requests
                or self.public_alias_review
                or self.aliases
                or self.private_operations
            ):
                raise ValueError(
                    "Discovery requires an independent, suggestion-only scope"
                )
            return self
        ids = [self.anchor, *self.additional_requests]
        if (
            len(set(ids)) != len(ids)
            or any(not key or len(key) > 128 or key == self.objective for key in ids)
            or len(set(self.private_operations)) != len(self.private_operations)
        ):
            raise ValueError("Repeated or invalid scope")
        if (self.purpose in PURPOSES) == (self.relation is not None):
            raise ValueError(
                "Use a known preset or a distinct signed purpose definition"
            )
        if self.relation:
            # Custom policies are local. A textual association can never reserve
            # anything and no user data can be promoted to the public term lane.
            if self.public_alias_review or self.aliases or not self.linked_requests:
                raise ValueError(
                    "Configured relationships require local linked evidence"
                )
            if "reserve" in self.private_operations and (
                not self.relation.unit or self.relation.concepts
            ):
                raise ValueError("Reservations require exact, measured records")
        elif self.linked_requests and (
            self.public_alias_review or self.purpose not in LINKED_PRESETS
        ):
            raise ValueError("This legacy preset does not support discovery")
        if self.public_alias_review and (
            not 1 <= len(self.aliases) <= 2 or self.private_operations
        ):
            raise ValueError("Public vocabulary review is suggestion-only and bounded")
        for alias, canonical in self.aliases.items():
            if canonical in self.aliases or any(
                not term
                or term.strip() != term
                or not term.isprintable()
                or len(term) > 64
                for term in (alias, canonical)
            ):
                raise ValueError("Invalid or chained resource alias")
        return self


def read_scope(admission: ProviderAdmission):
    """Load the signed scope for this exact installation, when still current."""
    from app.services.operational_model_signature import verify_bundle_signature

    base = os.environ.get("INTEGRAL_SYNERGY_SCOPE_DIR")
    pubkey = os.environ.get("INTEGRAL_SYNERGY_SCOPE_PUBKEY")
    if not base or not pubkey or Path(admission.app).name != admission.app:
        return None
    try:
        root = Path(base).resolve(strict=True)
        bundle = (root / admission.app).resolve(strict=True)
        if bundle.parent != root or not bundle.is_dir():
            return None
        # The operator-signed scope bundle may contain only the declared inputs.
        # Reject links and large files before calling the shared verifier.
        files = {p.name: p for p in bundle.iterdir()}
        if set(files) != {"scope.json", "notice.json", "signature.bin"} or any(
            p.is_symlink() or not p.is_file() or p.stat().st_size > 16384
            for p in files.values()
        ):
            return None
        result = verify_bundle_signature(bundle, pubkey, require_signature=True)
        if result.verified is not True or result.reason != "valid":
            return None
        scope = Scope.model_validate(json.loads(files["scope.json"].read_text()))
        if (
            (scope.workspace, scope.app, scope.artifact, scope.definition)
            != (
                admission.workspace,
                admission.app,
                admission.artifact,
                admission.definition,
            )
            or scope.owner == scope.actor
            or scope.needs == scope.offers
            or not time.time() < scope.expires
        ):
            return None
        return scope, bundle, pubkey
    except (OSError, ValueError, TypeError):
        return None


async def factory(admission: ProviderAdmission):
    """Build the reviewed observer, but never activate it from package data."""
    from app.models.nodes import App, EntryType, Track
    from app.services import native_app_notices as notices
    from app.services import synergy_observer as observer
    from app.services import synergy_vocabulary as vocab
    from app.services.hooks.registry import ToolContext
    from app.services.operational_model_signature import compute_bundle_payload
    from app.services.permissions import can_view_track, get_user_node
    from app.services.resource_location import locate_resource
    from app.services.synergy_workspace import Workspace

    if admission.provider != PROVIDER:
        return None
    supplied = read_scope(admission)
    if supplied is None:
        return None
    scope, bundle, pubkey = supplied
    authority = notices.Authority(
        bundle,
        pubkey,
        compute_bundle_payload(bundle).hex(),
        scope.chat_thread,
        scope.chat_title,
    )
    g = observer.Grant(
        workspace=scope.workspace,
        app=scope.app,
        slug=PROVIDER.package,
        principal=scope.owner,
        purpose=scope.purpose,
        relation=scope.relation,
        discovery=scope.discovery,
        anchors=(scope.anchor, *scope.additional_requests) if scope.anchor else (),
        linked_requests=scope.linked_requests,
        aliases=tuple(sorted(scope.aliases.items())),
        vocabulary_model=scope.public_alias_review or "",
        operations=tuple(scope.private_operations),
        needs=scope.needs,
        offers=scope.offers,
        need_type=scope.need_type,
        offer_type=scope.offer_type,
        write_to=scope.needs,
        recipient=scope.owner,
        epoch="",
        expires=scope.expires,
        actor=scope.actor,
        profile_version=scope.actor_revision,
        notice=authority,
        objective=scope.objective,
        objective_revision=scope.objective_revision,
    )

    async def reviewed_inputs():
        if g.discovery:
            from app.services.synergy_discovery import permitted

            if not permitted(g.discovery, g.notice.digest):
                return False
        if g.vocabulary_model and not vocab.permitted(g.aliases):
            return False
        if read_scope(admission) != supplied or not authority.valid(g):
            return False
        app = await App.get(g.app)
        owner = await get_user_node(g.principal)
        if not app or not owner or app.owner_user_id != owner.id:
            return False
        for track_id, type_id in ((g.needs, g.need_type), (g.offers, g.offer_type)):
            track = await Track.get(track_id)
            typ = await EntryType.get(type_id)
            loc = await locate_resource("track", track_id)
            if not (
                track
                and track.visibility == "private"
                and typ
                and loc
                and loc.workspace_id == g.workspace
                and loc.app_id == g.app
                and loc.track_id == track_id
                and typ.track_id == track_id
                and not typ.is_template
                and await can_view_track(g.actor, track_id)
                and await can_view_track(g.principal, track_id)
            ):
                return False
        context = ToolContext(
            user_id=g.actor,
            workspace_id=g.workspace,
            scope="app:" + g.app,
            read_only=True,
        )
        # An anchor can be withdrawn without taking unrelated requests down.
        # Every individual read, action and notification checks its own inputs.
        if not await observer.current_goal(g, context):
            return False
        if g.discovery:
            return True
        for key in g.anchors:
            if await observer.read(g, context, key, "need"):
                return True
        return False

    if not await reviewed_inputs():
        return None
    return Workspace(
        g,
        observer,
        scope.anchor or "",
        admission=admission,
        reviewed_inputs=reviewed_inputs,
        inbox_allowed=scope.inbox,
        signed_operations=tuple(scope.private_operations),
    )
