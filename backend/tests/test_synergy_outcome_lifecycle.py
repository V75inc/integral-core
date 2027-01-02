"""Exercise signed Outcomes, assistant recall, source loss and in-flight cancellation."""

import asyncio
import json
import time
from types import SimpleNamespace

import pytest
import yaml
from nacl.encoding import Base64Encoder
from nacl.signing import SigningKey

from app.agentive.services.app_schedules import enqueue_due_app_schedules
from app.agentive.tooling.dispatch import dispatch_tool
from app.models.edges import COLLABORATES_ON, EXCLUDED_FROM
from app.models.nodes import App, Entry, User
from app.modules.synergy_discovery import CheckedAudit, Output
from app.modules.synergy_outcomes import outcome_schema
from app.services import synergy_discovery as d
from app.services import (
    synergy_goals,
    synergy_observer,
    synergy_setup,
)
from app.services import synergy_vocabulary as model
from app.services import workspace_feature_lifecycle as feature
from app.services import (
    workspace_features,
)
from app.services.app_lifecycle import install_app
from app.services.hooks.install_hook import rehydrate_all_installed_bundles
from app.services.operational_model_loader import (
    load_library_operational_models_with_issues,
)
from app.services.operational_model_signature import compute_bundle_payload
from app.services.synergy_provider import PROVIDER, factory, read_scope
from tests import test_workspace_feature as fixture
from tests import test_workspace_observer as f
from tests.fixtures.library_models import publish_library_spec

pytestmark = [pytest.mark.postgres, pytest.mark.contract, pytest.mark.asyncio]


@pytest.mark.parametrize("fast", [False, True])
async def test_lifecycle(
    fast, authenticated_client, test_user, second_user, tmp_path, monkeypatch
):
    slug = PROVIDER.package
    package_root = tmp_path / "packages"
    bundle = package_root / slug
    bundle.mkdir(parents=True)
    (bundle / "operational-model.yaml").write_text(
        yaml.safe_dump(
            {
                "integral_operational_model_version": 3,
                "scope": "app",
                "package": {
                    "slug": slug,
                    "name": "Synergy",
                    "version": "1.0.0",
                    "class": "community_app",
                    "trust_tier": "trusted",
                },
                "app": {
                    "workspace_features": [{"provider_key": "synergy"}],
                    "settings_schema": synergy_observer.SCHEMA,
                    "tracks": [],
                },
            }
        )
    )
    signer = SigningKey.generate()
    (bundle / "signature.bin").write_bytes(
        signer.sign(compute_bundle_payload(bundle)).signature
    )
    monkeypatch.setenv(
        "INTEGRAL_OPERATIONAL_MODEL_PUBKEY",
        signer.verify_key.encode(encoder=Base64Encoder).decode(),
    )
    monkeypatch.setenv("INTEGRAL_PACKAGE_PATHS", str(package_root))
    monkeypatch.setenv("INTEGRAL_CORE_ONLY", "0")
    specs, issues = load_library_operational_models_with_issues(
        package_paths=[package_root], core_only=False, verify_signatures=True
    )
    assert not issues
    signed = next(spec for spec in specs if spec.slug == slug)
    assert signed.signature_reason == "valid"
    library = await publish_library_spec(signed)
    monkeypatch.setattr(feature, "lifecycle", feature.Lifecycle(feature.HOST_PROVIDERS))
    c = authenticated_client
    ws = (await f.request(c, "POST", "workspaces", name="Synthetic optional"))[
        "workspace"
    ]["id"]
    installed = await install_app(
        workspace_id=ws,
        library_cp_id=library.id,
        actor_id=test_user.id,
        include_seed_data=False,
        settings={},
    )
    app = installed["app_id"]
    identity = await feature.lifecycle.setup(ws, app, "synergy")
    assert identity is not None
    url = f"/api/workspaces/{ws}/features/synergy"
    assert (await c.get(url)).status_code == 404
    assert await enqueue_due_app_schedules() == 0
    monkeypatch.setattr(synergy_setup, "lifecycle", feature.lifecycle)
    headers = {"X-Integral-Scope": "ws:" + ws}
    published = await fixture.publish_staff(c, headers, "Synthetic reviewer")
    cfg = await fixture.profile_management.record(ws)
    actor = cfg.profiles["staff"]["service_principal_id"]
    version = str(published["profiles"]["staff"]["published"]["version"])
    agent = await User.get(actor)
    await agent.connect(await App.get(app), edge=COLLABORATES_ON, role="viewer")
    shared = {
        "workspace": ws,
        "app": app,
        "definition": identity.definition,
        "artifact": identity.artifact,
        "owner": test_user.user_id,
        "expires": time.time() + 1800,
    }
    root = tmp_path / "approved"
    folder = root / app
    folder.mkdir(parents=True)
    signer = SigningKey.generate()
    monkeypatch.setenv("INTEGRAL_SYNERGY_SCOPE_DIR", str(root))
    monkeypatch.setenv(
        "INTEGRAL_SYNERGY_SCOPE_PUBKEY",
        signer.verify_key.encode(encoder=Base64Encoder).decode(),
    )

    async def sign(scope):
        (folder / "scope.json").write_text(json.dumps(scope))
        (folder / "signature.bin").write_bytes(
            signer.sign(compute_bundle_payload(folder)).signature
        )
        monkeypatch.setenv(
            d.SOURCE_ENV, json.dumps([compute_bundle_payload(folder).hex()])
        )
        await rehydrate_all_installed_bundles()
        assert read_scope(identity)
        assert await factory(identity)

    async def settings():
        r = await c.get(url + "?edit=true")
        assert r.is_success, r.text[:250]
        return r.json()

    await sign(dict(shared, mode="records-v1"))
    state = await settings()
    r = await c.put(url, json={"version": state["version"], "setup": "outcomes"})
    assert r.is_success, r.text[:250]
    store = await synergy_goals.records(SimpleNamespace(app=app, workspace=ws))
    from app.models.nodes import EntryType

    assert set(store.tracks) == {"outcome"}
    spec = await EntryType.get(store.types["outcome"])
    assert [
        (i["key"], i.get("required", False)) for i in spec.form_schema["fields"]
    ] == [(i["key"], i.get("required", False)) for i in outcome_schema()["fields"]]
    operations = (
        await f.request(
            c, "POST", "apps", name="Operations", workspace_id=ws, visibility="private"
        )
    )["app"]["id"]
    await agent.connect(await App.get(operations), edge=COLLABORATES_ON, role="viewer")
    tid = (
        await f.request(
            c,
            "POST",
            "tracks",
            app_id=operations,
            workspace_id=ws,
            title="Dispatch log",
            visibility="private",
        )
    )["track"]["id"]
    kind = (
        await f.request(
            c,
            "POST",
            "entry-types",
            track_id=tid,
            name="Log",
            form_schema={"fields": []},
        )
    )["entry_type"]["id"]
    await sign(
        dict(
            shared,
            actor=actor,
            actor_revision=version,
            workspace_purpose=True,
            objective=app,
            objective_revision=identity.artifact,
            chat_thread="",
            chat_title="",
            purpose="discover.v1",
            inputs=[dict(app=operations, track=tid, type_id=kind)],
            discovery={
                "mode": "sources",
                "model": "deepseek-v4.1-flash",
                "calls": None,
            },
        )
    )
    state = await settings()
    policy = {
        **state["policy"],
        "goal_track": store.tracks["outcome"],
        "intent": "",
        "enabled": True,
        "suggest": True,
        "needs": True,
        "offers": False,
        "cloud_review": True,
        "watch_sources": True,
        "revisit": False,
        "daily_reviews": "unlimited",
        "chat": False,
        "inbox": False,
        "execute": False,
    }
    r = await c.put(url, json={"version": state["version"], "policy": policy})
    assert r.is_success, r.text[:250]
    g = workspace_features._registry[(ws, "synergy")].bound
    assert await synergy_observer.active(g)
    from app.services.authorization_scope import authorization_scope
    from tests.fixtures.synergy_lifecycle import restore

    async def add(role, title, body, **fields):
        return (
            await f.request(
                c,
                "POST",
                "entries",
                title=title,
                body=body,
                track_id=tid if role == "log" else store.tracks[role],
                type_id=kind if role == "log" else store.types[role],
                custom_fields=fields,
            )
        )["entry"]["id"]

    async def pair(key):
        a = await add(
            "log", key + " departures", key + " departure held for inspection"
        )
        b = await add(
            "log", key + " checks", key + " inspection finished after departure time"
        )
        return a, b

    async def field():
        result = await c.get(url)
        assert result.is_success
        return result.json()

    async def query(q="", principal=None):
        r = await dispatch_tool(
            "integral_call_workspace_tool",
            {"tool_key": "synergy_insights", "input": {"query": q} if q else {}},
            principal_id=principal or test_user.user_id,
            scope=ws,
            skill_tools_required=[
                "integral_list_workspace_tools",
                "integral_call_workspace_tool",
            ],
        )
        if r.is_error:
            return {"denied": True}
        return r.data["output"]

    def titles(result):
        return [i["title"] for i in result["suggestions"]]

    started = asyncio.Event()
    release = asyncio.Event()
    calls = []
    current = "Alpha"

    other_title = "Keep inspections within their allotted time"
    other_rule = "Do not treat plans as actual times."

    async def respond(prompt, data, schema, limit):
        assert "PRIVATE" not in str(data)
        assert data["purpose"]["guardrails"] == [
            (
                other_rule
                if data["purpose"]["outcome"] == other_title
                else "Never infer the driver."
            )
        ]
        calls.append((current, schema.__name__))
        if schema is Output:
            matches = {e["title"]: e for e in data["entries"]}
            pair = "Held" if current == "Fresh" else current
            keys = [f"{pair} {part}" for part in ("departures", "checks")]
            if any(key not in matches for key in keys):
                # A new Outcome revision starts a fresh bounded sweep.
                return Output(links=[])
            a, b = (matches[k] for k in keys)
            return Output(
                links=[
                    dict(
                        first=a["id"],
                        second=b["id"],
                        title=current + " inspection delay",
                        reason="Inspection timing may explain a delayed departure.",
                        uncertainty="The departure could have moved for other reasons.",
                        next_decision="Should we compare inspection and departure times?",
                        quote_first=a["body"],
                        quote_second=b["body"],
                    )
                ]
            )
        assert schema is CheckedAudit
        if current == "Held":
            started.set()
            await asyncio.wait_for(release.wait(), 20)
        return schema(
            decisions=[
                dict(
                    index=0,
                    assessment="Compare timing",
                    purpose_fit="direct",
                    support="usable",
                    grounded=True,
                    countercheck="If the departure was delayed first, reconsider the inspection link.",
                )
            ]
        )

    monkeypatch.setattr(model, "_complete", respond)
    definition = {
        "synergy_context": [tid],
        "guardrails": [
            {
                "id": "00000000-0000-4000-8000-000000000001",
                "rule": "Never infer the driver.",
            }
        ],
    }
    goal = await add(
        "outcome", "Reduce dispatch delays", "", stage="Active", **definition
    )
    await add("outcome", "PRIVATE draft", "", stage="Draft")
    first, _ = await pair(current)

    async def fill(prefix):
        for i in range(10):
            await add(
                "log",
                f"{prefix} packing slip {i}",
                "Synthetic transit record for a different shipment.",
            )

    await fill("Batch One")
    await f._run(g, 1)
    a = await query()
    assert titles(a) == ["Alpha inspection delay"]
    current = "Bravo"
    second, _ = await pair(current)
    await fill("Batch Two")

    async def until_seen(key, n):
        for j in range(n, n + 5):
            await f._run(g, j)
            if (key, "CheckedAudit") in calls:
                return j
        assert False, "not seen"

    seq = await until_seen(current, 2)
    b = await query()
    assert titles(b) == ["Bravo inspection delay", "Alpha inspection delay"]
    prior = await query("Alpha")
    assert titles(prior) == ["Alpha inspection delay"]
    assert [s["historical"] for s in b["suggestions"]] == [False, True]
    assert prior["suggestions"][0]["historical"]
    assert titles(await query("Reduce dispatch delays")) == titles(b)
    assert (await query(principal=second_user.user_id)).get("denied")
    async with authorization_scope(ws, authority_mutation=True):
        await agent.connect(await Entry.get(first), edge=EXCLUDED_FROM)
    restricted = await field()
    assert restricted.get("proposal") and not restricted.get("others")
    assert "Alpha" not in str(restricted) and first not in str(restricted)
    assert titles(await query()) == ["Bravo inspection delay"] and not (
        await query("Alpha")
    ).get("suggestions")
    await restore(agent, g, first)
    assert titles(await query()) == titles(b)
    from app.models.nodes import ChatMessage, Notification

    p = synergy_observer

    async def inventory(stage):
        runs = await d.DiscoveryRun.find({"context.workspace": ws})
        proposals = await p.SynergyProposal.find({"context.workspace_id": ws})
        claims = await p.ObserverInterruption.find({"context.workspace": ws})
        messages = await ChatMessage.find({})
        notifications = await Notification.find({})
        outstanding = [
            j.status
            for j in await f.jobs(g)
            if j.status not in ("succeeded", "cancelled")
        ]
        assert all("Held inspection delay" not in str(x.links) for x in runs)
        assert not claims and not await f._inbox(c)
        return (
            sorted(x.id for x in proposals),
            sorted(x.id for x in messages),
            sorted(x.id for x in notifications),
            outstanding,
        )

    async def change(stage, title=None):
        args = {"custom_fields": {"stage": stage, **definition}}
        if title:
            args["title"] = title
        await f.request(c, "PUT", "entries/" + goal, **args)
        tracked = await synergy_goals.active_outcomes(g)
        if stage == "Paused":
            assert tracked == ()
        if title:
            assert len(tracked) == 1 and tracked[0]["title"] == title

    async def quiet():
        visible = await field()
        assert not visible.get("proposal") and not visible.get("others")
        assert not (await query()).get("suggestions")
        for token in ["Alpha", "Bravo", "Held"]:
            assert not (await query(token)).get("suggestions")

    current = "Held"
    held, _ = await pair(current)
    baseline = await inventory("before")
    assert len(baseline[0]) == 2
    for seq in range(seq + 1, seq + 6):
        await f._due(g, seq)
        wait = asyncio.create_task(started.wait())
        task = asyncio.create_task(f._worker())
        await asyncio.wait(
            [task, wait], timeout=14, return_when=asyncio.FIRST_COMPLETED
        )
        if started.is_set():
            break
        wait.cancel()
        await task
    assert started.is_set()
    title = "Reduce inspection delays before dispatch"
    try:
        await change("Paused")
        assert (await field())["discovery"] == "no_active_goals"
        await quiet()
        if fast:
            await change("Active", title)
            await quiet()
    finally:
        release.set()
        await task
    assert await inventory("released") == baseline
    await quiet()
    if not fast:
        before = len(calls)
        seq += 1
        await f._run(g, seq)
        assert len(calls) == before
        await quiet()
        assert await inventory("paused replay") == baseline
        await change("Active", title)
        await quiet()
    assert await inventory("re-enabled") == baseline
    current = "Fresh"
    seq = await until_seen(current, seq + 1)
    out = await query()
    assert out["purpose"] == title and titles(out) == ["Fresh inspection delay"], out
    assert (await field())["proposal"]["resource"] == "Fresh inspection delay"
    after = await inventory("fresh")
    assert len(after[0]) == 3 and baseline[1:] == after[1:]
    before = len(calls)
    await rehydrate_all_installed_bundles()
    await f._run(g, seq + 1)
    assert before == len(calls)
    assert await inventory("rehydrate replay") == after
    assert await query() == out and titles(await query("Held")) == []
    assert "Held inspection delay" not in str(await field())
    # The same evidence may independently matter under two different
    # Outcomes. Never merge their Guardrails or lose attribution on recall.
    if fast:
        other_id = await add(
            "outcome",
            other_title,
            "",
            stage="Active",
            synergy_context=[tid],
            guardrails=[
                {"id": "00000000-0000-4000-8000-000000000002", "rule": other_rule}
            ],
        )
        for n in range(seq + 2, seq + 15):
            await f._run(g, n)
            if (await query(other_title)).get("suggestions"):
                break
        both = await query()
        assert both["latest_review"] == "per_outcome"
        assert {row["outcome"] for row in both["suggestions"]} == {title, other_title}
        for name, identifier in ((title, goal), (other_title, other_id)):
            only = (await query(name))["suggestions"]
            assert (
                len(only) == 1
                and only[0]["outcome"] == name
                and identifier in only[0]["outcome_path"]
            )
        assert not await f._inbox(c)
    async with authorization_scope(ws, authority_mutation=True):
        await agent.connect(await Entry.get(held), edge=EXCLUDED_FROM)
    assert not (await query()).get("suggestions")
    assert not (await field()).get("proposal")
