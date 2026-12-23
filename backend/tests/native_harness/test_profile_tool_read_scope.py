"""Short-lived pool reuse must not authorize a later profile check."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agentive.services import profile_tools as tools
from app.api.errors import InsufficientPermissionsError

pytestmark = [pytest.mark.asyncio, pytest.mark.unit]


class Store:
    pass


@pytest.fixture
def check_scope(monkeypatch):
    db = Store()
    events = []

    @asynccontextmanager
    async def transaction(database):
        assert database is db
        events.append("open")
        try:
            yield database
        finally:
            events.append("release")

    ctx = SimpleNamespace(database=db)
    monkeypatch.setattr(tools, "get_default_context", lambda: ctx)
    monkeypatch.setattr(tools, "PostgresDB", Store)
    monkeypatch.setattr(tools, "postgres_graph_transaction", transaction)
    return ctx, events


async def test_each_read_rechecks_and_releases_even_on_revocation(
    monkeypatch, check_scope
):
    _, events = check_scope
    operation = object()

    async def read(invocation):
        assert invocation is operation
        assert events[-1] == "open"
        events.append("read")
        if events.count("read") == 2:
            raise InsufficientPermissionsError("Revoked")
        return "authorized"

    monkeypatch.setattr(tools, "current_profile_grant", read)
    assert await tools._read_tool_grant(operation) == "authorized"
    with pytest.raises(InsufficientPermissionsError):
        await tools._read_tool_grant(operation)
    assert events == ["open", "read", "release"] * 2


async def test_existing_handle_and_decorated_stores_are_left_in_place(
    monkeypatch, check_scope
):
    ctx, events = check_scope

    class DecoratedStore(Store):
        pass

    read = AsyncMock(return_value="current")
    monkeypatch.setattr(tools, "current_profile_grant", read)
    for handle in (SimpleNamespace(inner=ctx.database), DecoratedStore()):
        ctx.database = handle
        assert await tools._read_tool_grant("invocation") == "current"
        assert ctx.database is handle
    assert read.await_count == 2
    assert events == []


async def test_result_is_rechecked_after_completion_outside_read_scope(
    monkeypatch, check_scope
):
    _, events = check_scope
    grant = object()
    bindings = {"tool": ("invocation", grant, {})}
    monkeypatch.setattr(
        tools, "load_profile_operations", AsyncMock(return_value=(bindings, "skill"))
    )
    monkeypatch.setattr(tools, "build_profile_operation_tools", lambda *a, **kw: [])
    monkeypatch.setattr(
        tools, "current_profile_grant", AsyncMock(return_value=object())
    )

    async def admitted():
        assert events.count("open") == events.count("release")
        return True

    async def complete(prompt):
        assert not events
        events.append("model")
        return "withhold"

    requester = tools.Requester("workspace", "profile", 1, "web_chat", "user", "host")
    prompt = SimpleNamespace(persona="persona", history=[], visitor_text="hello")
    with pytest.raises(InsufficientPermissionsError):
        await tools.profile_reply(requester, prompt, admitted, complete)
    assert events == ["model", "open", "release"]
