"""Two directions of source invalidation in signed, local-only discovery."""

import os
from contextlib import asynccontextmanager

from app.models.edges import EXCLUDED_FROM
from app.models.nodes import Entry
from app.services import chat_threads
from app.services.authorization_scope import authorization_scope
from app.services.hooks.install_hook import rehydrate_all_installed_bundles
from app.services.permissions import get_user_node
from tests import test_workspace_observer as f


async def verify(
    c,
    g,
    thread,
    url,
    path,
    headers,
    anchor,
    item,
    story,
    expected,
    seen,
    browser,
    monkeypatch,
    publish,
):
    """Use fresh reads for the Field and an old Chat message, including during denial."""
    index = 0 if story == "guyana" else 1
    target = (anchor, item)[index]
    source = "original" if index == 0 else "arrival"

    async def withheld():
        field = await c.get(url)
        assert field.status_code == 200
        assert not field.json().get("proposal") and not field.json().get("others")
        assert target not in field.text
        assert all(title not in field.text for title, _ in expected)
        assert (await c.get(path, headers=headers)).json() == {"notice": None}

    async def quiet():
        (msg,) = await chat_threads.list_messages(thread)
        assert msg.role == "app" and not msg.parts and msg.id in path
        assert not await f._inbox(c)

    async with screen(browser, g, thread, monkeypatch, story) as step:
        await step("chat")
        actor = await get_user_node(g.actor)
        async with authorization_scope(g.workspace, authority_mutation=True):
            await actor.connect(await Entry.get(target), edge=EXCLUDED_FROM)
        await step("revoked")
        await withheld()
        await f._run(g, 4)
        await restart(g, 5)
        await withheld()
        assert len(seen) == 2
        await quiet()
        print("LIFE", story, source, "excluded and rehydrated", flush=True)
        await restore(actor, g, target)
        await f._run(g, 6)
        restored = (await c.get(url)).json()
        assert restored.get("proposal"), restored.get("discovery")
        assert (await c.get(path, headers=headers)).json()["notice"]
        await quiet()
        assert len(seen) == 2
        print("LIFE", story, source, "same-revision restoration", flush=True)
        await step("restored")
        title, body = expected[index]
        expected[index] = (title, body + " Please confirm the details first.")
        await f.request(c, "PUT", "entries/" + target, body=expected[index][1])
        await step("edited")
        await withheld()
        await f._run(g, 7)
        revised = (await c.get(url)).json()["proposal"]
        assert revised and "conversation" not in revised
        assert (await c.get(path, headers=headers)).json() == {"notice": None}
        assert len(seen) == 4
        before = len(seen)
        await f._run(g, 8)
        await quiet()
        await step("rechecked")
        assert (await c.delete("/api/entries/" + target)).is_success
        await step("deleted")
        await withheld()
        await f._run(g, 9)
        await restart(g, 10)
        await withheld()
        assert len(seen) == before
        await quiet()
        print("LIFE", story, source, "edit, delete and replay", flush=True)

    # A distinct new Entry arrives. Access goes away during the first inference
    # and returns before the next sweep. No old proposal may authorize this pair.
    expected[index] = (title, body)
    replacement = await publish(index, first=index == 0)
    await interrupted(
        c, g, thread, actor, replacement, seen, url, path, headers, monkeypatch
    )


async def restore(actor, g, target):
    """Remove only the exclusion created by this isolated test."""
    async with authorization_scope(g.workspace, authority_mutation=True):
        edges = await (await actor.get_context()).find_edges_between(
            actor.id, target, edge_class=EXCLUDED_FROM
        )
        assert len(edges) == 1
        await edges[0].delete()


async def interrupted(
    c, g, thread, actor, replacement, seen, url, path, headers, monkeypatch
):
    """Current-read fencing must withhold stale inference without wedging this input."""
    from types import SimpleNamespace

    from app.modules.synergy_discovery import CheckedAudit, Output
    from app.services import synergy_discovery as d
    from app.services import synergy_vocabulary as v

    offline = v._complete
    start = len(seen)
    stamp = d.time.time()
    monkeypatch.setattr(d, "time", SimpleNamespace(time=lambda: stamp))

    async def interrupt(prompt, data, schema, limit):
        output = await offline(prompt, data, schema, limit)
        if len(seen) == start + 1:
            async with authorization_scope(g.workspace, authority_mutation=True):
                await actor.connect(await Entry.get(replacement), edge=EXCLUDED_FROM)
        return output

    monkeypatch.setattr(v, "_complete", interrupt)
    await f._run(g, 11)
    assert seen[start:] == [Output]
    assert not (await c.get(url)).json()["proposal"]
    assert len(await chat_threads.list_messages(thread)) == 1
    assert (await c.get(path, headers=headers)).json() == {"notice": None}
    await restore(actor, g, replacement)
    stamp += 119
    await f._run(g, 12)
    assert seen[start:] == [Output]
    assert not (await c.get(url)).json()["proposal"]
    stamp += 2
    await f._run(g, 13)
    assert seen[start:] == [Output, Output, CheckedAudit]
    assert replacement in str((await c.get(url)).json()["proposal"])
    await f._run(g, 14)
    assert seen[start:] == [Output, Output, CheckedAudit]
    assert (await c.get(path, headers=headers)).json() == {"notice": None}
    messages = await chat_threads.list_messages(thread)
    assert len(messages) == 2 and all(m.role == "app" and not m.parts for m in messages)
    (new_id,) = [m.id for m in messages if m.id not in path]
    fresh_path = path.rsplit("/", 1)[0] + "/" + new_id
    assert (await c.get(fresh_path, headers=headers)).json()["notice"]
    assert not await f._inbox(c)
    print(
        "LIFE mid-review revocation withheld, bounded recovery after regrant, one new pair",
        flush=True,
    )


@asynccontextmanager
async def screen(browser, g, thread, monkeypatch, story):
    """Synchronize real screen assertions and backend changes without wall-clock sleeps."""
    if not os.getenv("OPTIONAL_SYNERGY_CHROMIUM"):

        async def skip(_):
            return

        yield skip
        return
    async with browser(
        g.workspace, thread.id, monkeypatch, "watch-life-" + story
    ) as child:

        async def step(name):
            if name != "chat":
                child.stdin.write(b"true\n")
                await child.stdin.drain()
            actual = (await child.stdout.readline()).strip()
            assert actual == name.encode(), (name, actual)
            print("LIFE browser", story, name, flush=True)

        yield step
        child.stdin.write(b"true\n")
        await child.stdin.drain()
        assert await child.wait() == 0


async def restart(g, seq):
    """Enqueue normally and use a fresh interpreter, signed install and PG state only."""
    import asyncio
    import sys

    from jvspatial.core.context import get_default_context

    from app.services.synergy_discovery import DiscoveryRun

    assert (
        os.getenv("TEST_LOCAL_ONLY") == "1"
        and os.getenv("INTEGRAL_TEST_DB") == "postgres"
    )
    query = {"context.workspace": g.workspace}

    async def attempts():
        return {row.id: row.attempts for row in await DiscoveryRun.find(query)}

    before = await attempts()
    job = await f._due(g, seq)
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "tests.fixtures.synergy_lifecycle",
        stdout=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(proc.wait(), timeout=60)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    assert proc.returncode == 0, f"Replay process exited {proc.returncode}"
    await get_default_context().clear_cache()
    assert [row.job for row in await f._pages(g)].count(job) == 1
    assert await attempts() == before
    print(
        "LIFE fresh interpreter replayed one worker pass without inference", flush=True
    )


async def restarted_worker():
    """Only safe in the dedicated, disposable test database with inference forbidden."""
    from pathlib import Path
    from urllib.parse import unquote, urlsplit

    from jvspatial.core.context import GraphContext, set_default_context
    from jvspatial.db import get_database_manager
    from jvspatial.db.factory import create_database

    from app.services import synergy_vocabulary as v
    from tests import conftest

    assert os.environ.get("TEST_LOCAL_ONLY") == "1"
    assert os.environ.get("INTEGRAL_TEST_DB") == "postgres"
    dsn = urlsplit(conftest._PG_TEST_DSN)
    assert not dsn.query and not dsn.fragment
    if dsn.hostname not in {"127.0.0.1", "localhost", "::1"}:
        # A disposable PostgreSQL cluster may have TCP completely disabled.
        # Preserve path case, reject other hosts and require a private local socket.
        folder = Path(unquote(dsn.netloc.rsplit("@", 1)[-1].split(":", 1)[0]))
        assert folder.is_absolute() and folder.resolve(strict=True) == folder
        assert folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077
        socket = folder / f".s.PGSQL.{dsn.port or 5432}"
        assert socket.is_socket() and socket.stat().st_uid == os.getuid()
    calls = 0

    async def forbidden(prompt, data, schema, limit):
        nonlocal calls
        calls += 1
        raise AssertionError("Replay attempted inference")

    v._complete = forbidden
    db = create_database(db_type="postgres")
    get_database_manager().set_prime_database(db)
    set_default_context(GraphContext(database=db))
    logs = await conftest._install_postgres_test_log_db()
    try:
        await rehydrate_all_installed_bundles()
        await f._worker()
        assert calls == 0, "An idle replay attempted inference"
    finally:
        await logs.close()
        await db.close()


if __name__ == "__main__":
    import asyncio

    asyncio.run(restarted_worker())
