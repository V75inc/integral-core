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
    assert _with_offline_access("mcp:execute offline_access", offered) == "mcp:execute offline_access"
    assert _with_offline_access("mcp:execute", ["mcp:execute"]) == "mcp:execute"
    assert _with_offline_access(None, offered) is None
