"""Opt-in source observer. Uses Core app schedules and private graph receipts."""

import json
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from typing import Awaitable, Callable
from uuid import NAMESPACE_URL, uuid5

from jvspatial.core import Object
from jvspatial.core.context import get_default_context

from app.agentive.services import work_execution, work_items
from app.middleware.permissions_cache import isolated_permissions_cache
from app.models.nodes import App, Track
from app.modules.synergy import (
    PURPOSE_PATTERN,
    PURPOSES,
    Policy,
    Purpose,
    action,
    fits,
    observe_input,
)
from app.modules.synergy_discovery import Discovery, SourceDiscovery
from app.modules.synergy_presets import LINKED_PRESETS
from app.services import native_app_notices as notices
from app.services import synergy_vocabulary as vocab
from app.services.app_graph import create_notification_once
from app.services.app_operations.transaction_scope import (
    current_graph_transaction_database,
)
from app.services.authorization_scope import authorization_scope
from app.services.entry_listing import fetch_accessible_entries_page
from app.services.entry_read_time_fields import ReadTimeToolContext
from app.services.hooks.registry import (
    ToolContext,
    register_workspace_hooks,
    register_workspace_tools,
)
from app.services.identity_admission import identity_admission
from app.services.notification_paths import entry_path
from app.services.permissions import get_user_node
from app.services.resource_location import locate_resource
from app.services.synergy_provider import FieldAuthority
from app.services.synergy_workspace import valid_actor
from app.services.workspace_governance import ordinary_authority_only
from app.services.workspace_insights import (
    ROUTE,
    context_tool,
    insights,
    shared_context,
)
from app.services.workspace_permissions import can_access_workspace

SCHEMA = {
    "type": "object",
    "properties": {
        "policy": {"type": "object"},
        "synergy_enabled": {"type": "boolean", "default": False},
        "purpose": {"type": "string", "pattern": PURPOSE_PATTERN},
    },
    "additionalProperties": False,
}
FIELDS = ("synergy_suggestion", "synergy_source")
EMPTY = dict.fromkeys(FIELDS)
WINDOW = 25
NOTICE = "Synergy · Review a suggested connection in your workspace."
admit_effect = work_items.authorized_work_item_effect


@dataclass(frozen=True)
class Grant:
    """Trusted installation input. No user-specified track, tool or delivery URL."""

    workspace: str
    app: str
    slug: str
    principal: str
    purpose: str
    needs: str
    offers: str
    need_type: str
    offer_type: str
    write_to: str
    recipient: str
    epoch: str
    expires: float
    destination: str = "private_inbox"
    existence_allowed: bool = True
    actor: str = ""
    profile_version: str = ""
    policy: Policy | None = None
    operations: tuple[str, ...] = ()
    anchors: tuple[str, ...] = ()
    linked_requests: bool = False
    relation: Purpose | None = None
    discovery: Discovery | SourceDiscovery | None = None
    aliases: tuple[tuple[str, str], ...] = ()
    vocabulary_model: str = ""
    notice: notices.Authority | FieldAuthority | None = None
    qualify: Callable[..., Awaitable[frozenset]] | None = None
    objective: str = ""
    objective_revision: str = ""
    workspace_purpose: bool = False
    focus_goal: dict | None = None
    # Request-local, never registered as a grant or used as permission.
    goal_snapshot: tuple[dict, ...] | None = None
    inputs: tuple = ()
    authority_check: Callable[..., Awaitable[bool]] | None = None

    @property
    def spec(self):
        """Resolve the installed contract without changing a global registry."""
        return self.relation or PURPOSES[self.purpose]


class ReviewReceipt(Object):
    """Private reversible review operation receipt, keyed to the exact pair revision."""

    actor: str
    reviewer: str
    job: str
    epoch: str
    state: str
    route: str
    proposal: str
    timestamp: float


class SynergyProposal(Object):
    """Private effect receipt. Only the two live authorized Entries supply content."""

    workspace_id: str
    app_id: str
    purpose: str
    epoch: str
    anchor_id: str
    anchor_revision: str
    related_id: str
    related_revision: str
    objective: str = ""
    objective_revision: str = ""
    snapshot: str = ""
    state: str = "suggested"


_grants: dict[tuple[str, str], Grant] = {}


def install(grant: Grant):
    """Called during trusted workspace registration in each Core host process."""
    policy = grant.policy
    if policy and policy.watch_sources != isinstance(grant.discovery, SourceDiscovery):
        raise ValueError("Mismatched source authorization")
    if grant.discovery:
        from app.services.synergy_discovery import authorized

        if not authorized(grant, policy) or not grant.authority_check:
            raise ValueError("Discovery was not approved")
    if (
        (
            grant.linked_requests
            and (
                not grant.authority_check
                or not grant.anchors
                or grant.vocabulary_model
                or (not grant.relation and grant.purpose not in LINKED_PRESETS)
            )
        )
        or (
            grant.relation
            and (
                not grant.linked_requests
                or grant.aliases
                or not grant.notice
                or not grant.notice.valid(grant)
                or (policy and policy.spare and not grant.relation.unit)
                or (
                    "reserve" in grant.operations
                    and (not grant.relation.unit or grant.relation.concepts)
                )
            )
        )
        or len(grant.anchors) > 4
        or (
            grant.vocabulary_model
            and (
                grant.vocabulary_model != vocab.MODEL
                or not grant.authority_check
                or grant.operations
                or not vocab.permitted(grant.aliases)
            )
        )
        or not policy
        or not policy.enabled
        or policy.purpose != grant.purpose
        or not grant.objective
        or not grant.objective_revision
        or not grant.actor
        or grant.actor == grant.principal
        or not grant.profile_version
        or grant.expires <= time.time()
        or (policy.execute and policy.operation not in grant.operations)
        or grant.destination not in {"field", "private_inbox", "native_chat"}
        or (
            grant.destination == "native_chat"
            and not (policy.chat and grant.notice and grant.notice.valid(grant))
        )
        or (
            grant.destination == "private_inbox"
            and not (policy.inbox and grant.existence_allowed)
        )
    ):
        raise ValueError("Unapproved workspace observer")
    _register(grant)


def valid_inputs(g):
    """Context sources can never become an operation destination."""
    return bool(
        isinstance(g.discovery, SourceDiscovery)
        and g.authority_check
        and (
            (
                isinstance(g.notice, FieldAuthority)
                and g.notice.permits_read(g)
                and g.destination == "field"
                and not g.policy.chat
                and not g.policy.inbox
            )
            if g.workspace_purpose
            else (
                g.focus_goal
                and g.focus_goal["id"] == g.objective
                and g.focus_goal["version"] == g.objective_revision
            )
        )
        and not g.operations
        and not g.write_to
        and len(g.inputs) in (1, 2)
        and (g.needs, g.need_type) == (g.inputs[0].track, g.inputs[0].type_id)
        and (
            (g.offers, g.offer_type)
            == (
                (g.inputs[1].track, g.inputs[1].type_id)
                if len(g.inputs) == 2
                else ("", "")
            )
        )
        and (len(g.inputs) == 2 or not g.policy.offers)
    )


def _register(grant):
    g = grant
    if (
        not all(
            v
            for k, v in vars(g).items()
            if k
            not in (
                "workspace_purpose",
                "existence_allowed",
                "actor",
                "profile_version",
                "policy",
                "notice",
                "qualify",
                "authority_check",
                "operations",
                "anchors",
                "linked_requests",
                "relation",
                "discovery",
                "aliases",
                "vocabulary_model",
                "objective",
                "objective_revision",
                "focus_goal",
                "goal_snapshot",
                "inputs",
                *(("write_to", "offers", "offer_type") if g.inputs else ()),
            )
        )
        or (
            g.focus_goal is not None
            and (not isinstance(g.discovery, SourceDiscovery) or not g.authority_check)
        )
        or g.goal_snapshot is not None
        or g.needs == g.offers
        or (g.write_to != g.needs if not g.inputs else not valid_inputs(g))
        or g.need_type == g.offer_type
        or sum((g.purpose in PURPOSES, g.relation is not None, g.discovery is not None))
        != 1
        or (g.relation and (not g.policy or not g.authority_check))
    ):
        raise ValueError("Invalid workspace grant")
    common = {"agent_callable": False, "output_schema": {"type": "object"}}
    if (g.workspace, g.slug) in _grants:
        raise ValueError("Unregister the previous binding first")
    register_workspace_tools(
        g.workspace,
        g.slug,
        [
            {
                **common,
                "key": "synergy_observe",
                "handler_ref": "app.services.synergy_observer:observe",
                "parameters_schema": {"type": "object", "additionalProperties": False},
                "schedule": {"cron": "* * * * *", "timezone": "UTC"},
                "side_effects": "write",
                "privileged": True,
            },
            {
                **common,
                "key": "synergy_project",
                "handler_ref": "app.services.synergy_observer:project",
                "parameters_schema": {
                    "type": "object",
                    "properties": {"entry_id": {"type": "string"}},
                    "required": ["entry_id"],
                },
                "side_effects": "read_only",
            },
        ],
    )
    register_workspace_hooks(
        g.workspace,
        g.slug,
        [
            {
                "key": "synergy_detail",
                "point": "entry.precompute",
                "mode": "tool",
                "tool": "synergy_project",
                "match": {},
                "read_time_fields": list(FIELDS),
            }
        ],
    )
    if g.policy:
        tools = [context_tool(reviewed=g.authority_check is not None)]
        if g.discovery:
            from app.services.synergy_insights import read_spec

            tools.append(read_spec())
        register_workspace_tools(g.workspace, g.slug, tools)
    _grants[g.workspace, g.slug] = g


def revoke(g):
    """Drop only the fixture grant that is actually bound."""
    if _grants.get((g.workspace, g.slug)) == g:
        del _grants[g.workspace, g.slug]


async def active(g):
    """Recheck the installing owner, private parent paths and exact current settings."""
    if not g or time.time() >= g.expires:
        return None
    captured = getattr(g, "goal_snapshot", None)
    grant = replace(g, goal_snapshot=None) if captured is not None else g
    if _grants.get((g.workspace, g.slug)) != grant:
        return None
    if g.policy and (not g.actor or not await valid_actor(g)):
        return None
    with ordinary_authority_only(), isolated_permissions_cache():
        await get_default_context()._evict_from_cache(g.app)
        app = await App.get(g.app)
        if not (
            app
            and app.visibility == "private"
            and app.workspace_id == g.workspace
            and app.lifecycle_state == "active"
            and app.installed_package_slug == g.slug
            and app.source_operational_model_slug == g.slug
            and app.updated_at == g.epoch
            and app.settings.get("synergy_enabled") is True
            and app.settings.get("purpose") == g.purpose
        ):
            return None
        actor = await get_user_node(g.principal)
        if (
            not actor
            or actor.id != app.owner_user_id
            or await can_access_workspace(g.principal, g.workspace) != "owner"
        ):
            return None
        if g.inputs:
            from app.services.synergy_stream import inputs_current

            if not await inputs_current(g):
                return None
        for tid in () if g.inputs else (g.needs, g.offers):
            await get_default_context()._evict_from_cache(tid)
            track = await Track.get(tid)
            loc = await locate_resource("track", tid)
            if not (
                track
                and track.visibility == "private"
                and loc
                and loc.workspace_id == g.workspace
                and loc.app_id == g.app
            ):
                return None
        if g.authority_check is not None and not await g.authority_check(grant):
            return None
        if captured is not None:
            from app.modules.synergy_outcomes import single_scope
            from app.services.synergy_goals import active_outcomes

            current = await active_outcomes(grant)
            selected = single_scope(g)
            if (
                not getattr(grant.policy, "goal_track", "")
                or current is None
                or (selected not in current if selected else captured != current)
            ):
                return None
        return app.updated_at


def fact(g, entry, role):
    """Read only typed fields from the explicitly selected private Track."""
    track, kind = (g.needs, g.need_type) if role == "need" else (g.offers, g.offer_type)
    if (
        not entry
        or entry.track_id != track
        or entry.type_id != kind
        or entry.status != "active"
    ):
        return None
    return observe_input(
        g.spec,
        role,
        identity=entry.id,
        revision=f"{entry.record_revision}@{entry.updated_at}",
        objective=g.objective,
        fields=entry.custom_fields or {},
        title=getattr(entry, "title", ""),
        body=getattr(entry, "body", ""),
        aliases={} if g.vocabulary_model and role == "need" else dict(g.aliases),
        review_alias=bool(g.vocabulary_model),
    )


async def read(g, ctx, eid, role):
    """Rehydrate through the authorized caller at the point of use."""
    if ctx.workspace_id != g.workspace:
        return None
    return fact(g, await ctx.get_entry(eid), role)


async def current_goal(g, ctx):
    """Never reuse a relationship under a changed objective."""
    if getattr(g, "workspace_purpose", False):
        from app.services.permissions import can_view_app
        from app.services.synergy_decisions import fresh

        if not (
            isinstance(g.notice, FieldAuthority)
            and g.notice.permits_read(g)
            and ctx.user_id in (g.actor, g.principal)
            and ctx.workspace_id == g.workspace
        ):
            return False
        installation = await fresh(App, g.app)
        return bool(
            installation
            and installation.workspace_id == g.workspace
            and installation.lifecycle_state == "active"
            and installation.visibility == "private"
            and await can_view_app(ctx.user_id, g.app)
        )
    root = await ctx.get_entry(g.objective)
    if getattr(g, "inputs", ()):
        from app.services.synergy_goals import resolve

        pin = {"id": g.objective, "version": g.objective_revision}
        selected = await resolve(g, pin)
        return bool(
            selected
            and root
            and root.id == g.objective
            and root.status == "active"
            and f"{root.record_revision}@{root.updated_at}" == g.objective_revision
            and (not g.focus_goal or selected == g.focus_goal)
        )
    return bool(
        root
        and root.status == "active"
        and root.track_id == g.offers
        and f"{root.record_revision}@{root.updated_at}" == g.objective_revision
    )


def receipt(g, epoch, a, b, *, snapshot=""):
    """Pin both source revisions without storing copies of their content."""
    return {
        "workspace_id": g.workspace,
        "app_id": g.app,
        "purpose": g.purpose,
        "epoch": epoch,
        "anchor_id": a.id,
        "anchor_revision": a.revision,
        **({"snapshot": snapshot} if snapshot else {}),
        "related_id": b.id,
        "related_revision": b.revision,
        "objective": g.objective,
        "objective_revision": g.objective_revision,
    }


class ObserverPosition(Object):
    """Private scan state. One bounded set of reviewed requests, multiple pages of offers."""

    last: float = 0
    last_route: str = ""
    through: str = ""
    cursor: str = ""
    sweep: int = 0
    discovery_status: str = ""
    goal_window: str = ""
    watch_ids: list[str] = []
    watch_pages: dict[str, str] = {}
    watch_snapshot: str = ""
    # At most one independent search per newly reviewed observation set.
    challenged_snapshot: str = ""
    watch_resume: list[str] = []
    # Older verified links, newest first. References only, rechecked on read.
    insight_history: list[dict] = []
    insight_archive: list[dict] = []


class ObserverDisposition(Object):
    """Minimal local accounting for a committed work item, never a public projection."""

    job: str
    principal: str
    workspace: str
    epoch: str
    inspected: int
    matched: int
    granted: int
    sweep: int
    lease_fence: int
    role: str = "app_schedule"
    destination: str = "private_inbox"


class ObserverInterruption(Object):
    """One initial signal per reader and request, independent of worker/revision."""

    recipient: str
    workspace: str
    actor: str
    job: str
    proposal_id: str
    message_id: str = ""


def _identifier(cls, *parts: object):
    return f"o.{cls.__name__}." + uuid5(NAMESPACE_URL, json.dumps(parts)).hex


def _interruption_key(g, anchor):
    """One claim across Chat, Inbox and policy revisions."""
    return _identifier(
        ObserverInterruption,
        g.workspace,
        g.app,
        g.purpose,
        g.recipient,
        anchor,
        "initial",
    )


async def request_ids(g):
    """Explicit anchors plus bounded, authorized neighbours of one signed goal."""
    if not g.linked_requests:
        return g.anchors
    ctx = ToolContext(
        user_id=g.actor, workspace_id=g.workspace, scope="app:" + g.app, read_only=True
    )
    if not await current_goal(g, ctx):
        return ()
    nearby = await ctx.get_related_entries(
        g.objective, edge_type="REFERENCES", direction="in", limit=25
    )
    return linked_ids(g, nearby)


def linked_ids(g, nearby):
    """Stable selection within the operator-signed neighbourhood."""
    extra = sorted({e.id for e in nearby if fact(g, e, "need")} - set(g.anchors))
    return (*g.anchors, *extra)[:8]


async def _advance(g, ctx, epoch, item, tx, qualified=None):
    log_id = _identifier(ObserverDisposition, g.workspace, item.work_item_id)
    if await ObserverDisposition.get(log_id):
        return
    pos_id = _identifier(ObserverPosition, g.workspace, g.app, epoch, g.needs, g.offers)
    position, _ = await ObserverPosition.create_if_absent(id=pos_id)
    if g.policy:
        ctx = ToolContext(
            user_id=g.actor,
            workspace_id=g.workspace,
            scope="app:" + g.app,
            read_only=True,
        )
    async with isolated_for_scan():
        if g.anchors:
            # Track access alone never authorizes automatic discovery.
            ids = await request_ids(g)
            if not ids:
                raise PermissionError("Objective unavailable")
            requests = [await read(g, ctx, key, "need") for key in ids]
        else:
            needs, more = await fetch_accessible_entries_page(
                ctx.user_id,
                workspace_id=g.workspace,
                track_id=g.needs,
                limit=2,
                include_total=False,
            )
            if len(needs) != 1 or more.get("has_more"):
                raise ValueError("Explicit request scope required")
            requests = [fact(g, needs[0], "need")]
        if not position.cursor:
            latest, _ = await fetch_accessible_entries_page(
                ctx.user_id,
                workspace_id=g.workspace,
                track_id=g.offers,
                order_by=[("created_at", -1)],
                limit=1,
                include_total=False,
            )
            if latest and not latest[0].created_at:
                raise ValueError("No stable creation time")
            position.through = latest[0].created_at if latest else ""
        offers, meta = await fetch_accessible_entries_page(
            ctx.user_id,
            workspace_id=g.workspace,
            track_id=g.offers,
            filters=[{"field": "created_at", "op": "lte", "value": position.through}],
            cursor=position.cursor or None,
            order_by=[("created_at", 1)],
            limit=max(1, WINDOW // len(requests)),
            include_total=False,
        )
    if meta.get("has_more") and not meta.get("next_cursor"):
        raise ValueError("No continuation")
    if any(not e.created_at or e.created_at > position.through for e in offers):
        raise ValueError("Offer outside bounded sweep")
    if len(offers) > WINDOW:
        raise ValueError("Unbounded page")
    eligible = []
    pairs = ((a, fact(g, offer, "offer")) for a in requests if a for offer in offers)
    for a, b in pairs:
        if not fits(a, b, g.policy.spare if g.policy else 0):
            continue
        if g.qualify and (not qualified or (a, b) not in qualified):
            continue
        for eid in sorted([a.id, b.id]):
            if await tx.lock_record("node", eid, shared=True) is None:
                raise ValueError("Withdrawn evidence")
        if (
            await read(g, ctx, a.id, "need") != a
            or await read(g, ctx, b.id, "offer") != b
        ):
            raise ValueError("Source changed")
        if g.policy:
            if await tx.lock_record("node", g.objective, shared=True) is None:
                continue
            if not await current_goal(g, ctx):
                continue
            if not await insights(
                g.actor,
                g.workspace,
                g.app,
                a.id,
                b.id,
                g.objective,
                reviewed=g.authority_check is not None,
            ):
                continue
            position.last_route = ROUTE
        if b.alias:
            # Only use terms from both operator allowlists. Never send Entry content.
            pair = next((x for x in g.aliases if x == (b.alias, a.resource)), None)
            if not pair or not g.vocabulary_model or not vocab.permitted(g.aliases):
                continue
            key = _identifier(
                vocab.VocabularyReceipt,
                g.workspace,
                g.app,
                epoch,
                g.notice.digest,
                vocab.VERSION,
                pair,
            )
            check, created = await vocab.VocabularyReceipt.create_if_absent(
                id=key,
                workspace=g.workspace,
                installation=g.app,
                actor=g.actor,
                epoch=epoch,
                job=item.work_item_id,
                model=g.vocabulary_model,
                version=vocab.VERSION,
            )
            if created:
                if await active(g) != epoch:
                    raise PermissionError("Binding expired before vocabulary review")
                return key, pair
            if check.state != "equivalent":
                continue
        eligible.append((a, b))
    return await _publish(
        g,
        ctx,
        epoch,
        item,
        eligible,
        position,
        log_id,
        len(offers),
        meta.get("next_cursor") or "",
    )


async def _publish(
    g, ctx, epoch, item, eligible, position, log_id, examined, cursor, *, snapshot=""
):
    """Share the same revision receipts, channel claim and transaction across evaluators."""
    matched = granted = 0
    for a, b in eligible:
        data = receipt(g, epoch, a, b, snapshot=snapshot)
        proposal, _ = await SynergyProposal.create_if_absent(
            id=_identifier(SynergyProposal, data), **data
        )
        if g.policy:
            decision = action(g.policy, frozenset(g.operations))
            await ReviewReceipt.create_if_absent(
                id=_identifier(ReviewReceipt, proposal.id),
                actor=g.actor,
                reviewer=g.principal,
                job=item.work_item_id,
                epoch=epoch,
                state=decision,
                route=ROUTE,
                proposal=proposal.id,
                timestamp=time.time(),
            )
        matched += 1
        recipient = ToolContext(
            user_id=g.recipient,
            workspace_id=g.workspace,
            scope="entry:" + a.id,
            read_only=True,
        )
        if (
            g.destination not in ("private_inbox", "native_chat")
            or not g.existence_allowed
            or await can_access_workspace(g.recipient, g.workspace)
            not in ("owner", "admin", "member")
            or (g.discovery and g.recipient != g.principal)
            or (
                not g.discovery
                and (
                    await read(g, recipient, a.id, "need") != a
                    or await read(g, recipient, b.id, "offer") != b
                    or (
                        g.policy
                        and not (
                            await shared_context(
                                {
                                    "request": a.id,
                                    "offer": b.id,
                                    "objective": g.objective,
                                },
                                recipient,
                            )
                        )["common"]
                    )
                )
            )
        ):
            continue
        key = _interruption_key(g, sorted([a.id, b.id]) if g.discovery else a.id)
        claim, created = await ObserverInterruption.create_if_absent(
            id=key,
            recipient=g.recipient,
            workspace=g.workspace,
            actor=ctx.user_id,
            job=item.work_item_id,
            proposal_id=proposal.id,
        )
        if created and g.destination == "native_chat":
            claim.message_id = await notices.deliver(g, item, key, proposal)
            await claim.save()
            granted += 1
        elif created:
            await create_notification_once(
                user_id=g.recipient,
                identity=key.rsplit(".", 1)[1],
                type="info",
                content=NOTICE,
                metadata={},
            )
            granted += 1
    position.cursor = cursor
    if not position.cursor:
        position.sweep += 1
    position.last = time.time()
    await position.save()
    await ObserverDisposition.create_if_absent(
        id=log_id,
        job=item.work_item_id,
        principal=ctx.user_id,
        workspace=g.workspace,
        epoch=epoch,
        inspected=examined,
        matched=matched,
        granted=granted,
        destination=g.destination,
        lease_fence=item.lease_fence,
        sweep=position.sweep,
    )
    if await active(g) != epoch:
        raise PermissionError("Binding expired before commit")


@asynccontextmanager
async def isolated_for_scan():
    """Make the observation use ordinary authority and fresh permission caches."""
    with ordinary_authority_only(), isolated_permissions_cache():
        yield


async def observe(payload, ctx):
    """One bounded observation pass. No proposal is emitted by the read hook."""
    if payload or not ctx.job_id or not ctx.job_lease or ctx.read_only:
        raise PermissionError("Scheduled work required")
    g = _grants.get((ctx.workspace_id, ctx.bundle_slug))
    if not g:
        return {}
    item = await work_items._current_work_item(ctx.job_id)
    if not (
        item
        and item.origin == "app_schedule"
        and item.kind == "app_tool"
        and item.app_id == g.app
        and item.workspace_id == g.workspace
        and item.principal_id == ctx.user_id == g.principal
        and item.input_payload.get("tool_key") == "synergy_observe"
        and (item.lease_token, item.lease_fence) == ctx.job_lease
    ):
        raise PermissionError("Workspace or lease mismatch")
    execution = work_execution.build_work_execution_context(
        work_item=item,
        logical_step_key=work_execution.logical_step_key_for(kind="app_tool"),
    )
    if not await active(g):
        return {}
    if getattr(g.policy, "goal_track", ""):
        from app.services.synergy_goals import active_outcomes

        goals = await active_outcomes(g)
        if goals is None:
            return {}
        if goals and "context" in goals[0]:
            # Exactly one Outcome per scheduled job. Prioritize new/changed
            # definitions, then rotate by the last *committed* page. Never
            # merge inputs across Outcomes, including on retry.
            from app.services.synergy_discovery import next_outcome

            g = await next_outcome(g, goals)
        else:
            g = replace(g, goal_snapshot=goals)
    # A trusted optional preflight can only narrow eligibility. No network
    # while holding publication locks. The transaction re-reads exact revisions.
    qualified = await g.qualify(g, item) if g.qualify else None
    # Claim under the lease before inference. Re-enter admission and re-read the
    # entire bounded page afterwards. A lost response never grants a match.
    result = None
    for _ in range(3):
        pending = await _pass(g, ctx, item, execution, qualified, result)
        if not pending:
            return {}
        key, pair = pending
        if not await active(g):
            return {}
        if g.discovery:
            from app.services import synergy_discovery as discovery

            result = key, await discovery.infer(g, pair)
        else:
            result = key, await vocab.evaluate(pair, g.aliases)
    raise ValueError("Vocabulary budget exceeded")


async def _pass(g, ctx, item, execution, qualified, result):
    async with admit_effect(execution):
        tx = current_graph_transaction_database()
        async with identity_admission(
            (g.principal, g.recipient, g.actor or g.principal), shared=True
        ):
            async with authorization_scope(g.workspace, shared=True):
                await tx.advisory_lock("fixture-workspace-observation", g.app)
                await tx.lock_record("node", g.app, shared=True)
                epoch = await active(g)
                if not epoch:
                    return {}
                if g.discovery:
                    from app.services import synergy_discovery as discovery

                    return await discovery.advance(g, ctx, item, tx, result)
                if result:
                    key, verdict = result
                    await get_default_context()._evict_from_cache(key)
                    check = await vocab.VocabularyReceipt.get(key)
                    if (
                        not check
                        or check.job != item.work_item_id
                        or check.epoch != epoch
                        or check.state != "pending"
                    ):
                        raise PermissionError("Stale vocabulary receipt")
                    check.state = verdict
                    await check.save()
                return await _advance(g, ctx, epoch, item, tx, qualified)


async def project(payload, ctx):
    """Native read-time field, always selected by current permissions."""
    return await _project(payload, ctx)


async def _project(payload, ctx, *, expected=None):
    """Native read-time field. Never export the proposal store or raw job results."""
    eid = payload.get("entry_id")
    if (
        not eid
        or not isinstance(ctx, ReadTimeToolContext)
        or not ctx.read_only
        or ctx.scope != "entry:" + eid
        or not ctx.user_id
    ):
        return EMPTY.copy()
    g = _grants.get((ctx.workspace_id, ctx.bundle_slug))
    epoch = await active(g)
    if not epoch:
        return EMPTY.copy()
    if g.discovery:
        from app.services.synergy_discovery import landscape

        data = await landscape(g, ctx.user_id)
        for link in [data.get("proposal"), *data.get("others", [])]:
            if link and link["request"] == entry_path(eid, link["sourceTrack"]):
                return {FIELDS[0]: link["why"], FIELDS[1]: link["offer"]}
        return EMPTY.copy()
    a = await read(g, ctx, eid, "need")
    if not a or (
        g.anchors and eid not in g.anchors and eid not in await request_ids(g)
    ):
        return EMPTY.copy()
    rows = SynergyProposal.find_iter(
        {
            "context.workspace_id": g.workspace,
            "context.app_id": g.app,
            "context.purpose": g.purpose,
            "context.epoch": epoch,
            "context.anchor_id": eid,
            "context.anchor_revision": a.revision,
            "context.state": "suggested",
        },
        batch_size=WINDOW,
    )
    examined = 0
    async for row in rows:
        examined += 1
        if examined > WINDOW:
            break
        if expected and row.id != expected:
            continue
        b = await read(g, ctx, row.related_id, "offer")
        if (
            not fits(a, b, g.policy.spare if g.policy else 0)
            or row.related_revision != b.revision
        ):
            continue
        actor = ToolContext(
            user_id=g.actor or g.principal,
            workspace_id=g.workspace,
            scope="entry:" + eid,
            read_only=True,
        )
        if (
            await read(g, actor, eid, "need") != a
            or await read(g, actor, b.id, "offer") != b
            or await active(g) != epoch
        ):
            continue
        if g.policy:
            if (
                row.objective != g.objective
                or row.objective_revision != g.objective_revision
            ):
                continue
            payload = {"request": a.id, "offer": b.id, "objective": g.objective}
            if not (
                await current_goal(g, ctx)
                and await current_goal(g, actor)
                and (await shared_context(payload, ctx))["common"]
                and (await shared_context(payload, actor))["common"]
            ):
                continue
        why = (
            f"Suggested connection · {b.units} available for {a.units} requested. "
            if a.measured
            else f"Possible connection · {a.resource}. "
        )
        if b.alias:
            why += f"DeepSeek suggested that “{b.alias}” means “{a.resource}”. Check the source. "
        return {
            FIELDS[0]: why + g.spec.question,
            FIELDS[1]: entry_path(b.id, g.offers),
        }
    return EMPTY.copy()


async def runtime(g):
    """Report committed coverage only, never infer progress from web readiness."""
    from app.services.synergy_decisions import fresh
    from app.services.synergy_discovery import position_key
    from app.services.synergy_goals import active_outcomes

    # Per-Outcome reads must never inherit a pre-migration timestamp.
    # Settings shows the latest committed check among current revisions,
    # without implying that a sweep has completed for every Outcome.
    scopes = [g]
    if (
        getattr(getattr(g, "policy", None), "goal_track", "")
        and g.goal_snapshot is None
    ):
        rows = await active_outcomes(g)
        if not rows:
            return None
        if "context" in rows[0]:
            scopes = [replace(g, goal_snapshot=(row,)) for row in rows]
    pos = None
    for scope in scopes:
        current = await fresh(ObserverPosition, position_key(scope))
        if current and (not pos or current.last > pos.last):
            pos = current
    return (
        {
            "last": pos.last,
            "sweeps": pos.sweep,
            "route": pos.last_route,
            **({"discovery": pos.discovery_status} if g.discovery else {}),
        }
        if pos
        else None
    )


async def view(g, anchor, user, expected=None, *, include_chat=False):
    """Reuse the admitted read field, including current goal and source ACLs."""
    ctx = ReadTimeToolContext(
        user_id=user,
        workspace_id=g.workspace,
        scope="entry:" + anchor,
        bundle_slug=g.slug,
        read_only=True,
    )
    current = await _project({"entry_id": anchor}, ctx, expected=expected)
    if not current[FIELDS[0]]:
        return None
    a = await read(g, ctx, anchor, "need")
    if not a:
        return None
    # Control state is a read of the admitted version, never a cached action.
    rows = SynergyProposal.find_iter(
        {
            "context.workspace_id": g.workspace,
            "context.epoch": g.epoch,
            "context.anchor_id": anchor,
            "context.anchor_revision": a.revision,
        },
        batch_size=25,
    )
    count = 0
    async for row in rows:
        count += 1
        if count > 25:
            break
        if expected and row.id != expected:
            continue
        if entry_path(row.related_id, g.offers) != current[FIELDS[1]]:
            continue
        b = await read(g, ctx, row.related_id, "offer")
        if not b or b.revision != row.related_revision:
            continue
        key = _identifier(ReviewReceipt, row.id)
        await get_default_context()._evict_from_cache(key)
        effect = await ReviewReceipt.get(key)
        if (
            not effect
            or effect.actor != g.actor
            or effect.epoch != g.epoch
            or not await active(g)
        ):
            return None
        result = {
            "purpose": g.purpose,
            "labels": g.spec.display(),
            "marker": g.spec.marker(a.resource),
            "aliasReview": bool(b.alias),
            "why": current[FIELDS[0]],
            "request": entry_path(anchor, g.needs),
            "offer": current[FIELDS[1]],
            "resource": a.resource,
            "requested": a.units,
            "available": b.units,
            "action": effect.state if user == g.principal else "none",
        }
        if (
            g.authority_check
            and user == g.principal
            and effect.state in {"flag", "approval_required", "held"}
        ):
            result["reference"] = row.id
        if g.linked_requests:
            from app.services.synergy_progress import describe

            result.update(await describe(g, ctx, row, a, b, user))
        if include_chat and user == g.recipient and g.destination == "native_chat":
            claim = await ObserverInterruption.get(_interruption_key(g, anchor))
            if claim and claim.proposal_id == row.id:
                thread = await notices.conversation_for(
                    g, user, claim.message_id, row.id
                )
                if thread:
                    result.update(conversation=thread, message=claim.message_id)
        return result
    return None
