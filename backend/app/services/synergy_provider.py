"""Host provisioning for the reviewed optional Synergy bundle.

A root-owned directory and independent scope verification key are service
configuration, not App settings. Loading a scope does not activate it.
"""

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.synergy import PURPOSES, Purpose, PurposeId
from app.modules.synergy_discovery import Discovery, SourceDiscovery
from app.modules.synergy_presets import DEFAULT, LINKED_PRESETS
from app.services.workspace_feature_admission import ProviderAdmission, ReviewedProvider

PROVIDER = ReviewedProvider("synergy-observer", "synergy")


class RecordsOnly(BaseModel):
    """A signed, inert bootstrap. No actor, sources, inference or delivery."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    mode: Literal["records-v1"]
    workspace: str
    app: str
    definition: str
    artifact: str
    owner: str
    expires: float = Field(allow_inf_nan=False)

    @property
    def principal(self):
        return self.owner


class Input(BaseModel):
    """Bind the exact parent, Track and type. No wildcard or name lookup."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    app: str = Field(min_length=1, max_length=128)
    track: str = Field(min_length=1, max_length=128)
    type_id: str = Field(min_length=1, max_length=128)


class Scope(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    workspace: str
    app: str
    owner: str
    actor: str
    actor_revision: str
    artifact: str
    definition: str
    # The four legacy slots remain valid only on existing v1 plans.
    needs: str = ""
    offers: str = ""
    need_type: str = ""
    offer_type: str = ""
    inputs: list[Input] | None = Field(default=None, min_length=1, max_length=2)
    # A separate signed, Field-only installation. Never infer this from a missing goal.
    workspace_purpose: bool = False
    # A replacement approval can explicitly continue the earlier reservation ledger.
    # This reference never participates in authorisation or provider consent.
    budget_parent: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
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
        if (
            isinstance(self.discovery, SourceDiscovery)
            and self.discovery.calls is None
            and not self.workspace_purpose
        ):
            raise ValueError(
                "Uncapped discovery requires a signed private workspace scope"
            )
        if self.budget_parent and not self.workspace_purpose:
            raise ValueError("Only workspace purpose grants may carry a review budget")
        if self.workspace_purpose and (
            not self.inputs
            or self.objective != self.app
            or self.objective_revision != self.artifact
            or not self.artifact
            or self.chat_thread
            or self.chat_title
            or self.inbox
        ):
            raise ValueError(
                "Workspace purpose requires a Field-only installation binding"
            )
        if self.inputs is not None:
            if (
                not isinstance(self.discovery, SourceDiscovery)
                or self.purpose != "discover.v1"
                or any((self.needs, self.offers, self.need_type, self.offer_type))
                or len({x.track for x in self.inputs}) != len(self.inputs)
                or len({x.type_id for x in self.inputs}) != len(self.inputs)
                or not self.objective
                or not self.objective_revision
            ):
                raise ValueError("Use independent typed inputs and a reviewed goal")
        elif not all((self.needs, self.offers, self.need_type, self.offer_type)):
            raise ValueError("Incomplete source binding")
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
        if set(files) not in (
            {"scope.json", "notice.json", "signature.bin"},
            {"scope.json", "signature.bin"},
        ) or any(
            p.is_symlink() or not p.is_file() or p.stat().st_size > 16384
            for p in files.values()
        ):
            return None
        result = verify_bundle_signature(bundle, pubkey, require_signature=True)
        if result.verified is not True or result.reason != "valid":
            return None
        raw = json.loads(files["scope.json"].read_text())
        if isinstance(raw, dict) and raw.get("workspace_purpose") is True:
            if "notice.json" in files:
                return None
            scope = Scope.model_validate(raw)
        else:
            scope = (Scope if "notice.json" in files else RecordsOnly).model_validate(
                raw
            )
        if (
            (scope.workspace, scope.app, scope.artifact, scope.definition)
            != (
                admission.workspace,
                admission.app,
                admission.artifact,
                admission.definition,
            )
            or not scope.owner
            or (
                isinstance(scope, Scope)
                and (
                    scope.owner == scope.actor
                    or (not scope.inputs and scope.needs == scope.offers)
                )
            )
            or not time.time() < scope.expires
        ):
            return None
        return scope, bundle, pubkey
    except (OSError, ValueError, TypeError):
        return None


@dataclass(frozen=True)
class FieldAuthority:
    """A renewable source check. This certificate cannot address Chat or Inbox."""

    admission: ProviderAdmission
    approved: tuple
    digest: str

    def valid(self, g):
        """No authority to publish a notice, including after a policy edit."""
        return False

    def permits_read(self, g):
        """Bind the current signed configuration to the exact installation and actor."""
        from app.services.operational_model_signature import compute_bundle_payload

        if not g.workspace_purpose or g.existence_allowed or g.operations or g.write_to:
            return False
        scope, folder, _ = self.approved
        try:
            return bool(
                scope.workspace_purpose
                and read_scope(self.admission) == self.approved
                and scope.actor == g.actor
                and scope.actor_revision == g.profile_version
                and scope.owner == g.recipient == g.principal
                and scope.workspace == g.workspace
                and g.app == g.objective == scope.app
                and g.slug == PROVIDER.package
                and scope.artifact == g.objective_revision
                and scope.expires == g.expires
                and scope.discovery == g.discovery
                and tuple(scope.inputs) == g.inputs
                and scope.purpose == g.purpose
                and g.focus_goal is None
                and compute_bundle_payload(folder).hex() == self.digest
            )
        except (ValueError, OSError, TypeError):
            return False


async def factory(admission: ProviderAdmission):
    """Build the reviewed observer, but never activate it from package data."""
    from app.models.nodes import App
    from app.services import native_app_notices as notices
    from app.services import synergy_observer as observer
    from app.services import synergy_vocabulary as vocab
    from app.services.hooks.registry import ToolContext
    from app.services.operational_model_signature import compute_bundle_payload
    from app.services.permissions import get_user_node
    from app.services.synergy_workspace import Workspace

    if admission.provider != PROVIDER:
        return None
    supplied = read_scope(admission)
    if supplied is None:
        return None
    scope, bundle, pubkey = supplied
    if isinstance(scope, RecordsOnly):
        from app.services.synergy_setup import Setup

        return Setup(admission, scope, lambda: read_scope(admission) == supplied)
    inputs = tuple(scope.inputs or ())
    first, second = inputs[0] if inputs else None, (
        inputs[1] if len(inputs) == 2 else None
    )
    authority = (
        FieldAuthority(admission, supplied, compute_bundle_payload(bundle).hex())
        if scope.workspace_purpose
        else notices.Authority(
            bundle,
            pubkey,
            compute_bundle_payload(bundle).hex(),
            scope.chat_thread,
            scope.chat_title,
        )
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
        # Internal slots preserve the existing bounded worker and policy wire format.
        inputs=inputs,
        needs=first.track if first else scope.needs,
        offers=second.track if second else scope.offers,
        need_type=first.type_id if first else scope.need_type,
        offer_type=second.type_id if second else scope.offer_type,
        write_to="" if inputs else scope.needs,
        recipient=scope.owner,
        epoch="",
        expires=scope.expires,
        actor=scope.actor,
        profile_version=scope.actor_revision,
        notice=authority,
        existence_allowed=not scope.workspace_purpose,
        workspace_purpose=scope.workspace_purpose,
        destination="field" if scope.workspace_purpose else "private_inbox",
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
        if read_scope(admission) != supplied or not (
            authority.permits_read(g) if scope.workspace_purpose else authority.valid(g)
        ):
            return False
        app = await App.get(g.app)
        owner = await get_user_node(g.principal)
        if not app or not owner or app.owner_user_id != owner.id:
            return False
        from app.services.synergy_stream import inputs_current

        if not await inputs_current(g):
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
