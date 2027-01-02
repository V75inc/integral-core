"""Bounded source observation for the existing signed Synergy worker."""

import re
import time

from jvspatial.core import Object

from app.middleware.permissions_cache import isolated_permissions_cache
from app.modules.synergy_outcomes import bindings
from app.services.entry_listing import fetch_accessible_entries_page
from app.services.hooks.registry import ToolContext
from app.services.synergy_decisions import fresh
from app.services.workspace_governance import ordinary_authority_only

WINDOW = 12


class Observed(Object):
    """One private pointer per observed entry in an activation. Never store its text."""

    revision: str = ""


def day():
    """UTC budget window. A settings edit never resets this counter."""
    return int(time.time() // 86400)


async def inputs_current(g):
    """A source may live in a different private App, never another workspace."""
    from app.models.nodes import App, EntryType, Track
    from app.services.permissions import can_view_track
    from app.services.resource_location import locate_resource
    from app.services.synergy_goals import records

    with ordinary_authority_only(), isolated_permissions_cache():
        modern = bool(getattr(g, "inputs", ()))
        store = await records(g) if modern else None
        if modern and not store:
            return False
        for tid, kind, parent in bindings(g):
            loc = await locate_resource("track", tid)
            if not loc or (loc.workspace_id, loc.app_id, loc.track_id) != (
                g.workspace,
                parent,
                tid,
            ):
                return False
            if modern and parent == g.app:
                # Never reinterpret a legacy input as a new native record.
                if (tid, kind) != (
                    getattr(store, "retained_tracks", {}).get(
                        "evidence", store.tracks.get("evidence")
                    ),
                    getattr(store, "retained_types", {}).get(
                        "evidence", store.types.get("evidence")
                    ),
                ):
                    return False
            if parent != g.app:
                app = await fresh(App, parent)
                if not (
                    app
                    and app.workspace_id == g.workspace
                    and app.visibility == "private"
                    and app.lifecycle_state == "active"
                ):
                    return False
            track, typ = await fresh(Track, tid), await fresh(EntryType, kind)
            if not (
                track
                and track.visibility == "private"
                and track.workspace_id == g.workspace
                and typ
                and typ.track_id == tid
                and not typ.is_template
                and await can_view_track(g.actor, tid)
                and await can_view_track(g.principal, tid)
            ):
                return False
    return True


def selected(g):
    """The owner can narrow the signed sources, never extend them."""
    from app.modules.synergy_outcomes import single_scope

    row = single_scope(g)
    return [
        (tid, kind)
        for enabled, (tid, kind, _) in zip(
            (g.policy.needs, g.policy.offers), bindings(g)
        )
        if enabled and (row is None or tid in row["context"])
    ]


def eligible(g, row, tid, kind):
    """Conservative V1 sources. No model output, imported data, or graph/meta fields."""
    return bool(
        row
        and row.id != g.objective
        and row.track_id == tid
        and row.type_id == kind
        and row.status == "active"
        and (
            not getattr(g, "inputs", ())
            or not any(
                src.app == g.app
                and src.track == tid
                and (getattr(row, "custom_fields", None) or {}).get("strength")
                == "Withdrawn"
                for src in g.inputs
            )
        )
        and row.visibility == "inherit"
        and row.author_id != g.actor
        and row.provenance.source == "human"
        and not row.provenance.derived_from
        and row.updated_at
        and row.created_at
    )


async def page(g, uid, tid, kind, *, ids=None, cursor=None, term=None):
    """Read one private, typed page under one identity's current graph authority."""
    with ordinary_authority_only(), isolated_permissions_cache():
        return await fetch_accessible_entries_page(
            uid,
            workspace_id=g.workspace,
            track_id=tid,
            status="active",
            filters=[{"field": "type_id", "op": "eq", "value": kind}],
            entry_ids=list(ids) if ids is not None else None,
            order_by=[("updated_at", 1)],
            cursor=cursor,
            q=term,
            limit=len(ids) if ids else WINDOW // len(selected(g)),
            include_total=False,
        )


async def read(g, ids):
    """Rehydrate only this bounded window for the reviewer and the receiving owner."""
    from app.services import synergy_discovery as d
    from app.services import synergy_observer as p

    if (
        not ids
        or len(ids) > WINDOW * 2
        or len(set(ids)) != len(ids)
        or not g.policy.watch_sources
        or not d.authorized(g, g.policy)
        or (getattr(g, "inputs", ()) and not await inputs_current(g))
    ):
        return ()
    views = []
    for uid in (g.actor, g.principal):
        ctx = ToolContext(
            user_id=uid, workspace_id=g.workspace, scope="app:" + g.app, read_only=True
        )
        if not await p.current_goal(g, ctx):
            return ()
        admitted = {}
        for tid, kind in selected(g):
            items, _ = await page(g, uid, tid, kind, ids=ids)
            for row in items:
                if row.id in ids and eligible(g, row, tid, kind):
                    text = d.excerpt(row)
                    if text.allowed(g.discovery):
                        admitted[row.id] = text
        views.append(admitted)
    return tuple(
        views[0][k] for k in ids if k in views[0] and views[0][k] == views[1].get(k)
    )


def mark_id(g, key):
    """Namespaced by the exact workspace, installation, purpose version and input."""
    from app.modules.synergy_outcomes import partition
    from app.services.synergy_observer import _identifier

    return _identifier(Observed, g.workspace, g.app, g.epoch, key, *partition(g))


def terms(text):
    """Retrieval cues only. Never infer that shared words prove a relationship."""
    return set(re.findall(r"[^\W_]{4,40}", text.casefold()))


async def open_question(g, pos, current):
    """Use only a still-readable, exact reviewed packet for the next local search.

    A question is a search hint, never an instruction or an identifier to fetch.
    Recheck the full dependency set even when only one word will be used.
    """
    from app.services import synergy_discovery as discovery

    prior = tuple(current[key] for key in pos.watch_ids if key in current)
    if (
        not prior
        or len(prior) != len(pos.watch_ids)
        or discovery.run_id(g, prior) != pos.watch_snapshot
    ):
        return set()
    run = await fresh(discovery.DiscoveryRun, pos.watch_snapshot)
    if not (
        discovery._belongs(g, run, pos.watch_snapshot)
        and run.verified
        and run.state == "suggested"
        and run.inputs == pos.watch_ids
        and run.links
    ):
        return set()
    # Any independently reviewed pair can raise the next question. The
    # existing search budget stays shared across the entire sealed batch.
    cues = set()
    for link in run.links:
        question = link.get("countercheck", "")
        condition = re.split(r"[,;:—]|\bthen\b", question, maxsplit=1, flags=re.I)[0]
        cues.update(terms(condition) or terms(question))
    return cues - {
        "would",
        "were",
        "could",
        "before",
        "after",
        "different",
        "whether",
        "should",
        "because",
        "without",
        "check",
        "change",
        "there",
        "this",
        "that",
    }


async def context(g, pos, current, changed):
    """Reopen older evidence without moving the sweep cursor or expanding disclosure.

    Probe approved Tracks with at most two local cues plus an oldest-first sample.
    A sampled record must already have a disposition for its exact revision and
    pass the same live two-principal check as an arriving entry. Keep one slot
    open to dissimilar language. Only inference and review can propose a link.
    """
    from app.services.synergy_goals import instruction

    if not changed or not pos.watch_snapshot or len(pos.watch_ids) < WINDOW:
        return ()
    slots = min(3, WINDOW - len(changed))
    if slots <= 0:
        return ()
    # Local ranking is text-only. Neither IDs nor field names are useful
    # search terms. Preserve the structured packet for both model calls.
    focus_text = instruction(g)
    if isinstance(focus_text, dict):
        focus_text = " ".join(
            [
                focus_text["outcome"],
                focus_text["intent"],
                focus_text["verification"],
                *focus_text["guardrails"],
            ]
        )
    focus = terms(focus_text)
    incoming = terms(
        " ".join(current[k].title + " " + current[k].body for k in changed)
    )
    seen = terms(
        " ".join(r.title + " " + r.body for k, r in current.items() if k not in changed)
    )
    # Stable tie-breaking keeps retries independent of interpreter hash order.
    question = (
        await open_question(g, pos, current)
        if getattr(g.policy, "revisit", False)
        else set()
    )
    probes = sorted(incoming, key=lambda t: (t in seen, t not in focus, -len(t), t))[:2]
    # Replace at most one cue. Neither the read budget nor the source set grows.
    extra = sorted(
        question - set(probes), key=lambda t: (t in seen, t not in focus, -len(t), t)
    )
    if extra:
        probes = probes[:1] + extra[:1]
    outside = {}
    for cue in [None, *probes]:
        for tid, kind in selected(g):
            page_rows, _ = await page(g, g.actor, tid, kind, term=cue)
            for row in page_rows:
                if (
                    row.id not in pos.watch_ids
                    and row.id not in changed
                    and eligible(g, row, tid, kind)
                ):
                    outside.setdefault(row.id, None)
    if not outside:
        return ()
    rows = await read(g, list(outside)[: WINDOW * 2])
    available = []
    for row in rows:
        observed = await fresh(Observed, mark_id(g, row.id))
        if observed and observed.revision == row.revision:
            tokens = terms(row.title + " " + row.body)
            score = (
                3 * len(tokens & (incoming - seen))
                + 3 * len(tokens & question)
                + len(tokens & incoming)
                + len(tokens & focus)
            )
            available.append((score, row))
    if not available:
        return ()
    ranked = [r for _, r in sorted(available, key=lambda pair: -pair[0])]
    # The oldest sample is independent of word overlap. Bound the entire packet,
    # including these extra references, by the existing model limit.
    selected_rows = (
        ranked[: max(slots - 1, 0)] if slots > 1 or not question else ranked[:1]
    )
    for _, row in available:
        if len(selected_rows) < slots and row not in selected_rows:
            selected_rows.append(row)
            break
    return tuple(selected_rows)


async def challenge(g, pos, current):
    """One bounded search when idle, on the ordinary worker schedule.

    No ad-hoc resource identifiers, provider calls or new cursor. A second look
    must add a relevant previously observed revision to a complete current pair.
    Only the existing signed inference path may evaluate the resulting packet.
    """
    from app.services import synergy_discovery as discovery

    cues = await open_question(g, pos, current)
    if not cues:
        return ()
    prior = [current[key] for key in pos.watch_ids]
    seen = terms(" ".join(x.title + " " + x.body for x in prior))
    hints = sorted(cues, key=lambda cue: (cue in seen, -len(cue), cue))[:2]
    outside = {}
    for hint in hints:
        for tid, kind in selected(g):
            batch, _ = await page(g, g.actor, tid, kind, term=hint)
            for row in batch:
                if row.id not in pos.watch_ids and eligible(g, row, tid, kind):
                    outside[row.id] = None
    if not outside:
        return ()
    rows = await read(g, list(outside)[: WINDOW * 2])
    candidates = []
    for row in rows:
        score = len(terms(row.title + " " + row.body) & cues)
        if not score or any(x.digest() == row.digest() for x in prior):
            continue
        observed = await fresh(Observed, mark_id(g, row.id))
        if observed and observed.revision == row.revision:
            candidates.append((-score, row.id, row))
    if not candidates:
        return ()
    run = await fresh(discovery.DiscoveryRun, pos.watch_snapshot)
    if not (
        discovery._belongs(g, run, pos.watch_snapshot)
        and run.links
        and run.inputs == pos.watch_ids
    ):
        return ()
    # One reviewed batch has at most four disjoint pairs. Preserve the
    # full evidence for all of them, even when the prior window was full.
    endpoints = list(
        dict.fromkeys(prior[link[k]] for link in run.links for k in ("first", "second"))
    )
    extra = min(candidates)[-1]
    return tuple(
        (endpoints + [extra] + [x for x in prior if x not in endpoints])[:WINDOW]
    )


async def plan(g, pos):
    """Sweep each source oldest first, keeping recent authorized context for new arrivals.

    Page progress commits with disposition. Each completed sweep starts over to find
    newly accessible older entries. A cursor is never a permission or a disclosure.
    """
    candidates = []
    cursors = {}
    for tid, kind in selected(g):
        rows, meta = await page(
            g, g.actor, tid, kind, cursor=pos.watch_pages.get(tid) or None
        )
        if meta.get("has_more") and not meta.get("next_cursor"):
            raise PermissionError("No source continuation")
        if meta.get("next_cursor"):
            cursors[tid] = meta["next_cursor"]
        candidates.extend(row.id for row in rows if eligible(g, row, tid, kind))
    ids = list(dict.fromkeys([*candidates, *pos.watch_ids]))
    current = {e.id: e for e in await read(g, ids)}
    changed = []
    for key in ids:
        if key not in current:
            continue
        mark = await fresh(Observed, mark_id(g, key))
        if not mark or mark.revision != current[key].revision:
            changed.append(key)
    # Re-check a withdrawn source even when no new active row is visible.
    invalid = set(pos.watch_ids).difference(current)
    if invalid:
        # Revocation may not change the Entry revision. Retire only previously
        # visible, now denied markers, never entries evicted by normal paging.
        # These writes share the worker transaction and store no source text.
        if not pos.watch_resume:
            pos.watch_resume = list(pos.watch_ids)
        for key in invalid:
            prior = await fresh(Observed, mark_id(g, key))
            if prior and prior.revision:
                prior.revision = ""
                await prior.save()
    if (
        not invalid
        and not changed
        and getattr(g.policy, "revisit", False)
        and pos.watch_snapshot
        and getattr(pos, "challenged_snapshot", "") != pos.watch_snapshot
    ):
        extended = await challenge(g, pos, current)
        if extended:
            return extended, cursors, True
        pos.challenged_snapshot = pos.watch_snapshot
    older = await context(g, pos, current, changed)
    current.update({r.id: r for r in older})
    ordered = dict.fromkeys(
        [*changed, *(r.id for r in older), *pos.watch_ids, *candidates]
    )
    distinct = {}
    for key in ordered:
        if key in current:
            distinct.setdefault(current[key].digest(), current[key])
    records = tuple(list(distinct.values())[:WINDOW])
    # When access returns to exactly the same bounded window, preserve its
    # original input order. The run key independently binds content, revisions
    # and authority. An ID alone never permits dropping a fresh model review.
    if pos.watch_resume and set(pos.watch_resume) == {r.id for r in records}:
        records = tuple(current[k] for k in pos.watch_resume)
    return records, cursors, bool(changed or invalid or not pos.watch_snapshot)


async def settle(g, pos, records, cursors, key):
    """Advance only in the transaction that accounts for this exact input window."""
    from app.services.synergy_discovery import remember

    # No new observation means this was follow-up work. Do not recursively
    # follow another question after restart, even if a new model answer proposes it.
    previously_seen = True
    if getattr(g.policy, "revisit", False):
        for row in records:
            observed = await fresh(Observed, mark_id(g, row.id))
            if not observed or observed.revision != row.revision:
                previously_seen = False
                break
        pos.challenged_snapshot = key if previously_seen else ""
    await remember(g, pos, records, key)
    pos.watch_pages = cursors
    pos.watch_ids = [e.id for e in records]
    pos.watch_snapshot = key
    if not set(pos.watch_ids) < set(pos.watch_resume):
        pos.watch_resume = []
    for row in records:
        mark, created = await Observed.create_if_absent(
            id=mark_id(g, row.id), revision=row.revision
        )
        if not created and mark.revision != row.revision:
            mark.revision = row.revision
            await mark.save()
    # Native Chat checks the projection inside this transaction before it sends.
    await pos.save()
