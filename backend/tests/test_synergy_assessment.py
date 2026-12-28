"""Fictional, two-decision evaluation. The default path never contacts a model."""

import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from app.models.edges import EXCLUDED_FROM
from app.models.nodes import Entry
from app.services import chat_threads
from app.services import synergy_observer as p
from app.services import workspace_features as features
from app.services.authorization_scope import authorization_scope
from tests import test_workspace_feature as fixture
from tests import test_workspace_observer as f
from tests.test_native_notice import bind, enable
from tests.test_synergy_insights import attach

MODEL = "deepseek-v4.1-flash"
REQUEST = ("D7", "barcode reader", 2)
MATCH = ("D7", "barcode reader", 3)
MISS = ("D7", "barcode reader stand", 3)


def signature(x):
    """Only the exact checked-in synthetic inputs may leave this test."""
    return x.goal, x.resource, x.units


async def assess(subject):
    """Local deterministic double or isolated, operator-provided, two-case test adapter."""
    assert subject in (MATCH, MISS)
    payload = {"request": REQUEST, "offer": subject}
    if os.environ.get("SYNERGY_LIVE_SYNTHETIC") != "deepseek-two":
        return {
            "provider": "offline",
            "model": "fixture",
            "compatible": subject == MATCH,
            "reason": "same_equipment" if subject == MATCH else "different_equipment",
            "required": 2,
            "available": 3,
        }
    helper = Path(os.environ["SYNERGY_TEST_ADAPTER"])
    assert helper.is_absolute() and helper.is_file() and not helper.is_symlink()
    assert helper.stat().st_uid == os.getuid() and not helper.stat().st_mode & 0o077
    proc = await asyncio.create_subprocess_exec(
        str(helper),
        stdin=-1,
        stdout=-1,
        stderr=-3,
        env={"PATH": "/usr/bin:/bin", "HOME": os.environ["HOME"]},
    )
    try:
        out, _ = await asyncio.wait_for(
            proc.communicate(json.dumps(payload).encode()), timeout=60
        )
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    assert proc.returncode == 0 and len(out) < 512
    result = json.loads(out)
    assert result["provider"] == "ollama_cloud" and result["model"] == MODEL
    return result


@pytest.mark.asyncio
async def test_assessment(authenticated_client, test_user, second_user, tmp_path):
    """Real App job and Insights. The inference boundary receives two approved triples only."""
    c = authenticated_client
    m, goal = await fixture.provision(c, test_user, second_user)
    t = await bind(m, tmp_path)
    traces = {}
    skipped = set()

    async def qualify(g, item):
        assert item.status == "running" and item.origin == "app_schedule"
        ctx = p.ToolContext(
            user_id=g.actor,
            workspace_id=g.workspace,
            scope="app:" + g.app,
            read_only=True,
        )
        a = await p.read(g, ctx, m.anchor, "need")
        assert signature(a) == REQUEST and await p.current_goal(g, ctx)
        rows, meta = await p.fetch_accessible_entries_page(
            g.actor,
            workspace_id=g.workspace,
            track_id=g.offers,
            limit=p.WINDOW,
            include_total=False,
        )
        assert not meta.get("has_more")
        allowed = set()
        for row in rows:
            b = p.fact(g, row, "offer")
            if not b or row.id == goal:
                continue
            if not await p.insights(g.actor, g.workspace, g.app, a.id, b.id, goal):
                skipped.add(b.id)
                continue
            assert b.id in {good, near}
            if (a, b) not in traces:
                assert len(traces) < 2 and await p.active(g)
                result = await assess(signature(b))
                assert set(result) == {
                    "compatible",
                    "required",
                    "available",
                    "reason",
                    "provider",
                    "model",
                }
                assert type(result["compatible"]) is bool and (
                    result["required"],
                    result["available"],
                ) == (2, 3)
                assert result["reason"] in {"same_equipment", "different_equipment"}
                assert result["compatible"] == (result["reason"] == "same_equipment")
                traces[a, b] = result
                print(
                    "SYNTHETIC",
                    signature(a),
                    signature(b),
                    json.dumps(result, sort_keys=True),
                    flush=True,
                )
            if traces[a, b]["compatible"]:
                allowed.add((a, b))
        return frozenset(allowed)

    m.template = replace(m.template, qualify=qualify)
    g = m.template
    features.register(g.workspace, "synergy", m)
    try:
        await enable(c, g)
        good = await fixture.supply(c, m, goal)
        row = await f.request(
            c,
            "POST",
            "entries",
            track_id=g.offers,
            type_id=g.offer_type,
            title="Accessory loan",
            custom_fields={
                "dispatch": MISS[0],
                "equipment_available": MISS[1],
                "units": MISS[2],
            },
        )
        near = row["entry"]["id"]
        await attach(near, goal)
        excluded = await fixture.supply(c, m, goal)
        unlinked = await f.seed(c, g)
        async with authorization_scope(g.workspace, authority_mutation=True):
            await (await p.get_user_node(g.actor)).connect(
                await Entry.get(excluded), edge=EXCLUDED_FROM
            )
        await f._due(g, 1)
        job = await f.work_worker.process_one_due_item(
            worker_id="controlled-evaluation",
            lease_seconds=180,
            kinds=f.work_worker.APP_JOB_KINDS,
        )
        assert job and job.status == "succeeded"
        assert skipped == {unlinked}
        assert len(traces) == 2 and {
            b.id: r["compatible"] for (_, b), r in traces.items()
        } == {near: False, good: True}
        (record,) = await p.ReviewReceipt.find({})
        assert record.route == p.ROUTE and record.state == "none"
        print("SYNTHETIC", record.route, flush=True)
        (msg,) = await chat_threads.list_messages(t)
        assert msg.role == "app" and not await f._inbox(c)
        url = "/api/chat/threads/" + t.id + "/app-notices/" + msg.id

        async def resolve():
            res = await c.get(url, headers={"X-Integral-Scope": "ws:" + g.workspace})
            assert res.status_code == 200
            return res.json()["notice"]

        assert (await resolve())["link"] == p.entry_path(good, g.offers)
        await m.restore()
        await f._run(g, 2)
        async with authorization_scope(g.workspace, authority_mutation=True):
            await (await p.get_user_node(g.actor)).connect(
                await Entry.get(good), edge=EXCLUDED_FROM
            )
        assert await resolve() is None
        await f._run(g, 3)
        assert len(traces) == 2 and len(await chat_threads.list_messages(t)) == 1
        assert len(await p.SynergyProposal.find({})) == 1 and not await f._inbox(c)
        print(
            "SYNTHETIC proposals=1 chat=1 inbox=0 operations=0 unauthorized=0 unlinked=0 revoked_link=false passes=3",
            flush=True,
        )
    finally:
        features.detach(g.workspace, "synergy")
