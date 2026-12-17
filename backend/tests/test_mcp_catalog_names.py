"""A catalog connector is reachable by its stable name as soon as its tools are listed."""

from types import SimpleNamespace

from app.agentive.connectors import mcp_adapter
from app.services.hooks.registry import get_workspace_tools


def test_signed_in_catalog_connector_gets_its_stable_tool_names():
    row = SimpleNamespace(
        id="n.Connector.names",
        workspace_id="ws-names",
        auth_state={
            "catalog_slug": "read_ai",
            "discovered_tools": [{"name": "list_meetings", "input_schema": {}}],
        },
    )
    mcp_adapter.register_mcp_tools(row)
    assert "mcp__read_ai__list_meetings" in get_workspace_tools("ws-names")


def test_sign_in_asks_to_be_renewable_only_when_the_server_offers_it():
    from app.agentive.connectors.mcp_oauth import _with_offline_access

    offered = ["offline_access", "mcp:execute"]
    assert _with_offline_access("mcp:execute", offered) == "mcp:execute offline_access"
    assert (
        _with_offline_access("mcp:execute offline_access", offered)
        == "mcp:execute offline_access"
    )
    assert _with_offline_access("mcp:execute", ["mcp:execute"]) == "mcp:execute"
    assert _with_offline_access(None, offered) is None


async def test_a_call_renews_an_expired_sign_in_first(monkeypatch):
    from app.agentive.connectors import mcp_oauth, mcp_proxy

    saved = {}

    async def refresh(oauth):
        return {"access_token": "new", "refresh_token": "r", "expires_at": 4102444800}

    async def save():
        saved["done"] = True

    row = SimpleNamespace(id="c", save=save)
    auth = {
        "oauth": {
            "status": mcp_oauth.OAUTH_STATUS_AUTHORIZED,
            "tokens": {"expires_at": 1},
        }
    }
    monkeypatch.setattr(mcp_oauth, "refresh_mcp_oauth_tokens", refresh)
    monkeypatch.setattr(mcp_adapter, "plain_auth_state", lambda r: dict(auth))
    monkeypatch.setattr(mcp_adapter, "store_auth_state", lambda r, a: saved.update(a))
    await mcp_proxy._renew_sign_in(row)
    assert saved["done"] and saved["oauth"]["tokens"]["access_token"] == "new"
