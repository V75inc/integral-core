"""Purpose-directed discovery inside the existing signed observer and its lease."""

import json
import os
import time

import httpx
from jvspatial.core import Object

from app.modules.synergy_discovery import (
    PROMPT,
    REVIEW,
    VERSION,
    Audit,
    Excerpt,
    Output,
    grounded,
    packet,
)
from app.services import native_app_notices as notices
from app.services import synergy_vocabulary as provider
from app.services.notification_paths import entry_path
from app.services.synergy_decisions import fresh
from app.services.workspace_insights import ROUTE, goal_sources, insights

ENV = "INTEGRAL_SYNERGY_APPROVED_EXCERPTS"


class DiscoveryRun(Object):
    """Permission-bound audit. Never store the prompt, raw completion or a quote."""

    workspace: str
    installation: str
    epoch: str
    actor: str
    job: str
    model: str
    route: str
    snapshot: str
    records: int
    state: str = "pending"
    verified: bool = False
    checks: int = 0
    completions: int = 0
    candidates: int = 0
    links: list[dict]
    version: str = VERSION


class CallSlot(Object):
    """Finite budget per signed installation, across restarts and policy edits."""

    run: str
    admitted: float


def labels():
    """Keep the Field neutral about the roles of the two endpoints."""
    return {
        "title": "Discover connections with DeepSeek",
        "left": "Source",
        "right": "Connected entry",
        "pluralLeft": "connections",
        "pluralRight": "entries",
        "unit": None,
        "question": "Review both sources.",
    }


def permitted(scope):
    """Require independent host clearance for exact public excerpt digests."""
    try:
        data = json.loads(os.environ.get(ENV, "null"))
        if not scope or scope.model != provider.MODEL or not isinstance(data, list):
            return False
        # A multi-workspace operator may clear more than one complete packet.
        # Never take a union, substring or wildcard as authorization.
        packets = [data] if all(isinstance(s, str) for s in data) else data
        return any(
            isinstance(p, list) and sorted(p) == sorted(scope.excerpts) for p in packets
        )
    except (TypeError, ValueError):
        return False


def authorized(g, policy):
    """An explicit owner decision admits an operator-cleared set to a single provider."""
    return bool(
        policy
        and g.discovery
        and not g.anchors
        and not g.relation
        and not g.linked_requests
        and not g.aliases
        and not g.vocabulary_model
        and not g.operations
        and g.notice
        and g.notice.valid(g)
        and g.principal == g.recipient
        and not policy.spare
        and not policy.execute
        and policy.operation == "none"
        and policy.cloud_review
        and 5 <= len(policy.intent.strip()) <= 280
        and policy.intent.isprintable()
        and policy.intent == policy.intent.strip()
        and permitted(g.discovery)
    )


def compatible(g, policy):
    """The two lanes cannot inherit each other's permissions."""
    if g.discovery:
        return not policy.enabled or authorized(g, policy)
    return not (
        policy.intent or policy.cloud_review or (policy.spare and not g.spec.unit)
    )


def excerpt(row):
    """Use the revision current at observation, rather than a historical export."""
    return Excerpt(
        row.id,
        f"{row.record_revision}@{row.updated_at}",
        row.track_id,
        row.title or "",
        row.body or "",
    )


async def sources(g):
    """The actor and private recipient must still see every input independently."""
    if not authorized(g, g.policy):
        return ()
    actors = await goal_sources(g, g.actor)
    reader = await goal_sources(g, g.principal)
    result = []
    for uid, row in actors.items():
        if (
            uid == g.objective
            or uid not in reader
            or row.status != "active"
            or reader[uid].status != "active"
            or row.type_id != reader[uid].type_id
            or (row.track_id, row.type_id)
            not in {(g.needs, g.need_type), (g.offers, g.offer_type)}
        ):
            continue
        text = excerpt(row)
        if text.allowed(g.discovery) and text == excerpt(reader[uid]):
            result.append(text)
    # A copied identical entry cannot create extra model calls or become a second source.
    if len({r.digest() for r in result}) != len(result):
        return ()
    return tuple(sorted(result, key=lambda e: e.digest()))


def run_id(g, records):
    """Never reuse a judgment under different evidence or an altered owner decision."""
    from app.services import synergy_observer as p

    return p._identifier(
        DiscoveryRun,
        VERSION,
        g.workspace,
        g.app,
        g.epoch,
        g.notice.digest,
        [(e.id, e.revision, e.digest()) for e in records],
    )


async def infer(g, records):
    """After the claim commits, one discovery and at most one independent review, outside graph locks."""
    from app.services import synergy_observer as p

    completions = count = 0
    try:
        if not await p.active(g) or records != await sources(g) or len(records) < 2:
            return "stale", [], False, 0, 0
        output = await provider._complete(
            PROMPT, packet(g.policy.intent, records), Output, 1250
        )
        completions = 1
        count = len(output.links)
        selected = grounded(output, records)
        if not selected:
            return ("ungrounded" if count else "no_match"), [], True, 1, count
        if await p.active(g) != g.epoch or records != await sources(g):
            return "stale", [], False, 1, count
        # Repeat the purpose against each full pair. Do not ask the reviewer
        # to resolve numeric references against a second list.
        audit = {
            "purpose": g.policy.intent,
            "candidates": [
                {
                    "index": i,
                    "entry": records[link["first"]].public(),
                    "counterpart": records[link["second"]].public(),
                    "suggestion": link["title"],
                    "explanation": link["reason"],
                    "must_directly_advance": g.policy.intent,
                }
                for i, link in enumerate(selected)
            ],
        }
        review = await provider._complete(REVIEW, audit, Audit, 790)
        completions += 1
        selected = review.accepted(selected)
        return (
            ("suggested" if selected else "no_match"),
            selected,
            True,
            completions,
            count,
        )
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError, IndexError):
        return "unavailable", [], False, completions, count


async def check(g, a, b):
    """Use the installed Integral Insights workflow for the exact endpoints."""
    return await insights(
        g.actor, g.workspace, g.app, a.id, b.id, g.objective, reviewed=True, discovery=g
    )


async def advance(g, ctx, item, tx, result):
    """Evaluate one current, bounded neighbourhood and fence every publication."""
    from app.services import synergy_observer as p

    job = item.work_item_id
    log_id = p._identifier(p.ObserverDisposition, g.workspace, job)
    if await fresh(p.ObserverDisposition, log_id):
        return
    pos_id = p._identifier(
        p.ObserverPosition, g.workspace, g.app, g.epoch, g.needs, g.offers
    )
    position, _ = await p.ObserverPosition.create_if_absent(id=pos_id)
    records = await sources(g)
    key = run_id(g, records)
    run = await fresh(DiscoveryRun, key)
    eligible = []
    state = "waiting"
    if result:
        prior, (state, links, verified, completions, count) = result
        current = await fresh(DiscoveryRun, prior)
        if (
            not current
            or current.job != job
            or current.epoch != g.epoch
            or current.state != "pending"
        ):
            raise PermissionError("Stale discovery receipt")
        if prior != key:
            state, links = "stale", []
        for eid in sorted([g.objective, *[r.id for r in records]]):
            if await tx.lock_record("node", eid, shared=True) is None:
                state, links = "stale", []
        if links and (records != await sources(g) or await p.active(g) != g.epoch):
            state, links = "stale", []
        for link in links:
            a, b = records[link["first"]], records[link["second"]]
            if not await check(g, a, b):
                state, links = "stale", []
                eligible = []
                break
            current.checks += 1
            eligible.append((a, b))
        current.completions = completions
        current.candidates = count
        current.state = state
        current.verified = verified
        current.links = links
        await current.save()
    elif run:
        state = run.state
    elif len(records) >= 2:
        # Preflight checks objective access, not a candidate relationship.
        if not await check(g, records[0], records[1]):
            raise PermissionError("Objective unavailable")
        # Reserve both possible calls before any disclosure. Never recycle a slot,
        # even when no candidate requires review or the provider fails.
        for slot in range(g.discovery.calls // 2):
            budget = p._identifier(CallSlot, g.workspace, g.app, g.notice.digest, slot)
            _, claimed = await CallSlot.create_if_absent(
                id=budget, run=key, admitted=time.time()
            )
            if claimed:
                await DiscoveryRun.create(
                    id=key,
                    workspace=g.workspace,
                    installation=g.app,
                    epoch=g.epoch,
                    actor=g.actor,
                    job=job,
                    model=provider.MODEL,
                    route=provider.ROUTE,
                    snapshot=key,
                    records=len(records),
                    links=[],
                )
                return key, records
        state = "budget"
    position.last_route = ROUTE if len(records) >= 2 else ""
    position.discovery_status = state
    if not await p.active(g):
        raise PermissionError("Discovery disabled")
    return await p._publish(
        g,
        ctx,
        g.epoch,
        item,
        eligible,
        position,
        log_id,
        len(records),
        "",
        snapshot=key,
    )


async def landscape(g, user, expected=None):
    """A generated explanation depends on the entire packet, never on one link alone."""
    from app.services import synergy_observer as p

    denied = None if expected else {}
    if user != g.principal or await p.active(g) != g.epoch:
        return denied
    records = await sources(g)
    key = run_id(g, records)
    run = await fresh(DiscoveryRun, key)
    result = {
        "goal": {
            "title": g.policy.intent,
            "discovery": "waiting",
            "path": entry_path(g.objective, g.offers),
            "labels": labels(),
        },
        "proposal": None,
        "others": [],
        "gaps": [],
        "discovery": "waiting",
    }
    if not run or run.epoch != g.epoch or run.actor != g.actor or run.snapshot != key:
        if not expected and not run:
            progress = await p.runtime(g)
            if progress and progress.get("discovery") == "budget":
                result["goal"]["discovery"] = result["discovery"] = "budget"
        return None if expected else result
    result["goal"]["discovery"] = result["discovery"] = run.state
    if (
        not run.verified
        or run.state != "suggested"
        or run.model != provider.MODEL
        or run.route != provider.ROUTE
    ):
        return None if expected else result
    items = []
    for link in run.links:
        a, b = records[link["first"]], records[link["second"]]
        data = p.receipt(g, g.epoch, a, b, snapshot=key)
        ref = p._identifier(p.SynergyProposal, data)
        if expected and ref != expected:
            continue
        row = await fresh(p.SynergyProposal, ref)
        effect = await fresh(p.ReviewReceipt, p._identifier(p.ReviewReceipt, ref))
        if (
            not row
            or row.state != "suggested"
            or any(getattr(row, k) != v for k, v in data.items())
            or not effect
            or effect.proposal != ref
            or effect.actor != g.actor
            or effect.epoch != g.epoch
        ):
            continue
        quotes = [
            e.public()[field][start : start + length]
            for e, (field, start, length) in zip((a, b), link["spans"])
        ]
        item = {
            "purpose": g.purpose,
            "labels": labels(),
            "request": entry_path(a.id, a.track),
            "sourceTrack": a.track,
            "offer": entry_path(b.id, b.track),
            "requestTitle": a.title,
            "offerTitle": b.title,
            "resource": link["title"],
            "requested": None,
            "available": None,
            "action": "none",
            "why": "DeepSeek · " + link["reason"],
            "evidence": quotes,
        }
        if not expected and g.destination == "native_chat":
            claim = await fresh(
                p.ObserverInterruption, p._interruption_key(g, sorted([a.id, b.id]))
            )
            if claim and claim.proposal_id == ref and claim.message_id:
                thread = await notices.conversation_for(g, user, claim.message_id, ref)
                if thread:
                    item.update(conversation=thread, message=claim.message_id)
        items.append(item)
    if await p.active(g) != g.epoch or records != await sources(g):
        return denied
    if expected:
        return items[0] if items else None
    result.update(proposal=items[0] if items else None, others=items[1:])
    return result
