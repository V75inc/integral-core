"""The two Zoom connections: sign-in with your own app, and server-to-server."""

import httpx
import pytest

from app.connectors import zoom_server_mcp_server as zoom
from app.connectors.catalog_loader import get_catalog_entry
from app.connectors.package_discovery import scan_packages


def test_server_connection_is_offered_from_the_catalog():
    entry = get_catalog_entry("zoom_server")
    assert entry["read_only_tools"] == ["check_sign_in"]
    assert [f["name"] for f in entry["auth"]["fields"] if f["secret"]] == [
        "ZOOM_CLIENT_SECRET"
    ]
    # A package of the same name would hide this card in the Connectors screen.
    assert "zoom_server" not in scan_packages().packages


@pytest.fixture
def seen(monkeypatch):
    for name in ("ACCOUNT_ID", "CLIENT_ID", "CLIENT_SECRET"):
        monkeypatch.setenv(f"ZOOM_{name}", "x")
    monkeypatch.setenv("ZOOM_HOST_EMAIL", "host@example.com")
    requests = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "t", "scope": "s"})
        if request.method == "POST":
            return httpx.Response(
                201, json={"id": 5, "join_url": "https://zoom.us/j/5"}
            )
        return httpx.Response(204 if request.method == "PATCH" else 404)

    monkeypatch.setattr(
        zoom, "_client", lambda: httpx.Client(transport=httpx.MockTransport(answer))
    )
    return requests


def test_create_move_and_delete(seen):
    made = zoom.create_meeting("Session", "2026-12-10T10:00:00-04:00")
    assert made == {"meeting_id": "5", "join_url": "https://zoom.us/j/5"}
    assert seen[1].url.path == "/v2/users/host@example.com/meetings"
    assert b"2026-12-10T14:00:00Z" in seen[1].content
    assert zoom.update_meeting("5", "2026-12-11T10:00:00Z") == {"ok": True}
    assert zoom.delete_meeting("5") == {"ok": True}  # already gone counts as done


def test_meeting_number_is_checked(seen):
    with pytest.raises(ValueError):
        zoom.delete_meeting("5/../users")
    assert seen == []


async def test_sign_in_goes_to_the_provider_and_returns_on_the_mcp_callback(
    monkeypatch,
):
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlsplit

    from app.agentive.connectors import mcp_adapter, mcp_oauth
    from app.agentive.services import connector_packages as packages

    saved = {}

    async def save():
        saved["saved"] = True

    row = SimpleNamespace(
        id="c1",
        package_config={"client_id": "id1"},
        package_revision="r",
        enabled=True,
        save=save,
    )

    async def owned(*_):
        return row

    # What an operator's drop-in Zoom package declares.
    manifest = {
        "auth": {
            "type": "oauth2",
            "authorize_url": "https://zoom.us/oauth/authorize",
            "token_url": "https://zoom.us/oauth/token",
            "scopes": [],
            "client_authentication": "client_secret_basic",
            "client": {
                "source": "installer",
                "id_field": "client_id",
                "secret_field": "client_secret",
            },
        }
    }
    monkeypatch.setattr(packages, "_owned", owned)
    monkeypatch.setattr(packages, "_require_admitted", lambda r: None)
    monkeypatch.setattr(packages, "installation_package_id", lambda r: "zoom")
    monkeypatch.setattr(packages, "_installed_manifest", lambda r: manifest)
    monkeypatch.setattr(packages, "sync_package_action_tools", lambda r: None)
    monkeypatch.setattr(mcp_adapter, "plain_auth_state", lambda r: {})
    monkeypatch.setattr(mcp_adapter, "store_auth_state", lambda r, a: saved.update(a))
    monkeypatch.setattr(
        mcp_oauth, "mcp_oauth_redirect_uri", lambda: "http://localhost/cb"
    )
    monkeypatch.setattr(mcp_oauth, "sign_mcp_oauth_state", lambda *_: "st")

    url = await packages.start_package_registered_oauth(
        "c1", "u", "w", "zoom", {"client_secret": "sec"}
    )
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert (parts.netloc, query["redirect_uri"], query["state"]) == (
        "zoom.us",
        ["http://localhost/cb"],
        ["st"],
    )
    assert "sec" not in url
    assert saved["oauth"]["status"] == mcp_oauth.OAUTH_STATUS_PENDING
    assert saved["oauth"]["token_endpoint_auth_method"] == "client_secret_basic"
    assert row.enabled is False
