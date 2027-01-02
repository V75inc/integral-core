"""Private, revision-bound human decisions. These never change another person's offer."""

import time

from jvspatial.core import Object

from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    ResourceConflictError,
)
from app.services.app_operations.transaction_scope import postgres_graph_transaction
from app.services.authorization_scope import authorization_scope
from app.services.identity_admission import identity_admission
from app.services.notification_paths import entry_path
from app.services.synergy_decisions import fresh


class PersonalProgress(Object):
    proposal: str
    principal: str
    revision: int = 0
    target: int
    stage: str = "suggested"
    observed: int = 0
    note: str = ""
    recorded: float = 0


class ProgressEvent(Object):
    proposal: str
    principal: str
    revision: int
    kind: str
    quantity: int
    note: str
    recorded: float


def interpret(stage, target, available, observed):
    """Separate an available offer, an intention and a personal report."""
    if stage == "dismissed":
        return "Dismissed. No action will be taken."
    if stage == "observed":
        gap = max(0, target - observed)
        return f"Reported {observed} of {target}. " + (
            f"{gap} still needed. Review other offers."
            if gap
            else "Target reported met. Check the evidence before closing."
        )
    if stage == "committed":
        return "You agreed to coordinate. Record what actually happened when you have evidence."
    if target > available:
        return f"Even if accepted, this offer leaves a gap of {target-available}. Seek another offer or reduce the scope."
    return "Confirm availability and timing with the contributor before making plans."


async def describe(g, ctx, row, a, b, user, *, entries=None):
    """Return a live explanation and the caller’s plan only after rechecking the pair."""
    from app.services import synergy_observer as p

    need = entries[a.id] if entries else await ctx.get_entry(a.id)
    offer = entries[b.id] if entries else await ctx.get_entry(b.id)
    if p.fact(g, need, "need") != a or p.fact(g, offer, "offer") != b:
        raise ResourceConflictError(message="Evidence changed")
    out = {"requestTitle": need.title[:120], "offerTitle": offer.title[:120]}
    target = a.units
    if a.measured and user == g.principal and g.authority_check:
        key = p._identifier(PersonalProgress, row.id, user)
        state = await fresh(PersonalProgress, key)
        if not state:
            state = PersonalProgress(
                id=key, proposal=row.id, principal=user, target=target
            )
        target = state.target
        out["progress"] = {
            "reference": row.id,
            "revision": state.revision,
            "stage": state.stage,
            "target": target,
            "observed": state.observed,
            "note": state.note,
            "recorded": state.recorded,
            "advice": interpret(state.stage, target, b.units, state.observed),
        }
    where = f" in {a.goal}" if g.spec.left.context else ""
    out["why"] = (
        f"{need.title[:120]} and {offer.title[:120]} share the topic {a.resource}{where}. "
        + (g.spec.question if not a.measured else "")
    ).strip()
    return out


async def landscape(g, user):
    """Recheck both actors over one bounded set of incoming objective edges.
    Nothing qualifies here: require an exact receipt already issued via Insights.
    """
    from app.services import native_app_notices as notices
    from app.services import synergy_observer as p
    from app.services.workspace_insights import goal_sources

    actors = await goal_sources(g, g.actor)
    entries = await goal_sources(g, user)
    if not entries or not actors:
        return {}
    goal = entries[g.objective]
    ids = p.linked_ids(g, actors.values())
    gaps = []
    items = []
    offers = {
        k: v
        for k, e in entries.items()
        if k != g.objective
        and (v := p.fact(g, e, "offer"))
        and v == p.fact(g, actors.get(k), "offer")
    }
    for anchor in ids:
        a = p.fact(g, entries.get(anchor), "need")
        if not a or a != p.fact(g, actors.get(anchor), "need"):
            continue
        found = False
        for b in sorted(offers.values(), key=lambda v: (v.units, v.id)):
            if not p.fits(a, b, g.policy.spare):
                continue
            data = p.receipt(g, g.epoch, a, b)
            row = await fresh(p.SynergyProposal, p._identifier(p.SynergyProposal, data))
            if (
                not row
                or row.state != "suggested"
                or any(getattr(row, k) != v for k, v in data.items())
            ):
                continue
            effect = await fresh(
                p.ReviewReceipt, p._identifier(p.ReviewReceipt, row.id)
            )
            if (
                not effect
                or effect.actor != g.actor
                or effect.epoch != g.epoch
                or effect.proposal != row.id
            ):
                continue
            item = {
                "purpose": g.purpose,
                "labels": g.spec.display(),
                "request": entry_path(a.id, g.needs),
                "offer": entry_path(b.id, g.offers),
                "resource": a.resource,
                "marker": g.spec.marker(a.resource),
                "requested": a.units,
                "available": b.units,
                "action": effect.state if user == g.principal else "none",
            }
            item.update(await describe(g, None, row, a, b, user, entries=entries))
            if user == g.principal and effect.state in {
                "flag",
                "approval_required",
                "held",
            }:
                item["reference"] = row.id
            if user == g.recipient and g.destination == "native_chat":
                claim = await fresh(
                    p.ObserverInterruption, p._interruption_key(g, a.id)
                )
                if claim and claim.proposal_id == row.id and claim.message_id:
                    thread = await notices.conversation_for(
                        g, user, claim.message_id, row.id
                    )
                    if thread:
                        item.update(conversation=thread, message=claim.message_id)
            items.append(item)
            found = True
            break
        if not found:
            gaps.append(
                {
                    "request": entry_path(anchor, g.needs),
                    "requestTitle": entries[anchor].title[:120],
                    "resource": a.resource,
                    "marker": g.spec.marker(a.resource),
                    "requested": a.units,
                }
            )
    return {
        "goal": {
            "title": goal.title[:120],
            "path": entry_path(g.objective, g.offers),
            "labels": g.spec.display(),
        },
        "gaps": gaps,
        "proposal": items[0] if items else None,
        "others": items[1:],
    }


def transition(stage, kind, quantity, note):
    """Reject invalid quantities and impossible state changes before writing."""
    if type(quantity) is not int or type(note) is not str or len(note) > 300:
        raise BadRequestError(message="Invalid report")
    if kind == "target" and 1 <= quantity <= 1000000 and not note:
        return "suggested"
    if (
        kind == "report"
        and stage in {"committed", "observed"}
        and 0 <= quantity <= 1000000
        and note.strip()
    ):
        return "observed"
    if quantity == 0 and not note:
        if kind == "commit" and stage == "suggested":
            return "committed"
        if kind == "dismiss" and stage == "suggested":
            return "dismissed"
        if kind == "reset" and stage != "suggested":
            return "suggested"
    raise BadRequestError(message="Invalid follow-up transition")


async def record(host, user, payload):
    """Same owner-only action in Field and Chat. Replay is conditional on current source access."""
    g = host.bound
    if (
        not host.admission
        or not g
        or not g.linked_requests
        or not g.spec.unit
        or not g.authority_check
        or user != g.principal
    ):
        raise InsufficientPermissionsError(message="Current owner review required")
    if set(payload) != {"progress", "reference", "revision", "quantity", "note"}:
        raise BadRequestError(message="Invalid decision")
    kind, ref, rev, qty, note = (
        payload[k] for k in ("progress", "reference", "revision", "quantity", "note")
    )
    if (
        type(ref) is not str
        or not ref.startswith("o.SynergyProposal.")
        or len(ref) != len("o.SynergyProposal.") + 32
        or type(rev) is not int
        or not 0 <= rev < 1000000
        or type(kind) is not str
        or type(qty) is not int
        or type(note) is not str
        or len(note) > 300
    ):
        raise BadRequestError(message="Invalid decision")
    p = host.observer
    conflict = ResourceConflictError(
        message="Suggestion changed. Check the current evidence."
    )
    async with (
        postgres_graph_transaction() as tx,
        identity_admission((user, g.actor), shared=True),
        authorization_scope(g.workspace, shared=True),
    ):
        await tx.advisory_lock("fixture-workspace-observation", g.app)
        await tx.lock_record("node", g.app, shared=True)
        row = await fresh(p.SynergyProposal, ref)
        if not row or (row.workspace_id, row.app_id, row.epoch) != (
            g.workspace,
            g.app,
            g.epoch,
        ):
            raise conflict
        for eid in sorted([row.anchor_id, row.related_id, g.objective]):
            if not await tx.lock_record("node", eid, shared=True):
                raise conflict
        view = await host.review(g, ref)
        if not view or "progress" not in view:
            raise conflict
        key = p._identifier(PersonalProgress, ref, user)
        state = await fresh(PersonalProgress, key)
        if not state:
            state = PersonalProgress(
                id=key, proposal=ref, principal=user, target=view["requested"]
            )
        event = p._identifier(ProgressEvent, key, rev)
        prior = await fresh(ProgressEvent, event)
        if prior and (prior.kind, prior.quantity, prior.note) == (kind, qty, note):
            return {"revision": state.revision}
        if prior or state.revision != rev:
            raise conflict
        state.stage = transition(state.stage, kind, qty, note)
        state.revision += 1
        if kind == "target":
            state.target = qty
        state.note = note.strip()
        state.observed = qty if kind == "report" else 0
        state.recorded = time.time()
        await state.save()
        await ProgressEvent.create(
            id=event,
            proposal=ref,
            principal=user,
            revision=rev + 1,
            kind=kind,
            quantity=qty,
            note=note,
            recorded=state.recorded,
        )
        if host.bound != g or not await p.active(g):
            raise conflict
        return {"revision": state.revision}
