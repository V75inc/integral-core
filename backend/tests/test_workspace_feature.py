"""Disposable workspace integration. All provider transports remain off."""

import asyncio
from dataclasses import replace

import pytest

from app.agentive.services import app_schedules, profile_management
from app.models.edges import COLLABORATES_ON, EXCLUDED_FROM
from app.models.nodes import App, Entry, User
from app.modules.synergy import Policy
from app.services import synergy_observer as p
from app.services import workspace_features as features
from app.services.authorization_scope import authorization_scope
from app.services.synergy_workspace import Workspace
from tests import test_workspace_observer as f
from tests.contract.test_named_staff_run_attribution_postgres import publish_staff
from tests.test_synergy_insights import attach
from tests.workspace_observer import effect_barriers  # noqa: F401

pytestmark = pytest.mark.usefixtures("effect_barriers")


async def provision(c, owner, member, *, installation=None, purpose="operations.v1"):
    """Synthetic trusted installation with a named read-only reviewer and two private Tracks."""
    goal = None
    if installation and purpose not in f.p.PURPOSES:
        from tests.fixtures.synergy_configured import sources

        g, a, goal = await sources(c, owner, installation, purpose)
    elif installation is None:
        g, a = await f._arm(c, owner, member, purpose=purpose)
        f._drop(g)
        await f.settings(c, g, False)
    else:
        g = await f.setup(c, owner, installation=installation, purpose=purpose)
        a = await f.seed(c, g, True, units=2)
    headers = {"X-Integral-Scope": "ws:" + g.workspace}
    published = await publish_staff(
        c,
        headers,
        "Dispatch reviewer" if purpose == "operations.v1" else "Community reviewer",
    )
    cfg = await profile_management.record(g.workspace)
    actor = cfg.profiles["staff"]["service_principal_id"]
    g = replace(
        g,
        operations=() if installation else ("flag", "reserve"),
        actor=actor,
        profile_version=str(published["profiles"]["staff"]["published"]["version"]),
    )
    app = await App.get(g.app)
    reader = await User.get(actor)
    for subject in (reader, member):
        await subject.connect(app, edge=COLLABORATES_ON, role="viewer")
    if goal is None:
        goal = await f.seed(c, g, dispatch="objective")
    root = await Entry.get(goal)
    g = replace(
        g,
        objective=goal,
        objective_revision=f"{root.record_revision}@{root.updated_at}",
    )
    await attach(a, goal)
    return Workspace(g, p, a), goal


async def supply(c, module, goal, units=3):
    """Add an unknown source after the clock is running."""
    b = await f.seed(c, module.template, units=units)
    await attach(b, goal)
    return b


def route(g):
    """Workspace-scoped configuration and read projection."""
    return "/api/workspaces/" + g.workspace + "/features/synergy"


async def save(c, g, **params):
    """Use the same versioned endpoint as the native settings panel."""
    data = (await c.get(route(g) + "?edit=true")).json()
    assert "version" in data, list(data)
    result = await c.put(
        route(g),
        json={"policy": {**data["policy"], **params}, "version": data["version"]},
    )
    assert result.status_code == 200, (result.status_code, result.text[:145])
    return result.json()


@pytest.mark.asyncio
async def test_module(authenticated_client, test_user, second_user, second_user_client):
    """Check admission, disabled queue absence, genuine intervention and scope."""
    c, d = authenticated_client, second_user_client
    assert await app_schedules.enqueue_due_app_schedules() == 0
    m, goal = await provision(c, test_user, second_user)
    g = m.template
    features.register(g.workspace, "synergy", m)
    try:
        await m.restore()
        assert not m.bound
        with pytest.raises(ValueError):
            p.install(g)
        denied = replace(
            g,
            policy=Policy(
                enabled=True,
                needs=True,
                offers=True,
                suggest=True,
                operation="flag",
                execute=True,
            ),
            operations=(),
            destination="field",
        )
        with pytest.raises(ValueError):
            p.install(denied)
        assert (
            await app_schedules.enqueue_due_app_schedules() == 0 and not await f.jobs(g)
        )
        assert (await d.get(route(g) + "?edit=true")).status_code == 403
        assert (
            await d.put(route(g), json={"policy": {}, "version": "bad"})
        ).status_code == 403
        cfg = await save(
            c,
            g,
            enabled=True,
            needs=True,
            offers=True,
            suggest=True,
            operation="flag",
            execute=True,
            dry_run=False,
        )
        assert cfg["running"]
        assert "no-store" in (await c.get(route(g))).headers["Cache-Control"]
        assert (
            await c.put(route(g), json={"version": "stale", "policy": cfg["policy"]})
        ).status_code == 409
        for obj in (
            {"chat": True},
            {"external": True},
            {"identity": "owner"},
            {"needs": False},
        ):
            res = await c.put(
                route(g),
                json={"version": cfg["version"], "policy": {**cfg["policy"], **obj}},
            )
            assert res.status_code in (400, 422), res.status_code
        b = await supply(c, m, goal)
        await f._run(g, 1)
        view = (await c.get(route(g))).json()
        assert view["proposal"]["action"] == "flag", view
        assert (await d.get(route(g))).json()["proposal"]["available"] == 3
        await m.restore()
        await f._run(g, 2)
        assert (
            len(await f.receipts(g)) == 1 and len(await p.ReviewReceipt.find({})) == 1
        )
        async with authorization_scope(g.workspace, authority_mutation=True):
            await second_user.connect(await Entry.get(b), edge=EXCLUDED_FROM)
        assert (await d.get(route(g))).json() == {"enabled": True, "proposal": None}
        await save(c, g, operation="reserve")
        await f._run(g, 3)
        assert (await c.get(route(g))).json()["proposal"][
            "action"
        ] == "approval_required"
        p._ready, p._release = asyncio.Event(), asyncio.Event()
        await f._due(g, 4)
        task = asyncio.create_task(f._worker())
        try:
            await asyncio.wait_for(p._ready.wait(), 10)
            await save(c, g, enabled=False, execute=False, dry_run=True)
        finally:
            p._release.set()
            await task
            p._ready = p._release = None
        assert await app_schedules.enqueue_due_app_schedules() == 0
        assert len(await f._pages(g)) == 3
        assert (await c.get(route(g))).json() == {"enabled": False}
        print("off=0, flag, replay, excluded, reserve pending, disable fence, off=0")
    finally:
        features.detach(g.workspace, "synergy")


@pytest.mark.asyncio
async def test_two_active_purposes(authenticated_client, test_user, second_user):
    """One scheduler must not mix the same owner's unrelated simultaneous purposes."""
    from datetime import datetime, timedelta, timezone

    c = authenticated_client
    business, dispatch = await provision(c, test_user, second_user)
    workshop, initiative = await provision(
        c, test_user, second_user, purpose="workshop.v1"
    )
    workshop.template = replace(
        workshop.template, aliases=(("HTML tutor", "HTML mentor"),)
    )
    modules = (business, workshop)
    try:
        for module in modules:
            g = module.template
            features.register(g.workspace, "synergy", module)
            await save(c, g, enabled=True, needs=True, offers=True, suggest=True)
        loan = await supply(c, business, dispatch)
        tutor = await supply(c, workshop, initiative)
        at = datetime.now(timezone.utc) + timedelta(minutes=2)
        assert await app_schedules.enqueue_due_app_schedules(now=at) == 2
        await f._worker()
        await f._worker()
        for module, expected, excluded in (
            (business, loan, tutor),
            (workshop, tutor, loan),
        ):
            result = await c.get(route(module.template))
            assert result.status_code == 200
            current = result.json()["proposal"]
            assert current["purpose"] == module.template.purpose
            assert expected in current["offer"] and excluded not in result.text
        await save(c, business.template, enabled=False)
        assert (await c.get(route(business.template))).json() == {"enabled": False}
        assert (
            tutor in (await c.get(route(workshop.template))).json()["proposal"]["offer"]
        )
    finally:
        for module in modules:
            features.detach(module.template.workspace, "synergy")
