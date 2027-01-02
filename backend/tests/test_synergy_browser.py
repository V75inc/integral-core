"""Browser replay with real Core auth and synthetic PostgreSQL. No external traffic."""

import asyncio
import json
import os
import secrets
import socket
import subprocess
from pathlib import Path

import pytest
import uvicorn

from app.agentive.services import app_schedules, work_lifecycle, work_worker
from app.models.edges import EXCLUDED_FROM
from app.models.nodes import Entry
from app.services import synergy_observer as p
from app.services import workspace_features as features
from app.services.authorization_scope import authorization_scope
from tests import conftest
from tests import test_workspace_feature as fixture
from tests import test_workspace_observer as f
from tests.workspace_observer import effect_barriers  # noqa: F401

pytestmark = pytest.mark.skipif(
    not os.getenv("RUN"), reason="Explicit isolated browser gate only"
)


def port():
    """Reserve a loopback location for the disposable harness."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.asyncio
@pytest.mark.usefixtures("effect_barriers")
async def test_browser(authenticated_client, test_user, monkeypatch):
    """Run actual native workspace navigation in an isolated browser."""
    run = Path(os.environ["RUN"])
    units = int(os.getenv("SYNERGY_PROOF_UNITS", "3"))
    assert units in (3, 4)
    c = authenticated_client
    password = secrets.token_urlsafe(18)
    email = "reader@example.com"
    _, reader = await conftest._bootstrap_test_user_fast(
        email=email, password=password, name="Morgan Reader"
    )
    module, goal = await fixture.provision(c, test_user, reader)
    chat = os.environ.get("SYNERGY_PROOF_CHAT") == "1"
    if chat:
        from app.services import chat_threads
        from tests.test_native_notice import bind

        thread = await bind(module, run)
    g = module.template
    features.register(g.workspace, "synergy", module)
    stop = asyncio.Event()
    wp, fp = port(), port()
    from app.config import settings

    monkeypatch.setattr(settings, "FRONTEND_ORIGIN", f"http://127.0.0.1:{fp}")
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
    webtask = asyncio.create_task(web.serve())
    venv = {k: os.environ[k] for k in ("PATH", "HOME")}
    venv["INTEGRAL_DEV_API_PROXY_TARGET"] = f"http://127.0.0.1:{wp}"
    venv["VITE_WORKSPACE_SYNERGY"] = "1"
    log = (run / "vite.log").open("w")
    vite = subprocess.Popen(
        [
            "node",
            "node_modules/vite/bin/vite.js",
            "--host",
            "127.0.0.1",
            "--port",
            str(fp),
            "--strictPort",
        ],
        cwd="../frontend",
        env=venv,
        stdout=log,
        stderr=log,
    )
    tasks = []
    child = None
    try:
        for _ in range(160):
            if web.started and vite.poll() is None:
                try:
                    _, w = await asyncio.open_connection("127.0.0.1", fp)
                    w.close()
                    break
                except OSError:
                    pass
            await asyncio.sleep(0.15)
        else:
            raise RuntimeError("Local host failed")
        child = await asyncio.create_subprocess_exec(
            "python3",
            str(Path("tests/workspace_browser.py").resolve()),
            env=venv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )

        def send(data):
            child.stdin.write((json.dumps(data) + "\n").encode())

        send(
            {
                "browser": os.getenv("CHROMIUM_BIN") or None,
                "url": f"http://127.0.0.1:{fp}",
                "workspace": g.workspace,
                "folder": str(run),
                "units": units,
                "thread": thread.id if chat else None,
                "owner": [
                    conftest._DEFAULT_TEST_EMAIL,
                    conftest._DEFAULT_TEST_PASSWORD,
                ],
                "member": [email, password],
            }
        )
        async with asyncio.timeout(260):
            while command := await child.stdout.readline():
                cmd = command.decode().strip()
                print("Browser", cmd[:138], flush=True)
                if cmd == "enabled":
                    assert module.bound and not await f.jobs(g)
                    b = await fixture.supply(c, module, goal, units=units)
                    worker = asyncio.create_task(
                        work_worker.worker_loop(
                            worker_id="proof",
                            lease_seconds=60,
                            stop_event=stop,
                            kinds=work_worker.APP_JOB_KINDS,
                        )
                    )
                    clock = asyncio.create_task(work_lifecycle._app_schedule_loop())
                    tasks.extend([worker, clock])
                    await f.wait_for_pass(g, 1)
                    assert len(await f.receipts(g)) == 1 and len(
                        await f._inbox(c)
                    ) == int(not chat)
                    if chat:
                        (msg,) = await chat_threads.list_messages(thread)
                        assert (
                            msg.role == "app"
                            and not msg.parts
                            and not msg.provider_metadata
                        )
                    receipt = (await p.ReviewReceipt.find({}))[0]
                    assert (
                        receipt.route == p.ROUTE
                        and receipt.actor == g.actor
                        and receipt.state == "flag"
                    )
                    print(
                        f"worker: loan of {units}, one receipt",
                        receipt.route,
                        flush=True,
                    )
                    send(msg.id if chat else "ready")
                if cmd == "restart":
                    clock.cancel()
                    stop.set()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    await module.restore()
                    await f._run(g, 2)
                    if chat:
                        assert [
                            r.id for r in await chat_threads.list_messages(thread)
                        ] == [msg.id]
                    assert len(await f.receipts(g)) == 1 and len(
                        await f._inbox(c)
                    ) == int(not chat)
                    if chat:
                        (msg,) = await chat_threads.list_messages(thread)
                        assert (
                            msg.role == "app"
                            and not msg.parts
                            and not msg.provider_metadata
                        )
                    send("ok")
                if cmd == "revoke":
                    async with authorization_scope(
                        g.workspace, authority_mutation=True
                    ):
                        await reader.connect(await Entry.get(b), edge=EXCLUDED_FROM)
                    send("ok")
                if cmd == "correct":
                    await f.request(
                        c,
                        "PUT",
                        "entries/" + b,
                        custom_fields={
                            "dispatch": "D7",
                            "equipment_available": "barcode reader",
                            "units": 1,
                        },
                    )
                    send("ok")
                if cmd == "run":
                    await f._run(g, 3)
                    if chat:
                        assert [
                            r.id for r in await chat_threads.list_messages(thread)
                        ] == [msg.id] and not await f._inbox(c)
                    send("ok")
                if cmd == "arm":
                    p._ready, p._release = asyncio.Event(), asyncio.Event()
                    await f._due(g, 4)
                    active = asyncio.create_task(f._worker())
                    tasks.append(active)
                    await asyncio.wait_for(p._ready.wait(), 12)
                    send("ok")
                if cmd == "off":
                    p._release.set()
                    await active
                    assert len(await f._pages(g)) == 3
                    assert (
                        not module.bound
                        and await app_schedules.enqueue_due_app_schedules() == 0
                    )
                    send("ok")
            assert await child.wait() == 0
    finally:
        if p._release:
            p._release.set()
        p._ready = p._release = None
        if child and child.returncode is None:
            child.kill()
            await child.wait()
        stop.set()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        features.detach(g.workspace, "synergy")
        web.should_exit = True
        vite.terminate()
        await asyncio.wait_for(webtask, 8)
        await asyncio.to_thread(vite.wait, timeout=6)
        log.close()
