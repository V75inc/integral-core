"""Exercise signed Library loading and native installation, not a patched trust result."""

import os
from contextlib import asynccontextmanager

import pytest
import yaml
from nacl.encoding import Base64Encoder
from nacl.signing import SigningKey

from app.agentive.services.app_schedules import enqueue_due_app_schedules
from app.services import workspace_feature_lifecycle as feature
from app.services.app_lifecycle import install_app
from app.services.hooks.install_hook import rehydrate_all_installed_bundles
from app.services.operational_model_loader import (
    load_library_operational_models_with_issues,
)
from app.services.operational_model_signature import compute_bundle_payload
from tests.fixtures.library_models import publish_library_spec

pytestmark = [pytest.mark.postgres, pytest.mark.contract, pytest.mark.asyncio]


async def test_signed_optional_app_install_discovery_does_not_create_activation(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    """Confirm a valid signature alone cannot enable the observer."""
    slug = "synthetic-synergy-observer"
    bundle = tmp_path / slug
    bundle.mkdir()
    manifest = {
        "integral_operational_model_version": 3,
        "scope": "app",
        "package": {
            "slug": slug,
            "name": "Synthetic Synergy",
            "version": "1.0.0",
            "class": "community_app",
            "trust_tier": "trusted",
        },
        "app": {"workspace_features": [{"provider_key": "synergy"}], "tracks": []},
    }
    (bundle / "operational-model.yaml").write_text(yaml.safe_dump(manifest))
    signer = SigningKey.generate()
    (bundle / "signature.bin").write_bytes(
        signer.sign(compute_bundle_payload(bundle)).signature
    )
    monkeypatch.setenv(
        "INTEGRAL_OPERATIONAL_MODEL_PUBKEY",
        signer.verify_key.encode(encoder=Base64Encoder).decode(),
    )
    monkeypatch.setenv("INTEGRAL_PACKAGE_PATHS", str(tmp_path))
    monkeypatch.setenv("INTEGRAL_CORE_ONLY", "0")
    specs, issues = load_library_operational_models_with_issues(
        package_paths=[tmp_path], core_only=False, verify_signatures=True
    )
    assert not issues, issues
    signed = next(spec for spec in specs if spec.slug == slug)
    assert signed.signature_verified is True
    assert signed.signature_reason == "valid"
    library = await publish_library_spec(signed)
    reviewed = frozenset({feature.ReviewedProvider(slug, "synergy")})
    live = feature.Lifecycle(reviewed)
    monkeypatch.setattr(feature, "lifecycle", live)

    response = await authenticated_client.post(
        "/api/workspaces", json={"name": "Fresh Core"}
    )
    assert response.status_code in (200, 201), response.text
    ws = response.json()["workspace"]["id"]
    installed = await install_app(
        workspace_id=ws,
        library_cp_id=library.id,
        actor_id=test_user.id,
        include_seed_data=False,
    )
    assert installed["status"] == "active"
    app = installed["app_id"]
    candidate = await live.setup(ws, app, "synergy")
    assert candidate is not None
    assert candidate.library == library.id
    assert candidate.artifact == signed.bundle_fingerprint

    new_process = feature.Lifecycle(reviewed)
    monkeypatch.setattr(feature, "lifecycle", new_process)
    await rehydrate_all_installed_bundles()
    assert await new_process.setup(ws, app, "synergy") == candidate
    route = f"/api/workspaces/{ws}/features/synergy"
    assert (await authenticated_client.get(route)).status_code == 404
    assert (
        await authenticated_client.put(route, json={"policy": {"enabled": True}})
    ).status_code == 404
    assert await enqueue_due_app_schedules() == 0

    rotated = SigningKey.generate()
    monkeypatch.setenv(
        "INTEGRAL_OPERATIONAL_MODEL_PUBKEY",
        rotated.verify_key.encode(encoder=Base64Encoder).decode(),
    )
    assert await new_process.setup(ws, app, "synergy") is None


@pytest.mark.parametrize(
    "purpose",
    [
        "operations.v1",
        "workshop.v1",
        "resources.v1",
        "public-terms",
        "guyana",
        "network.v1",
        "archives.v1",
        "discover-guyana",
        "discover-archive",
        "watch-life-archive",
        "watch-life-guyana",
        "watch-archive",
        "watch-guyana",
        "watch-memory",
        "watch-delayed-archive",
        "watch-delayed-guyana",
        "watch-goals",
    ],
)
async def test_real_optional_provider_chat_with_explicit_review(
    authenticated_client,
    test_user,
    second_user,
    second_user_client,
    tmp_path,
    monkeypatch,
    purpose,
):
    """Exercise signed discovery, consent, scope and delivery via real endpoints."""
    import json

    from app.services import chat_threads, native_app_notices, synergy_observer
    from app.services import synergy_vocabulary as vocab
    from app.services.synergy_provider import PROVIDER
    from tests import test_workspace_feature as fixture
    from tests import test_workspace_observer as f
    from tests.fixtures import synergy_configured
    from tests.test_native_notice import enable
    from tests.test_synergy_insights import attach

    discovery = (
        purpose.removeprefix("discover-") if purpose.startswith("discover-") else None
    )
    watching = purpose.startswith("watch-")
    lifecycle = purpose.startswith("watch-life-")
    delayed = purpose.startswith("watch-delayed-")
    memory = purpose == "watch-memory"
    goals = purpose == "watch-goals"
    if watching:
        discovery = (
            "guyana"
            if memory or goals
            else purpose.removeprefix("watch-")
            .removeprefix("life-")
            .removeprefix("delayed-")
        )
    if discovery:
        purpose = "discover.v1"
    configured = purpose if purpose in {"network.v1", "archives.v1"} else None
    guyana = purpose in {"guyana", "network.v1"}
    if purpose == "guyana":
        purpose = "resources.v1"
    catalog = purpose == "public-terms"
    calls = []
    use_live = os.getenv("SYNERGY_LIVE_SYNTHETIC") == "deepseek-public-terms"
    if catalog:
        purpose = "operations.v1"
        labels = {
            "barcode scanner": "barcode reader",
            "barcode reader stand": "barcode reader",
        }
        monkeypatch.setenv("INTEGRAL_SYNERGY_PUBLIC_TERMS", json.dumps(labels))
        real = vocab.classify

        async def classify(offered, requested):
            assert (offered, requested) in labels.items()
            assert offered not in calls and len(calls) < 2
            calls.append(offered)
            if use_live:
                return await real(offered, requested)
            return "equivalent" if offered == "barcode scanner" else "accessory"

        monkeypatch.setattr(vocab, "classify", classify)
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
    fixture_m, goal = await fixture.provision(
        c, test_user, second_user, installation=(ws, app, slug), purpose=purpose
    )
    g = fixture_m.template
    extra = []
    if discovery:
        if watching:
            from tests.fixtures import synergy_stream as stories
        else:
            from tests.fixtures import synergy_discovery as stories
        g, publish_new = await stories.prepare(
            c, fixture_m, goal, discovery, monkeypatch
        )
    elif guyana:
        from tests.fixtures.synergy_guyana import prepare

        g, publish_new = await prepare(c, fixture_m, goal)
    elif configured:
        g, publish_new = await synergy_configured.prepare(c, fixture_m, goal)
    elif purpose != "operations.v1":
        from app.models.edges import COLLABORATES_ON, IS_MEMBER_OF
        from app.models.nodes import Track
        from app.models.nodes import Workspace as WorkspaceNode

        await second_user.connect(
            await WorkspaceNode.get(ws), edge=IS_MEMBER_OF, role="member"
        )
        for track_id in (g.needs, g.offers):
            await second_user.connect(
                await Track.get(track_id), edge=COLLABORATES_ON, role="viewer"
            )
        other = await f.seed(c, g, need=True, units=1)
        await attach(other, goal)
        extra.append(other)
        unapproved = await f.seed(c, g, need=True, units=2)
        await attach(unapproved, goal)
    thread = await chat_threads.create_thread(
        user_id=g.principal,
        workspace_id=ws,
        provider_id="integral_native",
        title="Dispatch review",
        agent_profile_key="staff",
    )
    root = tmp_path / "approved"
    scope_bundle = root / app
    scope_bundle.mkdir(parents=True)
    scope = {
        "workspace": ws,
        "app": app,
        "owner": g.principal,
        "actor": g.actor,
        "actor_revision": g.profile_version,
        "definition": identity.definition,
        "artifact": identity.artifact,
        "needs": g.needs,
        "offers": g.offers,
        "need_type": g.need_type,
        "offer_type": g.offer_type,
        "objective": goal,
        "objective_revision": g.objective_revision,
        "anchor": fixture_m.anchor,
        "chat_thread": thread.id,
        "chat_title": thread.title,
        "inbox": True,
        "expires": g.expires,
    }
    if discovery:
        scope.pop("anchor")
        scope.update(purpose=g.purpose, discovery=g.discovery.model_dump(mode="json"))
    if guyana:
        scope.update(
            purpose=purpose,
            linked_requests=True,
            private_operations=["reserve", "flag"],
        )
    if configured:
        scope.update(
            purpose=g.purpose,
            relation=synergy_configured.profile(configured),
            linked_requests=True,
        )
    if catalog:
        scope.update(public_alias_review=vocab.MODEL, aliases=labels)
    if extra:
        scope.update(
            purpose=purpose,
            additional_requests=extra,
            private_operations=["reserve" if purpose == "workshop.v1" else "flag"],
            aliases={"HTML tutor": "HTML mentor"} if purpose == "workshop.v1" else {},
        )
    notice = {
        "operation": "deliver_proposal_notice_v1",
        "workspace": ws,
        "app": app,
        "slug": slug,
        "profile": "staff",
        "principal": g.actor,
        "version": g.profile_version,
        "recipient": g.principal,
        "purpose": g.purpose,
        "source_tracks": [g.needs, g.offers],
        "objective": goal,
        "objective_revision": g.objective_revision,
        "retain_existence": True,
        "thread": thread.id,
        "title": thread.title,
        "expires": g.expires,
    }
    for file, content in (("scope.json", scope), ("notice.json", notice)):
        (scope_bundle / file).write_text(json.dumps(content))
    scope_signer = SigningKey.generate()
    signature = scope_bundle / "signature.bin"
    sig = scope_signer.sign(compute_bundle_payload(scope_bundle)).signature
    signature.write_bytes(sig)
    monkeypatch.setenv("INTEGRAL_SYNERGY_SCOPE_DIR", str(root))
    monkeypatch.setenv(
        "INTEGRAL_SYNERGY_SCOPE_PUBKEY",
        scope_signer.verify_key.encode(encoder=Base64Encoder).decode(),
    )
    if watching:
        from app.services.synergy_discovery import SOURCE_ENV

        monkeypatch.setenv(
            SOURCE_ENV, json.dumps([compute_bundle_payload(scope_bundle).hex()])
        )
    try:
        await rehydrate_all_installed_bundles()
        from app.models.nodes import App, EntryType, Track
        from app.services.hooks.registry import ToolContext
        from app.services.permissions import can_view_track
        from app.services.resource_location import locate_resource
        from app.services.synergy_provider import factory, read_scope

        assert await feature.lifecycle.setup(ws, app, "synergy") == identity
        assert read_scope(identity)
        for tid, typ in ((g.needs, g.need_type), (g.offers, g.offer_type)):
            t = await Track.get(tid)
            ty = await EntryType.get(typ)
            loc = await locate_resource("track", tid)
            assert t.visibility == "private" and loc and loc.track_id == tid, (
                t.visibility,
                loc,
            )
            assert ty.track_id == tid and not ty.is_template, (
                ty.track_id,
                ty.is_template,
            )
            assert await can_view_track(g.actor, tid)
        ctx = ToolContext(
            user_id=g.actor, workspace_id=ws, scope="app:" + g.app, read_only=True
        )
        if not discovery:
            assert await synergy_observer.read(g, ctx, fixture_m.anchor, "need")
        assert await synergy_observer.current_goal(g, ctx)
        from app.services.permissions import get_user_node

        assert (await App.get(app)).owner_user_id == (
            await get_user_node(g.principal)
        ).id
        for tid in (g.needs, g.offers):
            assert await can_view_track(g.principal, tid)
        authority = native_app_notices.Authority(
            scope_bundle,
            scope_signer.verify_key.encode(encoder=Base64Encoder).decode(),
            compute_bundle_payload(scope_bundle).hex(),
            thread.id,
            thread.title,
        )
        assert authority.valid(g)
        assert await factory(identity)
        assert (await c.get(url)).json() == {"enabled": False}
        assert await enqueue_due_app_schedules() == 0
        from app.services.workspace_insights import reviewed_shared_context

        with pytest.raises(PermissionError, match="No admitted"):
            await reviewed_shared_context(
                {"request": fixture_m.anchor, "offer": goal, "objective": goal}, ctx
            )
        if goals:
            from tests.fixtures.synergy_goals import check_goals

            return await check_goals(
                c,
                second_user_client,
                g,
                thread,
                url,
                publish_new,
                monkeypatch,
                _browser,
            )
        if delayed:
            from tests.fixtures.synergy_delayed import verify

            return await verify(
                c,
                second_user_client,
                g,
                thread,
                url,
                publish_new,
                monkeypatch,
                fixture_m.anchor,
                discovery,
            )
        if memory:
            from tests.fixtures.synergy_memory import verify

            return await verify(c, g, thread, url, publish_new, monkeypatch)
        if discovery:
            await stories.check(
                c,
                second_user_client,
                g,
                thread,
                url,
                publish_new,
                discovery,
                monkeypatch,
                os.getenv("SYNERGY_LIVE_SYNTHETIC")
                == ("watch-deepseek" if watching else "purpose-deepseek"),
                **({"exercise": (fixture_m.anchor, _browser)} if lifecycle else {}),
            )
            return
        if guyana:
            from tests.fixtures.synergy_guyana import check

            await check(c, second_user_client, g, thread, url, publish_new)
            return
        if configured:
            await synergy_configured.check(
                c, second_user_client, g, thread, url, publish_new
            )
            return
        if extra:
            await check_actions(
                c, second_user_client, fixture_m, goal, thread, unapproved, monkeypatch
            )
            return

        async def publish():
            if not catalog:
                return await fixture.supply(c, fixture_m, goal)
            assert not calls
            bad = await f.seed(c, g, resource="barcode reader stand")
            await attach(bad, goal)
            good = await f.seed(c, g, resource="barcode scanner")
            await attach(good, goal)
            return good

        if os.getenv("OPTIONAL_SYNERGY_CHROMIUM"):
            async with _browser(
                ws, thread.id, monkeypatch, "public-terms" if catalog else purpose
            ) as browser:
                assert (await browser.stdout.readline()).strip() == b"enabled"
                assert (await c.get(url + "?edit=true")).json()["running"]
                b = await publish()
                await f._run(g, 1)
                browser.stdin.write(b"true\n")
                await browser.stdin.drain()
                assert (await browser.stdout.readline()).strip() == b"verified"
                assert await browser.wait() == 0
        else:
            config = await enable(c, g)
            assert config["running"]
            b = await publish()
            await f._run(g, 1)
        if catalog:
            assert set(calls) == set(labels)
            reviews = await vocab.VocabularyReceipt.find({})
            assert len(reviews) == 2
            assert sorted(x.state for x in reviews) == ["accessory", "equivalent"]
            assert all(x.model == vocab.MODEL and x.actor == g.actor for x in reviews)
            projected = (await c.get(url)).json()["proposal"]
            assert "DeepSeek suggested" in projected["why"]
            assert "barcode scanner" in projected["why"]
            assert "stand" not in projected["why"]
            assert len(await f.receipts(g)) == 1
        (msg,) = await chat_threads.list_messages(thread)
        assert msg.role == "app" and not msg.parts and not await f._inbox(c)
        details = await c.get(
            f"/api/chat/threads/{thread.id}/app-notices/{msg.id}",
            headers={"X-Integral-Scope": f"ws:{ws}"},
        )
        assert details.status_code == 200, details.text
        assert details.json()["notice"]["link"] == synergy_observer.entry_path(
            b, g.offers
        )
        await rehydrate_all_installed_bundles()
        await f._run(g, 2)
        assert len(
            await chat_threads.list_messages(thread)
        ) == 1 and not await f._inbox(c)
        if catalog:
            assert len(calls) == 2
            assert len(await f.receipts(g)) == 1
            monkeypatch.delenv("INTEGRAL_SYNERGY_PUBLIC_TERMS")
            assert not (await c.get(url)).json().get("proposal")
            monkeypatch.setenv("INTEGRAL_SYNERGY_PUBLIC_TERMS", json.dumps(labels))
            assert (await c.get(url)).json()["proposal"]
        pending_offer = await f.seed(c, g, units=4)
        await attach(pending_offer, goal)
        assert await synergy_observer.read(g, ctx, pending_offer, "offer")
        proposed = len(await f.receipts(g))
        await f._due(g, 3)
        await chat_threads.archive_thread(thread)
        await f._worker()
        assert len(await f.receipts(g)) == proposed
        await chat_threads.unarchive_thread(thread)
        from app.models.edges import EXCLUDED_FROM
        from app.models.nodes import Entry, User
        from app.services.authorization_scope import authorization_scope

        await f._due(g, 4)
        async with authorization_scope(ws, authority_mutation=True):
            await (await User.get(g.actor)).connect(
                await Entry.get(pending_offer), edge=EXCLUDED_FROM
            )
        await f._worker()
        assert len(await f.receipts(g)) == proposed
        assert len(await chat_threads.list_messages(thread)) == 1
        await f._due(g, 5)
        signature.unlink()
        await f._worker()
        assert (await c.get(url)).json() == {"enabled": False}
        if catalog:
            assert len(calls) == 2
            print(
                "PUBLIC TERMS",
                vocab.MODEL if use_live else "offline fixture",
                "scheduled Insights, 2 judgments, 1 proposal, 1 notice, no replay, scope removed",
            )
        assert len(await native_app_notices.AppNotice.find({})) == 1
        assert not await f._inbox(c)
    finally:
        feature.detach_host(ws, app)


@asynccontextmanager
async def _browser(ws, thread, monkeypatch, purpose="operations.v1"):
    import asyncio
    import json
    import socket

    import uvicorn

    from app.config import settings
    from tests import conftest

    def port():
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    wp, fp = port(), port()
    origin = f"http://127.0.0.1:{fp}"
    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", origin)
    web = uvicorn.Server(
        uvicorn.Config(
            conftest.get_app(),
            host="127.0.0.1",
            port=wp,
            log_level="warning",
            lifespan="off",
            access_log=False,
        )
    )
    run = asyncio.create_task(web.serve())
    env = {k: os.environ[k] for k in ("PATH", "HOME")}
    env["INTEGRAL_DEV_API_PROXY_TARGET"] = f"http://127.0.0.1:{wp}"
    with open("/tmp/synergy-optional-vite.log", "w") as log:
        vite = await asyncio.create_subprocess_exec(
            "node",
            "node_modules/vite/bin/vite.js",
            "--host",
            "127.0.0.1",
            "--port",
            str(fp),
            "--strictPort",
            cwd="../frontend",
            env=env,
            stdout=log,
            stderr=log,
        )
        browser = None
        try:
            async with asyncio.timeout(170):
                while True:
                    if vite.returncode is not None:
                        raise RuntimeError(
                            "Vite stopped; see /tmp/synergy-optional-vite.log"
                        )
                    if web.started:
                        try:
                            _, writer = await asyncio.open_connection("127.0.0.1", fp)
                            writer.close()
                            await writer.wait_closed()
                            break
                        except OSError:
                            pass
                    await asyncio.sleep(0.1)
                browser = await asyncio.create_subprocess_exec(
                    "python3",
                    "tests/optional_synergy_chromium.py",
                    env={k: os.environ[k] for k in ("PATH", "HOME")},
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                )
                browser.stdin.write(
                    (
                        json.dumps(
                            {
                                "url": origin,
                                "workspace": ws,
                                "purpose": purpose,
                                "thread": thread,
                                "chromium": os.environ["OPTIONAL_SYNERGY_CHROMIUM"],
                                "captures": os.getenv("OPTIONAL_SYNERGY_CAPTURES"),
                                "email": conftest._DEFAULT_TEST_EMAIL,
                                "password": conftest._DEFAULT_TEST_PASSWORD,
                            }
                        )
                        + "\n"
                    ).encode()
                )
                await browser.stdin.drain()
                yield browser
        finally:
            if browser is not None and browser.returncode is None:
                browser.kill()
                await browser.wait()
            if vite.returncode is None:
                vite.terminate()
                await vite.wait()
            web.should_exit = True
            await asyncio.wait_for(run, timeout=10)


async def check_actions(c, d, m, goal, thread, unapproved, monkeypatch):
    """Check signed authority, exact human decisions and two private requests."""
    import asyncio

    from app.services import chat_threads
    from app.services.synergy_decisions import ReviewDecision
    from tests import test_workspace_feature as fixture
    from tests import test_workspace_observer as f
    from tests.test_native_notice import enable
    from tests.test_synergy_insights import attach

    g = m.template
    route = fixture.route(g)
    workshop = g.purpose == "workshop.v1"
    op = "reserve" if workshop else "flag"
    before = (await c.get(route + "?edit=true")).json()
    assert before["operations"] == [op]
    assert before["policy"]["purpose"] == g.purpose
    invalid = dict(
        before["policy"],
        enabled=True,
        needs=True,
        offers=True,
        suggest=True,
        execute=True,
        dry_run=False,
        operation="flag" if workshop else "reserve",
    )
    assert (
        await c.put(route, json={"version": before["version"], "policy": invalid})
    ).status_code == 400
    await enable(
        c, g, operation=op, execute=True, dry_run=True, chat=False, inbox=False
    )
    wrong = await f.seed(
        c, g, resource="HTML learner" if workshop else "venue brochure"
    )
    await attach(wrong, goal)
    offer = await fixture.supply(c, m, goal)
    await f._run(g, 1)
    assert (await c.get(route)).json()["proposal"]["action"] == "preview"
    assert not await ReviewDecision.find({}) and not await chat_threads.list_messages(
        thread
    )
    browser_approved = workshop and bool(os.getenv("OPTIONAL_SYNERGY_CHROMIUM"))
    if browser_approved:
        async with _browser(g.workspace, thread.id, monkeypatch, g.purpose) as browser:
            assert (await browser.stdout.readline()).strip() == b"enabled"
            await f._run(g, 2)
            browser.stdin.write(b"true\n")
            await browser.stdin.drain()
            assert (await browser.stdout.readline()).strip() == b"verified"
            assert await browser.wait() == 0
    else:
        await enable(c, g, operation=op, execute=True, dry_run=False)
        await f._run(g, 2)
    assert len(await chat_threads.list_messages(thread)) == 2
    assert not await f._inbox(c)
    assert all(
        x.anchor_id != unapproved and x.related_id == offer for x in await f.receipts(g)
    )
    fields = (await c.get(route)).json()
    first = fields["proposal"]
    (second,) = fields["others"]
    assert first["requested"] == 2 and second["requested"] == 1
    expected = "approval_required" if workshop else "flag"
    assert first["action"] == ("held" if browser_approved else expected)
    assert second["action"] == expected
    other = (await d.get(route)).json()
    assert "reference" not in str(other) and thread.id not in str(other)
    assert other["proposal"]["action"] == "none"

    def command(item, choice):
        return {"reference": item["reference"], "decision": choice}

    choice = "hold" if workshop else "dismiss"
    assert (await d.put(route, json=command(first, choice))).status_code == 403
    assert (await c.put(route, json=command(first, "send"))).status_code == 400
    results = await asyncio.gather(
        *(c.put(route, json=command(first, choice)) for _ in range(2))
    )
    assert [r.status_code for r in results] == [200, 200]
    assert len(await ReviewDecision.find({})) == 1
    await rehydrate_all_installed_bundles()
    await f._run(g, 3)
    assert len(await chat_threads.list_messages(thread)) == 2
    assert (await c.get(route)).json()["proposal"]["action"] == (
        "held" if workshop else "dismissed"
    )
    if workshop:
        assert (await c.put(route, json=command(second, "hold"))).status_code == 409
        assert (await c.put(route, json=command(first, "release"))).json() == {
            "state": "released"
        }
        assert (await c.put(route, json=command(first, "hold"))).json() == {
            "state": "released"
        }
        assert (await c.put(route, json=command(second, "decline"))).json() == {
            "state": "declined"
        }
    await c.delete("/api/entries/" + offer)
    assert (await c.get(route)).json()["proposal"] is None
    assert (await c.put(route, json=command(first, choice))).status_code == 409
    await fixture.save(
        c, g, enabled=False, execute=False, dry_run=True, chat=False, inbox=False
    )
    assert (await c.put(route, json=command(first, choice))).status_code == 403
