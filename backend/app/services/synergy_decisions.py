"""Scoped, reversible private operations. Nothing here dispatches to a provider."""

import time

from jvspatial.core import Object
from jvspatial.core.context import get_default_context

from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    ResourceConflictError,
)
from app.services.app_operations.transaction_scope import postgres_graph_transaction
from app.services.authorization_scope import authorization_scope
from app.services.identity_admission import identity_admission


class ReviewDecision(Object):
    """Immutable human response to one actor's private, revision-pinned action."""

    workspace: str
    installation: str
    epoch: str
    reviewer: str
    actor: str
    proposal: str
    decision: str
    at: float


class OfferHold(Object):
    """Exclusive internal hold, scoped to one active policy and offer revision."""

    proposal: str
    expires: float


async def fresh(cls, key):
    """Do not let an earlier read outside the transaction authorize an effect."""
    await get_default_context()._evict_from_cache(key)
    return await cls.get(key)


def hold_key(observer, row):
    """An edit invalidates the old hold instead of moving it to revised evidence."""
    return observer._identifier(
        OfferHold,
        row.workspace_id,
        row.app_id,
        row.epoch,
        row.related_id,
        row.related_revision,
    )


async def decide(host, user, command):
    """Apply the owner's choice only to the exact current Field proposal."""
    g = host.bound
    p = host.observer
    if (
        not host.admission
        or not g
        or not g.authority_check
        or user != g.principal
        or not g.policy
        or not g.policy.execute
        or g.policy.dry_run
        or g.policy.operation not in host.signed_operations
    ):
        raise InsufficientPermissionsError(message="An active owner grant is required")
    ref, choice = command.get("reference"), command.get("decision")
    if (
        set(command) != {"reference", "decision"}
        or type(ref) is not str
        or not ref.startswith("o.SynergyProposal.")
        or len(ref) != len("o.SynergyProposal.") + 32
        or type(choice) is not str
        or choice not in {"hold", "decline", "release", "dismiss"}
    ):
        raise BadRequestError(message="Invalid review")
    async with (
        postgres_graph_transaction() as tx,
        identity_admission((user, g.actor), shared=True),
        authorization_scope(g.workspace, shared=True),
    ):
        await tx.advisory_lock("fixture-workspace-observation", g.app)
        await tx.lock_record("node", g.app, shared=True)
        conflict = ResourceConflictError(
            message="The suggestion or its review changed. Refresh the Field."
        )
        row = await fresh(p.SynergyProposal, ref)
        if (
            not row
            or row.workspace_id != g.workspace
            or row.app_id != g.app
            or row.epoch != g.epoch
            or row.anchor_id not in await p.request_ids(g)
            or row.purpose != g.purpose
            or not await p.active(g)
        ):
            raise conflict
        for key in sorted([row.anchor_id, row.related_id, g.objective]):
            if not await tx.lock_record("node", key, shared=True):
                raise conflict
            await get_default_context()._evict_from_cache(key)
        if not await host.review(g, ref):
            raise conflict
        effect = await fresh(p.ReviewReceipt, p._identifier(p.ReviewReceipt, ref))
        if (
            not effect
            or effect.reviewer != user
            or effect.proposal != ref
            or effect.actor != g.actor
            or effect.epoch != g.epoch
        ):
            raise conflict
        transition = {
            ("flag", "flag", "dismiss"): "dismissed",
            ("reserve", "approval_required", "hold"): "held",
            ("reserve", "approval_required", "decline"): "declined",
            ("reserve", "held", "release"): "released",
        }
        event_id = p._identifier(ReviewDecision, ref, choice)
        if await fresh(ReviewDecision, event_id):
            return {"state": effect.state}
        target = transition.get((g.policy.operation, effect.state, choice))
        if not target:
            raise conflict
        if choice in ("hold", "release"):
            key = hold_key(p, row)
            hold = await fresh(OfferHold, key)
            if choice == "hold":
                if hold and hold.expires > time.time():
                    raise ResourceConflictError(message="This offer is already held")
                if not hold:
                    hold = OfferHold(id=key, proposal=ref, expires=g.expires)
                hold.proposal = ref
                hold.expires = g.expires
            else:
                if not hold or hold.proposal != ref:
                    raise conflict
                hold.expires = 0
            await hold.save()
        effect.state = target
        await effect.save()
        await ReviewDecision.create(
            id=event_id,
            workspace=g.workspace,
            installation=g.app,
            epoch=g.epoch,
            reviewer=user,
            actor=g.actor,
            proposal=ref,
            decision=choice,
            at=time.time(),
        )
        if host.bound != g or not await p.active(g):
            raise conflict
        return {"state": target}
