"""Local Integral ASGI integration test. Real workspace, scheduler and worker."""

import asyncio
import json
import os
import sys
import time
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone

import pytest
from jvspatial.core.context import get_default_context

from app.agentive.services import app_schedules, work_items, work_lifecycle, work_worker
from app.agentive.work_models import WorkItem
from app.models.edges import COLLABORATES_ON, EXCLUDED_FROM, IS_MEMBER_OF
from app.models.nodes import App, Entry, Track, Workspace
from app.services import synergy_observer as p
from app.services.authorization_scope import authorization_scope
from app.services.hooks.registry import unregister_bundle_registrations
from tests.workspace_observer import effect_barriers  # noqa: F401

pytestmark = pytest.mark.usefixtures("effect_barriers")

if (
    os.getenv("BASE_URL")
    or os.getenv("INTEGRAL_TEST_DB") != "postgres"
    or os.getenv("TEST_LOCAL_ONLY") != "1"
):
    pytest.skip(
        "Requires disposable local PostgreSQL fixtures", allow_module_level=True
    )


async def request(client, method, url, **data):
    """Exercise the real ASGI API using an authenticated test account."""
    r = await client.request(method, "/api/" + url, **({"json": data} if data else {}))
    assert r.status_code in (200, 201), (r.status_code, r.text[:360])
    return r.json()


async def setup(c, owner, *, installation=None, purpose="operations.v1"):
    """Create the two private Tracks and bind local-only App metadata."""
    if installation is None:
        ws = (
            await request(
                c,
                "POST",
                "workspaces",
                name=(
                    "Private operations"
                    if purpose == "operations.v1"
                    else "Community workshops"
                ),
            )
        )["workspace"]["id"]
        aid = (
            await request(
                c,
                "POST",
                "apps",
                name="Dispatch fixture",
                workspace_id=ws,
                visibility="private",
            )
        )["app"]["id"]
    else:
        ws, aid, slug = installation

    async def track(title, fields):
        tid = (
            await request(
                c,
                "POST",
                "tracks",
                title=title,
                app_id=aid,
                workspace_id=ws,
                visibility="private",
            )
        )["track"]["id"]
        schema = {
            "fields": [
                {
                    "key": k,
                    "label": k.replace("_", " ").capitalize(),
                    "type": "number" if k == "units" else "text",
                }
                for k in fields
            ]
        }
        et = (
            await request(
                c, "POST", "entry-types", track_id=tid, name=title, form_schema=schema
            )
        )["entry_type"]["id"]
        return tid, et

    spec = p.PURPOSES[purpose]
    n, nt = await track("Request", [spec.goal, spec.needs, "units", *p.FIELDS])
    o, ot = await track(
        "Offer" if purpose != "operations.v1" else "Loan",
        [spec.goal, spec.offers, "units"],
    )
    app = await App.get(aid)
    if installation is None:
        slug = app.source_operational_model_slug = app.installed_package_slug = (
            "local-observation"
        )
        app.settings_schema = p.SCHEMA
        app.owner_user_id = owner.id
        await app.save()
    return p.Grant(
        ws,
        aid,
        slug,
        owner.user_id,
        purpose,
        n,
        o,
        nt,
        ot,
        n,
        owner.user_id,
        "off",
        time.time() + 900,
    )


async def settings(c, g, on):
    """Change the fixture setting through Core policy as the current caller."""
    return await request(
        c,
        "PATCH",
        f"apps/{g.app}/settings",
        settings={"synergy_enabled": on, "purpose": g.purpose},
    )


async def seed(c, g, need=False, dispatch="D7", units=3, resource=None):
    """Commit an ordinary Entry with structured resource fields."""
    spec = p.PURPOSES[g.purpose]
    if resource is None:
        resource = {
            "operations.v1": "barcode reader",
            "workshop.v1": "HTML mentor" if need else "HTML tutor",
            "resources.v1": "accessible venue",
        }[g.purpose]
    t, typ, k = (
        (g.needs, g.need_type, spec.needs)
        if need
        else (g.offers, g.offer_type, spec.offers)
    )
    row = await request(
        c,
        "POST",
        "entries",
        track_id=t,
        type_id=typ,
        title=(
            ("Request" if need else "Private offer")
            if g.purpose != "operations.v1"
            else ("Dispatch request" if need else "Private loan")
        ),
        custom_fields={spec.goal: dispatch, k: resource, "units": units},
    )
    return row["entry"]["id"]


async def detail(c, eid):
    """Read only the projected values returned on the real request."""
    return (
        (await request(c, "GET", "entries/" + eid))["entry"]
        .get("read_time_fields", {})
        .get("values", {})
    )


async def jobs(g):
    """Count scheduled work independently of the read-time projection."""
    return await WorkItem.find(
        {"context.workspace_id": g.workspace, "context.origin": "app_schedule"}
    )


async def receipts(g):
    """Inspect durable private receipts only from the qualification harness."""
    return await p.SynergyProposal.find({"context.workspace_id": g.workspace})


async def wait_for_pass(g, number, timeout=100):
    """Observe completed jobs without invoking the worker or reading the request."""
    async with asyncio.timeout(timeout):
        while True:
            items = await jobs(g)
            if len(items) >= number and all(i.status == "succeeded" for i in items):
                assert len({i.idempotency_key for i in items}) == number
                assert all(
                    i.principal_id == g.principal
                    and i.app_id == g.app
                    and i.kind == "app_tool"
                    and i.result_refs == ["app_tool:synergy_observe"]
                    for i in items
                )
                return items
            assert not any(i.status in {"failed", "dead_letter"} for i in items)
            await asyncio.sleep(0.4)


async def unattended(c, g, a):
    """Use the Core clock and App worker at their normal polling intervals."""
    stop = asyncio.Event()
    worker = asyncio.create_task(
        work_worker.worker_loop(
            worker_id="observer-proof",
            lease_seconds=60,
            stop_event=stop,
            kinds=work_worker.APP_JOB_KINDS,
        )
    )
    clock = asyncio.create_task(work_lifecycle._app_schedule_loop())
    start = asyncio.get_running_loop().time()

    def stage(msg):
        print(
            f"clock +{asyncio.get_running_loop().time()-start:.2f}s {msg}", flush=True
        )

    try:
        await wait_for_pass(g, 1)
        assert not await receipts(g)
        stage("first scheduled pass, two non-matches, zero receipts")
        b = await seed(c, g)
        stage("new loan committed through POST /api/entries")
        # No page read or manual schedule/worker call between the POST and receipt.
        await wait_for_pass(g, 2)
        rows = await receipts(g)
        assert len(rows) == 1 and rows[0].anchor_id == a and rows[0].related_id == b
        stage("second scheduled pass, one exact pair persisted before detail GET")
        await request(
            c,
            "PUT",
            "entries/" + b,
            custom_fields={
                "dispatch": "D7",
                "equipment_available": "barcode reader",
                "units": 4,
            },
        )
        stage("offer changed through PUT /api/entries")
        await wait_for_pass(g, 3)
        assert len(await receipts(g)) == 2
        stage("third scheduled pass, revised pair persisted without opening request")
        return b
    finally:
        clock.cancel()
        stop.set()
        await asyncio.gather(clock, return_exceptions=True)
        await worker


async def _arm(c, owner, reader, *, purpose="operations.v1"):
    g = await setup(c, owner, purpose=purpose)
    a = await seed(c, g, True, units=2)
    await reader.connect(
        await Workspace.get(g.workspace), edge=IS_MEMBER_OF, role="member"
    )
    for tid in (g.needs, g.offers):
        await reader.connect(await Track.get(tid), edge=COLLABORATES_ON, role="viewer")
    assert not await p.active(g)
    await settings(c, g, True)
    await get_default_context()._evict_from_cache(g.app)
    app = await App.get(g.app)
    g = replace(g, epoch=app.updated_at, recipient=reader.user_id)
    p._register(g)
    assert await p.active(g)
    return g, a


def _drop(g):
    p.revoke(g)
    unregister_bundle_registrations(g.workspace, g.slug)


async def _inbox(c):
    rows = await request(c, "GET", "notifications")
    return [r for r in rows["notifications"] if r["content"] == p.NOTICE]


async def _pages(g):
    return await p.ObserverDisposition.find({"context.workspace": g.workspace})


async def _due(g, seq):
    at = datetime.now(timezone.utc) + timedelta(minutes=seq * 3)
    assert await app_schedules.enqueue_due_app_schedules(now=at) == 1
    assert await app_schedules.enqueue_due_app_schedules(now=at) == 1
    rows = [i for i in await jobs(g) if i.status == "queued"]
    assert len(rows) == 1
    return rows[0].work_item_id


async def _worker():
    item = await work_worker.process_one_due_item(
        worker_id="fixture", lease_seconds=60, kinds=work_worker.APP_JOB_KINDS
    )
    assert item and item.status == "succeeded", (
        (item.status, item.failure) if item else "missing"
    )


async def _run(g, seq):
    await _due(g, seq)
    await _worker()


async def _child(g, point):
    source = """
import asyncio,json,os,sys
from jvspatial.core.context import GraphContext,set_default_context
from jvspatial.db.factory import create_database
from app.agentive.services import work_lifecycle,work_worker
from app.services import synergy_observer as p
from tests.workspace_observer import barrier
p.admit_effect=barrier
async def run():
    db=create_database(db_type="postgres")
    from jvspatial.db import get_database_manager
    from tests.conftest import _install_postgres_test_log_db
    get_database_manager().set_prime_database(db)
    set_default_context(GraphContext(database=db))
    logs=await _install_postgres_test_log_db()
    p._register(p.Grant(**json.loads(sys.argv[1])))
    try:
        if os.environ["TEST_PG_INTERRUPT"]=="recover":
            result=await work_lifecycle.run_startup_recovery()
            assert result.reclaimed==1
        else:
            item=await work_worker.process_one_due_item(worker_id="child",lease_seconds=30,kinds=work_worker.APP_JOB_KINDS)
            assert item and item.status=="succeeded", (item.status,item.failure) if item else "missing"
    finally:
        await logs.close()
        await db.close()
asyncio.run(run())
"""
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        source,
        json.dumps(asdict(g)),
        env={**os.environ, "TEST_PG_CHILD": "1", "TEST_PG_INTERRUPT": point},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, err = await asyncio.wait_for(child.communicate(), timeout=65)
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()
    expected = {"before": 71, "after": 72}.get(point, 0)
    assert child.returncode == expected, (
        child.returncode,
        err.decode()[-950:].replace(os.environ.get("PGPASSWORD", "-"), "<fixture>"),
    )
    await get_default_context().clear_cache()


async def _recover(g, job):
    item = await work_items._current_work_item(job)
    assert item.status == "running"
    expires = datetime.fromisoformat(item.lease_expires_at)
    remaining = (expires - datetime.now(timezone.utc)).total_seconds()
    assert 0 < remaining < 62
    await asyncio.sleep(remaining + 0.2)
    print(
        "worker lease elapsed naturally, starting recovery in another process",
        flush=True,
    )
    await _child(g, "recover")
    result = await work_items._current_work_item(job)
    assert result.status == "succeeded" and result.lease_fence > item.lease_fence, (
        result.status,
        result.failure,
    )


@pytest.mark.asyncio
async def test_crash(authenticated_client, test_user, second_user, second_user_client):
    """Stop a real scheduled worker on both sides of its private-effect commit."""
    c, d = authenticated_client, second_user_client
    g, a = await _arm(c, test_user, second_user)
    try:
        # Establish a completed empty sweep and let the short-lived worker exit.
        await _due(g, 0)
        await _child(g, "normal")
        baseline = await _pages(g)
        assert (
            len(baseline) == 1 and baseline[0].inspected == 0 and baseline[0].sweep == 1
        )
        b = await seed(c, g)
        committed = time.monotonic()
        health = (await c.get("/health")).status_code
        assert health == 200
        assert not await receipts(g) and not await _inbox(d)
        job = await _due(g, 1)
        await _child(g, "before")
        assert (
            len(await _pages(g)) == 1 and not await receipts(g) and not await _inbox(d)
        )
        age = time.monotonic() - committed
        assert age > 0 and (await c.get("/health")).status_code == 200
        print(
            f"ASGI HTTP {health}, sweep=1 pending=1 oldest_pending_seconds={age:.2f}",
            flush=True,
        )
        await _recover(g, job)
        assert (
            len(await _pages(g)) == 2
            and len(await receipts(g)) == len(await _inbox(d)) == 1
        )
        assert sorted((r.sweep, r.inspected) for r in await _pages(g)) == [
            (1, 0),
            (2, 1),
        ]
        assert (await receipts(g))[0].related_id == b
        print(
            f"sweep=2 pending=0 observed_by_seconds={time.monotonic()-committed:.2f}",
            flush=True,
        )
        assert (await detail(d, a))[p.FIELDS[1]] == p.entry_path(b, g.offers)
        assert (await request(d, "GET", "entries/" + b))["entry"]["id"] == b
        assert not await _inbox(c)
        print(
            "before commit crash: rollback then recovery = 1 private notice", flush=True
        )
        await request(
            c,
            "PUT",
            "entries/" + b,
            custom_fields={
                "dispatch": "D7",
                "equipment_available": "barcode reader",
                "units": 4,
            },
        )
        assert await detail(d, a) == p.EMPTY
        job = await _due(g, 2)
        await _child(g, "after")
        assert len(await _pages(g)) == 3 and len(await receipts(g)) == 2
        await _recover(g, job)
        assert len(await _pages(g)) == 3 and len(await receipts(g)) == 2
        assert "4 available" in (await detail(d, a))[p.FIELDS[0]]
        assert len(await _inbox(d)) == 1
        print(
            "after commit crash: recovered revised suggestion, 2 revisions, 1 notice",
            flush=True,
        )
    finally:
        _drop(g)


@pytest.mark.asyncio
async def test_backlog(
    authenticated_client, test_user, second_user, second_user_client
):
    """Carry an unmapped late offer across a worker restart and revisit an older edit."""
    c, d = authenticated_client, second_user_client
    g, a = await _arm(c, test_user, second_user)
    try:
        first = await seed(c, g, units=1)
        for i in range(24):
            await seed(c, g, dispatch=f"wrong{i}")
        late = await seed(c, g)
        await _run(g, 1)
        pages = await _pages(g)
        assert len(pages) == 1 and pages[0].inspected == 25 and pages[0].sweep == 0
        assert not await receipts(g) and not await _inbox(d)
        await request(
            c,
            "PUT",
            "entries/" + first,
            custom_fields={
                "dispatch": "D7",
                "equipment_available": "barcode reader",
                "units": 4,
            },
        )
        for i in range(3):
            await seed(c, g, dispatch=f"later{i}")
        await _due(g, 2)
        await _child(g, "normal")
        assert [r.related_id for r in await receipts(g)] == [late]
        assert (await detail(d, a))[p.FIELDS[1]] == p.entry_path(late, g.offers)
        await _run(g, 3)
        assert {r.related_id for r in await receipts(g)} == {first, late}
        await _run(g, 4)
        assert len(await receipts(g)) == 2
        assert sorted(r.inspected for r in await _pages(g)) == [1, 4, 25, 25]
        assert len(await _inbox(d)) == 1
        print(
            "25+1 then 25+4, fresh worker, behind-cursor edit after rewind, two matches, one initial interruption",
            flush=True,
        )
    finally:
        _drop(g)


@pytest.mark.asyncio
async def test_grants(authenticated_client, test_user, second_user, second_user_client):
    """Check separate evidence, interruption and expiry gates while work is pending."""
    c, d = authenticated_client, second_user_client
    g, a = await _arm(c, test_user, second_user)
    try:
        b = await seed(c, g)
        for seq, variant in enumerate(
            [
                replace(g, destination="external"),
                replace(g, existence_allowed=False),
                replace(g, expires=time.time() - 4),
            ],
            1,
        ):
            _drop(p._grants[g.workspace, g.slug])
            p._register(variant)
            await _run(g, seq)
            assert not await _inbox(d)
        assert len(await _pages(g)) == 2 and all(
            r.granted == 0 for r in await _pages(g)
        )
        assert await detail(d, a) == p.EMPTY
        _drop(variant)
        p._register(g)
        for seq in (4, 5):
            p._ready = asyncio.Event()
            p._release = asyncio.Event()
            await _due(g, seq)
            task = asyncio.create_task(_worker())
            try:
                await asyncio.wait_for(p._ready.wait(), 12)
                if seq == 4:
                    async with authorization_scope(
                        g.workspace, authority_mutation=True
                    ):
                        await second_user.connect(
                            await Entry.get(b), edge=EXCLUDED_FROM
                        )
                else:
                    await settings(c, g, False)
            finally:
                p._release.set()
                await task
                p._ready = p._release = None
            assert not await _inbox(d)
            assert await detail(d, a) == p.EMPTY
        assert len(await _pages(g)) == 3
        assert await detail(c, a) == p.EMPTY
        await _run(g, 6)
        assert len(await _pages(g)) == 3 and not await _inbox(d)
        print(
            "external and existence denied, expiry, queued revocation, queued disable and off: zero alerts",
            flush=True,
        )
    finally:
        _drop(g)


@pytest.mark.asyncio
async def test_persistent(
    authenticated_client, test_user, second_user, second_user_client
):
    """Observe two real scheduled transitions without reading the original request."""
    from app.services.change_event_logger import get_change_event_logger

    c, d = authenticated_client, second_user_client
    g, a = await _arm(c, test_user, second_user)
    try:
        await seed(c, g, dispatch="wrong")
        await seed(c, g, units=1)
        b = await unattended(c, g, a)
        projection = await detail(d, a)
        assert projection[p.FIELDS[1]] == p.entry_path(b, g.offers)
        assert len(await _inbox(d)) == 1 and not await _inbox(c)
        assert "4 available" in projection[p.FIELDS[0]]
        print("authorized detail:", projection[p.FIELDS[0]], flush=True)
        await request(
            c,
            "PUT",
            "entries/" + b,
            custom_fields={
                "dispatch": "D7",
                "equipment_available": "barcode reader",
                "units": 1,
            },
        )
        assert await detail(d, a) == p.EMPTY
        await _run(g, 4)
        assert len(await _inbox(d)) == 1 and len(await receipts(g)) == 2
        pages = await _pages(g)
        assert len(pages) == 4 and all(row.principal == g.principal for row in pages)
        assert sum(r.matched for r in pages) == 2 and sum(r.granted for r in pages) == 1
        for page in pages:
            events = await get_change_event_logger().find_all(scope="job:" + page.job)
            assert events
            assert any(
                e.log_data["actor_id"] == g.principal
                and e.log_data["actor_kind"] == "human"
                and e.event_code == "tool.invoke"
                for e in events
            ), [e.event_code for e in events]
            assert "barcode reader" not in str([e.log_data for e in events])
        print(
            "insufficient offer withdrawn on read; replay 1 notice; tool.invoke attributed to human principal",
            flush=True,
        )
    finally:
        _drop(g)


@pytest.mark.asyncio
async def test_commit_order(
    authenticated_client, test_user, second_user, second_user_client
):
    """Race a coordinated exclusion after writes but before the effect commits."""
    c, d = authenticated_client, second_user_client
    g, a = await _arm(c, test_user, second_user)
    started, admitted = asyncio.Event(), asyncio.Event()

    async def exclude(b):
        started.set()
        async with authorization_scope(g.workspace, authority_mutation=True):
            admitted.set()
            await second_user.connect(await Entry.get(b), edge=EXCLUDED_FROM)

    try:
        b = await seed(c, g)
        p._written, p._unlock = asyncio.Event(), asyncio.Event()
        await _due(g, 1)
        writer = asyncio.create_task(_worker())
        try:
            await asyncio.wait_for(p._written.wait(), 12)
            exclusion = asyncio.create_task(exclude(b))
            await asyncio.wait_for(started.wait(), 4)
            await asyncio.sleep(0.15)
            assert not admitted.is_set() and not exclusion.done()
            assert not await _pages(g)
        finally:
            p._unlock.set()
            await asyncio.wait_for(writer, 10)
        await asyncio.wait_for(exclusion, 10)
        assert admitted.is_set() and await detail(d, a) == p.EMPTY
        assert (await detail(c, a))[p.FIELDS[1]] == p.entry_path(b, g.offers)
        assert len(await _pages(g)) == len(await _inbox(d)) == 1
        assert b not in str(await _inbox(d))
        print(
            "effect first, cooperative exclusion waited, next read withheld, neutral notice remains",
            flush=True,
        )
    finally:
        p._written = p._unlock = None
        _drop(g)


@pytest.mark.asyncio
async def test_reconcile(
    authenticated_client, test_user, second_user, second_user_client
):
    """Revisit a recipient behind the cursor while later arrivals keep coming."""
    c, d = authenticated_client, second_user_client
    g, a = await _arm(c, test_user, second_user)
    try:
        b = await seed(c, g)
        async with authorization_scope(g.workspace, authority_mutation=True):
            await second_user.connect(await Entry.get(b), edge=EXCLUDED_FROM)

        async def append_batch(tag):
            for i in range(26):
                await seed(c, g, dispatch=f"other-{tag}-{i}")

        await append_batch("first")
        await _run(g, 1)
        assert not await _inbox(d) and await detail(d, a) == p.EMPTY
        assert len(await receipts(g)) == 1
        async with authorization_scope(g.workspace, authority_mutation=True):
            assert await second_user.disconnect(
                await Entry.get(b), edge_type=EXCLUDED_FROM
            )
        await append_batch("second")
        await _run(g, 2)
        assert not await _inbox(d)
        # Keep the normal per-user creation limit. No request is retried after an uncertain write.
        await asyncio.sleep(61)
        await append_batch("third")
        await _run(g, 3)
        assert sorted(r.inspected for r in await _pages(g)) == [2, 25, 25]
        assert len(await _inbox(d)) == 1
        assert (await detail(d, a))[p.FIELDS[1]] == p.entry_path(b, g.offers)
        assert (await request(d, "GET", "entries/" + b))["entry"]["id"] == b
        assert (await c.delete("/api/entries/" + b)).status_code in (200, 204)
        assert await detail(d, a) == p.EMPTY and await detail(c, a) == p.EMPTY
        assert (await d.get("/api/entries/" + b)).status_code in (403, 404)
        await _run(g, 4)
        assert len(await _inbox(d)) == 1 and len(await receipts(g)) == 1
        print(
            "79 offers, +26 per wave, eligible older recipient after rewind, deletion withheld, one neutral notice",
            flush=True,
        )
    finally:
        _drop(g)
