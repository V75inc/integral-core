from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agentive.services import web_chat_metering_subscription as svc
from app.api.errors import InsufficientPermissionsError

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


@pytest.fixture
def binding(monkeypatch):
    app = SimpleNamespace(
        id="app",
        visibility="private",
        lifecycle_state="active",
        workspace_id="ws",
        source_operational_model_slug="agent-analytics",
        installed_from_library_id="lib",
        active_definition_id="signed-def",
        settings={"metering_enabled": True, "metering_profile_key": "tris"},
    )
    package = SimpleNamespace(
        library_package=True,
        metadata={"slug": "agent-analytics", "signature_verified": True},
    )
    ctx = SimpleNamespace(
        read_only=False,
        actor_kind="human",
        bundle_slug="agent-analytics",
        operation_key="sync_public_web_chat_metering",
        user_id="owner",
        workspace_id="ws",
        app_id="app",
    )
    monkeypatch.setattr(svc.App, "get", AsyncMock(return_value=app))
    monkeypatch.setattr(svc.OperationalModel, "get", AsyncMock(return_value=package))
    monkeypatch.setattr(svc, "require_profile_manager", AsyncMock())
    monkeypatch.setattr(svc, "require_installed_app_entitlement", AsyncMock())
    return ctx, app, package


async def test_subscriber_can_only_replay_configured_profile(binding, monkeypatch):
    context, _, _ = binding
    source = AsyncMock(return_value=([], None))
    monkeypatch.setattr(svc, "replay_web_chat_metering", source)
    end = datetime.now(UTC)
    result = await svc.read_subscription_page(
        context,
        stream="model_calls",
        since=end - timedelta(days=1),
        until=end,
        cursor=None,
    )
    assert result["profile_key"] == "tris" and result["facts"] == []
    assert source.await_args.kwargs["workspace_id"] == "ws"
    assert source.await_args.kwargs["profile_key"] == "tris"
    assert svc.require_profile_manager.await_count == 2


@pytest.mark.parametrize(
    "field,value",
    [
        ("read_only", True),
        ("actor_kind", "agent"),
        ("actor_kind", "connector"),
        ("bundle_slug", "another"),
        ("operation_key", "another"),
    ],
)
async def test_query_foreign_bundle_and_public_producers_cannot_read(
    binding, field, value
):
    context, _, _ = binding
    setattr(context, field, value)
    with pytest.raises(InsufficientPermissionsError):
        await svc.require_subscription(context)
    svc.require_profile_manager.assert_not_awaited()


@pytest.mark.parametrize(
    "field,value",
    [
        ("workspace_id", "another"),
        ("visibility", "workspace"),
        ("lifecycle_state", "paused"),
        ("settings", {}),
        ("installed_from_library_id", None),
    ],
)
async def test_cross_workspace_paused_or_unconfigured_installation_denied(
    binding, field, value
):
    ctx, app, _ = binding
    setattr(app, field, value)
    with pytest.raises(InsufficientPermissionsError):
        await svc.require_subscription(ctx)


async def test_revocation_during_read_suppresses_result(binding, monkeypatch):
    ctx, app, _ = binding

    async def revoke(**kwargs):
        app.settings["metering_enabled"] = False
        return [], None

    monkeypatch.setattr(svc, "replay_web_chat_metering", revoke)
    end = datetime.now(UTC)
    with pytest.raises(InsufficientPermissionsError):
        await svc.read_subscription_page(
            ctx,
            stream="model_calls",
            since=end - timedelta(days=1),
            until=end,
            cursor=None,
        )


async def test_unsigned_package_cannot_subscribe(binding):
    ctx, _, package = binding
    package.metadata["signature_verified"] = False
    with pytest.raises(InsufficientPermissionsError):
        await svc.require_subscription(ctx)
