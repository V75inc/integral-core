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
    SourceDiscovery,
    grounded,
    packet,
)
from app.services import native_app_notices as notices
from app.services import synergy_stream as stream
from app.services import synergy_vocabulary as provider
from app.services.notification_paths import entry_path
from app.services.synergy_decisions import fresh
from app.services.synergy_goals import instruction
from app.services.workspace_insights import ROUTE, goal_sources, insights

ENV = "INTEGRAL_SYNERGY_APPROVED_EXCERPTS"
SOURCE_ENV = "INTEGRAL_SYNERGY_APPROVED_SOURCE_GRANTS"
# Only definitive, non-publishing outcomes. A pending call is never resubmitted.
_RETRYABLE = ("unavailable", "stale")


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
    inputs: list[str] = []
    pages: dict[str, str] = {}
    claimed: float = 0
    attempts: int = 1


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


async def settings(g, user):
    """Name the exact Track and type only when permitted by the regular policy."""
    if not isinstance(g.discovery, SourceDiscovery):
        return {"excerpts": len(g.discovery.excerpts)}
    from app.models.nodes import EntryType, Track
    from app.services.permissions import can_view_track

    sources = []
    for tid, kind in ((g.needs, g.need_type), (g.offers, g.offer_type)):
        if not await can_view_track(user, tid):
            sources.append(None)
            continue
        track = await fresh(Track, tid)
        typ = await fresh(EntryType, kind)
        sources.append(
            {"track": track.title, "type": typ.name}
            if track and typ and typ.track_id == tid
            else None
        )
    return {"sources": sources}


def permitted(scope, grant=None):
    """Require independent host clearance for this exact scope or excerpt set."""
    try:
        if isinstance(scope, SourceDiscovery):
            allowed = json.loads(os.environ.get(SOURCE_ENV, "null"))
            return bool(
                grant
                and scope.model == provider.MODEL
                and isinstance(allowed, list)
                and grant in allowed
                and all(isinstance(item, str) and len(item) == 64 for item in allowed)
            )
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
        and policy.watch_sources == isinstance(g.discovery, SourceDiscovery)
        and permitted(g.discovery, g.notice.digest)
    )


def compatible(g, policy):
    """The two lanes cannot inherit each other's permissions."""
    if g.discovery:
        return not policy.enabled or authorized(g, policy)
    return not (
        policy.watch_sources
        or policy.intent
        or policy.cloud_review
        or (policy.spare and not g.spec.unit)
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


async def recheck(g, records):
    """Never substitute a different row for a member of a claimed batch."""
    if isinstance(getattr(g, "discovery", None), SourceDiscovery):
        return await stream.read(g, [r.id for r in records])
    return await sources(g)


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
        if (
            not await p.active(g)
            or records != await recheck(g, records)
            or len(records) < 2
        ):
            return "stale", [], False, 0, 0
        output = await provider._complete(
            PROMPT, packet(instruction(g), records), Output, 1250
        )
        completions = 1
        count = len(output.links)
        selected = grounded(output, records)
        if not selected:
            return ("ungrounded" if count else "no_match"), [], True, 1, count
        if await p.active(g) != g.epoch or records != await recheck(g, records):
            return "stale", [], False, 1, count
        # Repeat the purpose against each full pair. Do not ask the reviewer
        # to resolve numeric references against a second list.
        audit = {
            "purpose": instruction(g),
            "candidates": [
                {
                    "index": i,
                    "entry": records[link["first"]].public(),
                    "counterpart": records[link["second"]].public(),
                    "suggestion": link["title"],
                    "explanation": link["reason"],
                    "uncertainty": link.get("uncertainty", ""),
                    "next_decision": link.get("next_decision", ""),
                    "must_directly_advance": instruction(g),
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
    watching = g.policy.watch_sources
    pages = {}
    if watching and result:
        held = await fresh(DiscoveryRun, result[0])
        if (
            not held
            or held.job != job
            or held.epoch != g.epoch
            or held.workspace != g.workspace
            or held.installation != g.app
        ):
            raise PermissionError("Invalid source claim")
        records = await stream.read(g, held.inputs)
        pages = held.pages
    elif watching:
        records, pages, changed = await stream.plan(g, position)
        if not changed:
            position.watch_pages = pages
            return await p._publish(
                g, ctx, g.epoch, item, [], position, log_id, len(records), ""
            )
    else:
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
        if links and (
            records != await recheck(g, records) or await p.active(g) != g.epoch
        ):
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
    elif run and not (
        watching
        and run.state in _RETRYABLE
        and run.attempts < 2
        and time.time() - run.claimed >= 120
    ):
        state = run.state
    elif len(records) >= 2:
        # Preflight checks objective access, not a candidate relationship.
        if not await check(g, records[0], records[1]):
            raise PermissionError("Objective unavailable")
        # Reserve both possible calls before any disclosure. Never recycle a slot,
        # even when no candidate requires review or the provider fails.
        for slot in range(g.discovery.calls // 2):
            cap = [g.notice.digest, stream.day()] if watching else g.notice.digest
            budget = p._identifier(CallSlot, g.workspace, g.app, cap, slot)
            _, claimed = await CallSlot.create_if_absent(
                id=budget, run=key, admitted=time.time()
            )
            if claimed:
                if run:
                    run.attempts += 1
                    run.job = job
                    run.state = "pending"
                    run.claimed = time.time()
                    run.pages = pages
                    await run.save()
                    return key, records
                await DiscoveryRun.create(
                    id=key,
                    inputs=[r.id for r in records] if watching else [],
                    pages=pages,
                    claimed=time.time(),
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
        state = "daily_limit" if watching else "budget"
    if watching:
        if (
            state in ("suggested", "no_match", "waiting", "ungrounded")
            or (
                state in _RETRYABLE
                and run
                and run.attempts >= 2
                # A revoked input can leave a different, smaller window at commit.
                # Never settle that window against the original job's input.
                and (not result or result[0] == key)
            )
            or (state == "pending" and run and time.time() - run.claimed >= 120)
        ):
            # A lost response cannot authorize a match or another charge. Keep scanning.
            await stream.settle(g, position, records, pages, key)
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


async def same_pair(g, notice_ref, ref, data):
    """Keep the original message tied to the exact pair and revisions, even across batches."""
    if notice_ref == ref:
        return True
    if not g.policy.watch_sources:
        return False
    from app.services import synergy_observer as p

    original = await fresh(p.SynergyProposal, notice_ref)
    if not original or original.state != "suggested":
        return False
    # A different packet may reaffirm the same two sources. Do not redirect an old
    # notice to a different record, revision, activation, direction or purpose.
    return all(
        getattr(original, key, None) == value
        for key, value in data.items()
        if key != "snapshot"
    )


# Keep an index into the App's existing receipts. Never duplicate source text
# or turn this index into an independent authorization or delivery path.
HISTORY_BATCHES = 3
HISTORY_LINKS = 4
ARCHIVE_BATCHES = 24
ARCHIVE_LINKS = 48


def _belongs(g, run, key):
    return bool(
        run
        and run.workspace == g.workspace
        and run.installation == g.app
        and run.epoch == g.epoch
        and run.actor == g.actor
        and run.snapshot == key
        and run.version == VERSION
        and run.model == provider.MODEL
        and run.route == provider.ROUTE
    )


def _pair(run, link):
    return frozenset(run.inputs[link[side]] for side in ("first", "second"))


async def remember(g, pos, records, key):
    """Rotate prior suggestions in the same fenced transaction as source progress."""
    if not pos.watch_snapshot or pos.watch_snapshot == key:
        return
    current = await fresh(DiscoveryRun, key)
    seen = set()
    rejected = set()
    if _belongs(g, current, key) and current.verified:
        if current.state == "suggested":
            seen.update(_pair(current, link) for link in current.links)
        elif current.state == "no_match":
            rejected.update(r.id for r in records)

    prior = [
        {"snapshot": pos.watch_snapshot, "indices": range(4)},
        *(getattr(pos, "insight_archive", []) or pos.insight_history)[:ARCHIVE_BATCHES],
    ]
    kept = []
    remaining = ARCHIVE_LINKS
    for ref in prior:
        snapshot = ref["snapshot"]
        if snapshot == key:
            continue
        old = await fresh(DiscoveryRun, snapshot)
        if (
            not _belongs(g, old, snapshot)
            or not old.verified
            or old.state != "suggested"
        ):
            continue
        indices = []
        for i, link in enumerate(old.links):
            if i not in ref["indices"]:
                continue
            pair = _pair(old, link)
            if pair in seen or pair <= rejected:
                continue
            indices.append(i)
            seen.add(pair)
            remaining -= 1
            if not remaining:
                break
        if indices:
            kept.append({"snapshot": snapshot, "indices": indices})
        if not remaining or len(kept) >= ARCHIVE_BATCHES:
            break
    # Store pointers only. Keep the ordinary Field projection small and let
    # explicit searches and existing notices reach older, still-valid receipts.
    pos.insight_archive = kept
    recent = []
    remaining = HISTORY_LINKS
    for ref in kept[:HISTORY_BATCHES]:
        recent.append({**ref, "indices": ref["indices"][:remaining]})
        remaining -= len(recent[-1]["indices"])
        if not remaining:
            break
    pos.insight_history = recent


async def _project_links(g, user, expected, include_chat, run, key, records, indices):
    """Rebuild links only from current inputs and committed proposal receipts."""
    from app.services import synergy_observer as p

    items = []
    for i, link in enumerate(run.links):
        if i not in indices:
            continue
        a, b = records[link["first"]], records[link["second"]]
        data = p.receipt(g, g.epoch, a, b, snapshot=key)
        ref = p._identifier(p.SynergyProposal, data)
        if expected and not await same_pair(g, expected, ref, data):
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
            or effect.reviewer != g.principal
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
            "requestTitle": a.title.strip() or "Untitled entry",
            "offerTitle": b.title.strip() or "Untitled entry",
            "resource": link["title"],
            "requested": None,
            "available": None,
            "action": "none",
            "why": "Synergy AI · " + link["reason"],
            "evidence": quotes,
            "uncertainty": link.get("uncertainty")
            or "This connection has not been confirmed.",
            "nextDecision": link.get("next_decision")
            or "Do the two sources justify following up?",
        }
        if include_chat and not expected and g.destination == "native_chat":
            claim = await fresh(
                p.ObserverInterruption, p._interruption_key(g, sorted([a.id, b.id]))
            )
            if (
                claim
                and claim.message_id
                and await same_pair(g, claim.proposal_id, ref, data)
            ):
                thread = await notices.conversation_for(
                    g, user, claim.message_id, claim.proposal_id
                )
                if thread:
                    item.update(conversation=thread, message=claim.message_id)
        items.append(item)
    return items


def matches(link, query):
    """Literal search over derived suggestions only. No source text or tool query leaves Core."""
    text = " ".join(
        link.get(field, "")
        for field in ("title", "reason", "uncertainty", "next_decision")
    ).casefold()
    return all(word in text for word in query.casefold().split())


async def landscape(g, user, expected=None, *, include_chat=True, query=""):
    """A generated explanation depends on the entire packet, never on one link alone."""
    from app.services import synergy_observer as p

    denied = None if expected else {}
    if (
        user != g.principal
        or not authorized(g, g.policy)
        or await p.active(g) != g.epoch
    ):
        return denied
    pos = None
    if g.policy.watch_sources:
        pos = await fresh(
            p.ObserverPosition,
            p._identifier(
                p.ObserverPosition, g.workspace, g.app, g.epoch, g.needs, g.offers
            ),
        )
        records = await stream.read(g, pos.watch_ids) if pos else ()
    else:
        records = await sources(g)
    key = run_id(g, records)
    run = (
        await fresh(DiscoveryRun, key)
        if not g.policy.watch_sources or (pos and pos.watch_snapshot == key)
        else None
    )
    result = {
        "goal": {
            "title": g.focus_goal["title"] if g.focus_goal else g.policy.intent,
            "discovery": "waiting",
            "intent": g.policy.intent,
            "scope": (
                {"tracks": len(stream.selected(g))}
                if g.policy.watch_sources
                else {"excerpts": len(g.discovery.excerpts)}
            ),
            **(
                {"target": g.focus_goal["target"], "focus": g.focus_goal["focus"]}
                if g.focus_goal
                else {}
            ),
            "path": (
                g.focus_goal["path"]
                if g.focus_goal
                else entry_path(g.objective, g.offers)
            ),
            "labels": labels(),
        },
        "proposal": None,
        "others": [],
        "gaps": [],
        "discovery": "waiting",
    }
    items = []
    dependencies = []
    batches = []
    if _belongs(g, run, key):
        result["goal"]["discovery"] = result["discovery"] = run.state
        if run.verified and run.state == "suggested":
            batches.append(
                (
                    run,
                    key,
                    records,
                    [i for i, link in enumerate(run.links) if matches(link, query)],
                )
            )
    if not expected:
        progress = {"discovery": pos.discovery_status} if pos else await p.runtime(g)
        if progress and progress.get("discovery") in (
            "stale",
            "budget",
            "daily_limit",
            "unavailable",
        ):
            result["goal"]["discovery"] = result["discovery"] = progress["discovery"]

    if pos:
        # A single edited, hidden or absent input invalidates its entire earlier
        # explanation, even if the quoted endpoints themselves did not change.
        refs = pos.insight_history[:HISTORY_BATCHES]
        if (query or expected) and pos.insight_archive:
            refs = pos.insight_archive[:ARCHIVE_BATCHES]
        notice = await fresh(p.SynergyProposal, expected) if expected else None
        if expected and (
            not notice
            or notice.workspace_id != g.workspace
            or notice.app_id != g.app
            or notice.epoch != g.epoch
        ):
            return denied
        for ref in refs:
            snapshot = ref["snapshot"]
            prior = await fresh(DiscoveryRun, snapshot)
            if (
                not _belongs(g, prior, snapshot)
                or not prior.verified
                or prior.state != "suggested"
            ):
                continue
            candidates = [
                i
                for i, link in enumerate(prior.links)
                if i in ref["indices"]
                and matches(link, query)
                and (
                    not notice
                    or _pair(prior, link) == {notice.anchor_id, notice.related_id}
                )
            ]
            if not candidates:
                continue
            previous = await stream.read(g, prior.inputs)
            if run_id(g, previous) == snapshot:
                batches.append((prior, snapshot, previous, candidates))

    for batch, snapshot, inputs, indices in batches:
        visible = await _project_links(
            g, user, expected, include_chat, batch, snapshot, inputs, indices
        )
        if visible:
            items.extend(visible)
            dependencies.append(inputs)
    for inputs in dependencies:
        if inputs != await recheck(g, inputs):
            return denied
    if pos:
        latest = await fresh(p.ObserverPosition, pos.id)
        if not latest or (
            latest.watch_snapshot,
            latest.insight_history,
            latest.insight_archive,
        ) != (
            pos.watch_snapshot,
            pos.insight_history,
            pos.insight_archive,
        ):
            return denied
    if await p.active(g) != g.epoch:
        return denied
    if expected:
        return items[0] if items else None
    if query:
        items = items[:HISTORY_LINKS]
    result.update(proposal=items[0] if items else None, others=items[1:])
    return result
