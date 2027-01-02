from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agentive.services import profile_grants as grants
from app.agentive.services import profile_tools as tools
from app.api.errors import InsufficientPermissionsError
from app.services.profile_operation_runtime import ProfileInvocation

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("change", ["none", "channel", "grant"])
async def test_channel_checked_after_all_apps(monkeypatch, change):
    calls = []
    a, b = object(), object()

    async def decisions(items):
        app = items[0].app
        calls.append(app)
        return (a if app == "a" else object() if change == "grant" else b,)

    async def admitted():
        calls.append("admission")
        return change != "channel"

    monkeypatch.setattr(tools, "catalogue_grants", decisions)
    bindings = {
        name: (ProfileInvocation("ws", "p", 1, name, "read"), grant, {})
        for name, grant in [("a", a), ("b", b)]
    }
    if change == "none":
        await tools._verify_catalogue(bindings, admitted)
        assert calls == ["a", "b", "admission"]
    else:
        with pytest.raises(InsufficientPermissionsError):
            await tools._verify_catalogue(bindings, admitted)
        assert calls[:2] == ["a", "b"]


@pytest.mark.parametrize("change", ["revision", "issuer"])
async def test_discovery_rejects_changed_publication_before_load(monkeypatch, change):
    initial = {"issuer": "owner"}
    cfg = SimpleNamespace(
        revision=2 if change == "revision" else 1,
        profile_operation_grants={
            "p": {
                "apps": {
                    "a": {"issuer": "different" if change == "issuer" else "owner"}
                }
            }
        },
    )
    monkeypatch.setattr(grants, "_enabled", lambda ws: True)
    monkeypatch.setattr(
        grants.profile_management, "record", AsyncMock(return_value=cfg)
    )
    load = AsyncMock()
    monkeypatch.setattr(grants, "_load", load)
    with pytest.raises(InsufficientPermissionsError):
        await grants._checked_app(
            "ws", "p", "a", selections=(), serving=True, discovery=(1, initial)
        )
    load.assert_not_awaited()
