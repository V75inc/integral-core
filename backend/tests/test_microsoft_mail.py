"""Microsoft mail catalog, conditional update and scoped paging contracts."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import httpx
import pytest

from app.agentive.connectors import microsoft_mail as mail
from app.connectors.catalog_loader import get_catalog_entry
from app.services.hooks.registry import ToolContext


def test_curated_mail_surface_excludes_send_and_generic_batch():
    entry = get_catalog_entry(mail.SLUG)
    pattern = entry["args"][-1]
    assert "send" not in pattern and "graph-batch" not in pattern
    assert entry["oauth"]["scopes"] == [
        "offline_access",
        "https://graph.microsoft.com/Mail.ReadWrite.Shared",
    ]
    assert entry["oauth"]["stdio_token_env"] == "MS365_MCP_OAUTH_TOKEN"
    assert mail.UPDATE not in entry["read_only_tools"]
    from app.agentive.connectors.mcp_client import _allowed_spawn_env_keys

    assert "MS365_MCP_OAUTH_TOKEN" in _allowed_spawn_env_keys(
        {"catalog_slug": mail.SLUG}
    )


def test_conditional_schema_requires_exact_etag_without_changing_other_tools():
    original = {
        "type": "object",
        "properties": {"body": {"type": "object"}},
        "required": ["body"],
    }
    schema = mail.conditional_tool_schema(mail.SLUG, mail.UPDATE, original)
    assert "If-Match" in schema["required"]
    assert "If-Match" not in original["properties"]
    assert mail.conditional_tool_schema("other", mail.UPDATE, original) is original


@pytest.mark.asyncio
async def test_conditional_patch_reuses_oauth_and_encodes_only_selected_identity(
    monkeypatch,
):
    captured = []

    async def respond(request):
        captured.append(request)
        return httpx.Response(200, json={"id": "message"})

    @asynccontextmanager
    async def client(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            yield http

    monkeypatch.setattr(mail, "guarded_async_client", client)
    result = await mail.conditional_update(
        {"oauth": {"tokens": {"access_token": "fixture-token"}}},
        {
            "userId": "shared@example.test",
            "messageId": "a/b",
            "If-Match": 'W/"v1"',
            "body": {"categories": ["Tracking"]},
        },
    )
    assert result["id"] == "message"
    assert captured[0].headers["If-Match"] == 'W/"v1"'
    assert captured[0].headers["Authorization"] == "Bearer fixture-token"
    assert "%2Fb" in captured[0].url.raw_path.decode()


@pytest.mark.parametrize(
    "etag,body",
    [
        ("*", {"categories": []}),
        ("", {"categories": []}),
        ('W/"v1"', {"isRead": True}),
        ('W/"v1"', {"categories": [], "body": {}}),
    ],
)
@pytest.mark.asyncio
async def test_conditional_patch_refuses_wildcard_and_unrelated_effects(etag, body):
    with pytest.raises(ValueError):
        await mail.conditional_update(
            {}, {"userId": "shared", "messageId": "id", "If-Match": etag, "body": body}
        )


@pytest.mark.asyncio
async def test_stale_etag_propagates_412_without_retry(monkeypatch):
    calls = []

    async def respond(request):
        calls.append(request)
        return httpx.Response(412)

    @asynccontextmanager
    async def client(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            yield http

    monkeypatch.setattr(mail, "guarded_async_client", client)
    with pytest.raises(httpx.HTTPStatusError):
        await mail.conditional_update(
            {"oauth": {"tokens": {"access_token": "fixture"}}},
            {
                "userId": "mailbox",
                "messageId": "message",
                "If-Match": '"old"',
                "body": {"categories": []},
            },
        )
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_paged_facade_preserves_principal_workspace_app_and_track(monkeypatch):
    from app.services import entry_access_projection as projection

    selector = AsyncMock(
        return_value=(["admitted"], {"next_cursor": "opaque", "has_more": True})
    )
    monkeypatch.setattr(projection, "select_page", selector)
    monkeypatch.setattr(ToolContext, "_resource_in_scope", AsyncMock(return_value=True))
    ctx = ToolContext(user_id="user", workspace_id="workspace", scope="job:fixture")
    ctx.app_id = "own-app"
    result = await ctx.find_entries_page(
        {"context.custom_fields.state": "new"},
        limit=10,
        track_id="own-track",
        sort=[("custom_fields.received_at", "asc")],
    )
    assert result["entries"] == ["admitted"] and result["truncated"]
    kwargs = selector.call_args.kwargs
    assert (
        kwargs["workspace_id"] == "workspace"
        and kwargs["app_id"] == "own-app"
        and kwargs["track_id"] == "own-track"
    )
    assert kwargs["sort"] == [("context.custom_fields.received_at", 1)]
    assert kwargs["include_total"] is False


@pytest.mark.asyncio
async def test_paged_facade_refuses_foreign_track_before_read(monkeypatch):
    from app.services import entry_access_projection as projection

    selector = AsyncMock()
    monkeypatch.setattr(projection, "select_page", selector)
    monkeypatch.setattr(
        ToolContext, "_resource_in_scope", AsyncMock(return_value=False)
    )
    ctx = ToolContext(user_id="user", workspace_id="workspace", scope="job:fixture")
    assert (await ctx.find_entries_page({}, track_id="foreign"))["entries"] == []
    selector.assert_not_called()


@pytest.mark.asyncio
async def test_stdio_oauth_callback_uses_stdio_discovery_and_keeps_tokens_in_connector(
    monkeypatch,
):
    from types import SimpleNamespace

    from app.agentive.api import connectors
    from app.agentive.connectors import (
        connector_resolution,
        mcp_adapter,
        mcp_mount,
        mcp_oauth,
    )
    from app.agentive.services.connector_registry_node import decrypt_auth_state

    connector = SimpleNamespace(
        id="connector",
        workspace_id="workspace",
        subclass_slug="mcp",
        auth_state={
            "catalog_slug": mail.SLUG,
            "transport": "stdio",
            "oauth": {"state": "signed-state"},
        },
        save=AsyncMock(),
    )
    monkeypatch.setattr(mcp_adapter.Connector, "get", AsyncMock(return_value=connector))
    monkeypatch.setattr(mcp_oauth, "verify_mcp_oauth_state", lambda *_: "connector")
    monkeypatch.setattr(
        connector_resolution, "connector_owner_is", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(
        connectors, "_require_connector_workspace_authority", AsyncMock()
    )
    monkeypatch.setattr(
        mcp_oauth,
        "exchange_mcp_oauth_code",
        AsyncMock(
            return_value={
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
            }
        ),
    )
    stdio = AsyncMock(return_value=connector)
    http = AsyncMock()
    monkeypatch.setattr(mcp_mount, "refresh_mcp_connector", stdio)
    monkeypatch.setattr(mcp_mount, "materialize_mcp_policies", AsyncMock())
    monkeypatch.setattr(mcp_adapter, "discover", http)
    await mcp_adapter.complete_mcp_oauth(
        user_id="owner", code="fixture-code", state="signed-state"
    )
    stdio.assert_awaited_once()
    http.assert_not_awaited()
    auth = decrypt_auth_state(connector.auth_state)
    assert auth["oauth"]["tokens"]["refresh_token"] == "fixture-refresh"
    assert "env" not in auth
    assert "state" not in auth["oauth"]


@pytest.mark.asyncio
async def test_stdio_oauth_install_refuses_unencrypted_credential_storage(monkeypatch):
    from app.agentive.api.connectors import _catalog_install_mcp_oauth
    from app.api.errors import BadRequestError
    from app.services import credential_crypto

    monkeypatch.setattr(credential_crypto, "encryption_available", lambda: False)
    with pytest.raises(BadRequestError, match="encrypted credential storage"):
        await _catalog_install_mcp_oauth(
            user_id="owner",
            workspace_id="workspace",
            entry=get_catalog_entry(mail.SLUG),
            secrets={"client_id": "fixture-client", "client_secret": "fixture-secret"},
        )


@pytest.mark.asyncio
async def test_pending_stdio_oauth_has_no_http_url_requirement(monkeypatch):
    from types import SimpleNamespace

    from app.agentive.connectors import mcp_adapter, mcp_oauth
    from app.agentive.services import connector_registry_node
    from app.agentive.services.connector_registry_node import decrypt_auth_state

    async def create(**kwargs):
        return SimpleNamespace(
            id="connector", auth_state=kwargs["auth_state"], save=AsyncMock()
        )

    monkeypatch.setattr(connector_registry_node, "create_connector", create)
    monkeypatch.setattr(mcp_adapter, "_set_health", AsyncMock())
    monkeypatch.setattr(mcp_oauth, "sign_mcp_oauth_state", lambda *_: "signed-state")
    result = await mcp_adapter.begin_pre_registered_mcp_oauth(
        owner_id="owner",
        workspace_id="workspace",
        url="",
        oauth={"client_id": "fixture"},
        transport="stdio",
        catalog_slug=mail.SLUG,
    )
    state = decrypt_auth_state(result.auth_state)
    assert state["transport"] == "stdio"
    assert state["catalog_slug"] == mail.SLUG
    assert state["oauth"]["state"] == "signed-state"


@pytest.mark.asyncio
async def test_http_mount_still_requires_url():
    from app.agentive.connectors.mcp_adapter import mount_mcp_connector

    with pytest.raises(ValueError, match="url is required"):
        await mount_mcp_connector(owner_id="owner", workspace_id="workspace", url="")


@pytest.mark.asyncio
async def test_connector_binding_refuses_a_different_resolved_connection(monkeypatch):
    from types import SimpleNamespace

    from app.agentive.connectors import connector_resolution, mcp_proxy

    monkeypatch.setattr(
        connector_resolution,
        "resolve_connector_row",
        AsyncMock(return_value=SimpleNamespace(id="different-connection")),
    )
    load = AsyncMock()
    monkeypatch.setattr(mcp_proxy, "_load_connector", load)
    ctx = ToolContext(user_id="owner", workspace_id="workspace", scope="job:fixture")
    ctx._expected_connector_id = "approved-connection"
    with pytest.raises(mcp_proxy.McpProxyError, match="approved connection"):
        await mcp_proxy.invoke(
            {}, ctx, _mcp_connector_slug=mail.SLUG, _mcp_remote_name=mail.UPDATE
        )
    load.assert_not_awaited()


def test_app_scope_is_opt_in_and_legacy_compilation_is_unchanged():
    from app.exceptions import OperationalModelValidationError
    from app.services.operational_model_compile import _parse_manifest_tools

    tool = {"key": "check", "handler_ref": "tools.check:run"}
    legacy = _parse_manifest_tools(
        [tool], where="app.tools", bundle_slug="fixture", trust_tier="trusted"
    )[0]
    assert "app_scoped" not in legacy
    opted = _parse_manifest_tools(
        [{**tool, "app_scoped": True}],
        where="app.tools",
        bundle_slug="fixture",
        trust_tier="trusted",
    )[0]
    assert opted["app_scoped"] is True
    with pytest.raises(OperationalModelValidationError, match="boolean"):
        _parse_manifest_tools(
            [{**tool, "app_scoped": "true"}],
            where="app.tools",
            bundle_slug="fixture",
            trust_tier="trusted",
        )


@pytest.mark.asyncio
async def test_stdio_process_receives_only_current_access_token_and_curated_defaults(
    monkeypatch,
):
    import mcp
    import mcp.client.stdio

    from app.agentive.connectors.mcp_client import open_mcp_session

    seen = {}

    @asynccontextmanager
    async def stdio(params):
        seen.update(params.env)
        yield None, None

    class Session:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def initialize(self):
            pass

    monkeypatch.setattr(mcp.client.stdio, "stdio_client", stdio)
    monkeypatch.setattr(mcp, "ClientSession", Session)
    auth = {
        "catalog_slug": mail.SLUG,
        "transport": "stdio",
        "oauth": {
            "status": "authorized",
            "tokens": {
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
            },
        },
    }
    async with open_mcp_session(auth):
        pass
    assert seen["MS365_MCP_OAUTH_TOKEN"] == "fixture-access"
    assert seen["LOG_LEVEL"] == "error"
    assert seen["MS365_MCP_ALLOW_PAGINATION"] == "false"
    assert "fixture-refresh" not in seen.values()


@pytest.mark.parametrize(
    "body_etag,header_etag", [('W/"body"', None), (None, 'W/"header"')]
)
@pytest.mark.asyncio
async def test_versioned_read_preserves_real_graph_etag(
    monkeypatch, body_etag, header_etag
):
    calls = []

    async def respond(request):
        calls.append(request)
        body = {"id": "a/b", "body": {"content": "Fixture"}}
        if body_etag:
            body["@odata.etag"] = body_etag
        return httpx.Response(
            200, json=body, headers={"ETag": header_etag} if header_etag else {}
        )

    @asynccontextmanager
    async def client(**kwargs):
        assert kwargs["follow_redirects"] is False
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            yield http

    monkeypatch.setattr(mail, "guarded_async_client", client)
    result = await mail.read_message_with_version(
        {"oauth": {"tokens": {"access_token": "fixture"}}},
        {"userId": "shared@example.test", "messageId": "a/b", "includeHeaders": True},
    )
    assert result["@odata.etag"] == (body_etag or header_etag)
    assert calls[0].method == "GET"
    assert "%2Fb" in calls[0].url.raw_path.decode()
    assert calls[0].headers["Authorization"] == "Bearer fixture"
    assert calls[0].headers["Accept"] == "application/json;odata.metadata=full"


@pytest.mark.asyncio
async def test_versioned_read_refuses_missing_etag_and_changed_query(monkeypatch):
    @asynccontextmanager
    async def client(**kwargs):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"id": "m"})
            )
        ) as http:
            yield http

    monkeypatch.setattr(mail, "guarded_async_client", client)
    auth = {"oauth": {"tokens": {"access_token": "fixture"}}}
    payload = {"userId": "mailbox", "messageId": "m", "includeHeaders": True}
    with pytest.raises(ValueError, match="exact message ETag"):
        await mail.read_message_with_version(auth, payload)
    with pytest.raises(ValueError, match="exact mailbox"):
        await mail.read_message_with_version(auth, {**payload, "$select": ["id"]})
    with pytest.raises(ValueError):
        await mail.conditional_update(
            auth,
            {
                "userId": "mailbox",
                "messageId": "m",
                "If-Match": "no-etag-found",
                "body": {"categories": []},
            },
        )
