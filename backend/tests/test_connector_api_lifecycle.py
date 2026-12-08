"""Exercise ordinary connector settings and typed read actions through the HTTP API."""

from __future__ import annotations

import pytest

from app.agentive.nodes import Connector
from app.agentive.services.connector_registry_node import create_connector
from app.connectors import package_runtime

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def gmail_connector(authenticated_client, test_user, monkeypatch):
    """Synthetic installed connector: no OAuth exchange or external account."""
    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", "ab" * 32)
    workspace_response = await authenticated_client.post(
        "/api/workspaces", json={"name": "Connector lifecycle fixture"}
    )
    assert workspace_response.status_code in (200, 201), workspace_response.text
    workspace = workspace_response.json()["workspace"]["id"]
    row = await create_connector(
        owner=test_user.id,
        kind="custom",
        workspace_id=workspace,
        auth_state={
            "catalog_slug": "gmail",
            "display_name": "Fixture mailbox",
            "access_token": "synthetic-token",
        },
        capabilities=["connector.sync"],
    )
    row.subclass_slug = "gmail"
    package_runtime.capture_package_snapshot(row, "gmail")
    await row.save()
    return row.id


async def test_gmail_label_selection_round_trip(
    authenticated_client, gmail_connector, monkeypatch
):
    """List labels, save the operator's selection, then read persisted settings."""
    from app.agentive.services.connector_registry_node import decrypt_auth_state

    observed = []

    async def fake_provider(host, request, config, secrets):
        observed.append((host["http"]["base_url"], request["method"], request["path"]))
        assert request["headers"]["Authorization"] == "Bearer synthetic-token"
        return {
            "labels": [
                {"id": "INBOX", "name": "Inbox", "type": "system"},
                {"id": "Label_2", "name": "Projects", "type": "user"},
            ]
        }

    monkeypatch.setattr(package_runtime, "perform_request", fake_provider)
    path = f"/api/agentive/connectors/{gmail_connector}"
    response = await authenticated_client.get(f"{path}/gmail/labels")
    assert response.status_code == 200, response.text
    assert response.json()["labels"] == [
        {"id": "INBOX", "name": "Inbox", "type": "system"},
        {"id": "Label_2", "name": "Projects", "type": "user"},
    ]
    assert observed == [
        ("https://gmail.googleapis.com", "GET", "/gmail/v1/users/me/labels")
    ]

    configured = await authenticated_client.post(
        f"{path}/configuration", json={"values": {"labels": ["Label_2"]}}
    )
    assert configured.status_code == 200, configured.text
    assert configured.json()["connector_id"] == gmail_connector
    saved = await Connector.get(gmail_connector)
    assert decrypt_auth_state(saved.auth_state)["labels"] == ["Label_2"]
    assert decrypt_auth_state(saved.auth_state)["access_token"] == "synthetic-token"

    acknowledged = await authenticated_client.post(
        f"{path}/gmail/labels",
        json={"label_ids": ["Label_2", "INBOX"], "consent_acknowledged": True},
    )
    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["label_ids"] == ["Label_2", "INBOX"]
    assert acknowledged.json()["consent_acknowledged"] is True
    persisted = await Connector.get(gmail_connector)
    state = decrypt_auth_state(persisted.auth_state)
    assert state["labels"] == ["Label_2", "INBOX"]
    assert state["consent"]["label_ids"] == state["labels"]
    assert state["consent_acknowledged"] is True

    # A subsequent ordinary selection change must survive reload.
    configured = await authenticated_client.post(
        f"{path}/configuration", json={"values": {"labels": ["INBOX"]}}
    )
    assert configured.status_code == 200, configured.text
    assert decrypt_auth_state((await Connector.get(gmail_connector)).auth_state)[
        "labels"
    ] == ["INBOX"]


async def test_gmail_read_action_handles_provider_unavailability(
    authenticated_client, gmail_connector, monkeypatch
):
    """Report a temporarily unavailable provider without losing saved settings."""
    import httpx

    async def unavailable(*args, **kwargs):
        request = httpx.Request(
            "GET", "https://gmail.googleapis.com/gmail/v1/users/me/labels"
        )
        response = httpx.Response(503, request=request)
        raise httpx.HTTPStatusError("Unavailable", request=request, response=response)

    monkeypatch.setattr(package_runtime, "perform_request", unavailable)
    response = await authenticated_client.get(
        f"/api/agentive/connectors/{gmail_connector}/gmail/labels"
    )
    assert response.status_code == 401, response.text
    assert response.json()["details"] == {"status_code": 503, "reauth_required": False}
    assert (await Connector.get(gmail_connector)).subclass_slug == "gmail"


async def test_catalog_install_pause_resume_and_readback(
    authenticated_client, test_user, monkeypatch
):
    """Install the built-in issue connector and manage its lifecycle on localhost."""
    from app.agentive.services import connector_packages
    from app.services.personal_workspace import ensure_personal_workspace

    async def fixture_health(*args, **kwargs):
        return {}

    monkeypatch.setattr(connector_packages, "perform_request", fixture_health)

    workspace = await ensure_personal_workspace(test_user)
    headers = {"X-Integral-Scope": f"ws:{workspace.id}"}
    root = "/api/agentive/connectors"
    catalog = await authenticated_client.get(f"{root}/catalog", headers=headers)
    assert catalog.status_code == 200, catalog.text
    entry = next(
        row for row in catalog.json()["entries"] if row["slug"] == "github_issues"
    )
    assert entry["kind"] == "sync"
    preview = await authenticated_client.get(
        f"{root}/catalog/github_issues", headers=headers
    )
    assert preview.status_code == 200, preview.text
    assert preview.json() == entry
    install = await authenticated_client.post(
        f"{root}/catalog/github_issues/install",
        headers=headers,
        json={
            "connection_mode": "per_user",
            "secrets": {"owner": "example", "repo": "fixture"},
        },
    )
    assert install.status_code == 200, install.text
    result = install.json()
    assert result["action"] == "created"
    connector = result["connector"]
    assert connector["legacy_sync_enabled"] is False
    assert connector["auth_state"]["owner"] == "example"
    path = f"{root}/{connector['id']}"
    for enabled in (True, False):
        changed = await authenticated_client.put(
            f"{path}/legacy-sync-enabled", headers=headers, json={"enabled": enabled}
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["enabled"] is enabled
        detail = await authenticated_client.get(path, headers=headers)
        assert detail.status_code == 200, detail.text
        assert detail.json()["legacy_sync_enabled"] is enabled
    assert (await Connector.get(connector["id"])).legacy_sync_paused


async def test_catalog_oauth_install_prepares_consent(
    authenticated_client, test_user, monkeypatch
):
    """Installer builds the provider consent URL without contacting the provider."""
    from urllib.parse import parse_qs, urlparse

    from app.services.personal_workspace import ensure_personal_workspace

    monkeypatch.setenv("GMAIL_OAUTH_CLIENT_ID", "fixture-client")
    monkeypatch.setenv(
        "GMAIL_OAUTH_REDIRECT_URI", "https://app.example.test/oauth/callback"
    )
    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", "ab" * 32)
    workspace = await ensure_personal_workspace(test_user)
    headers = {"X-Integral-Scope": f"ws:{workspace.id}"}
    root = "/api/agentive/connectors"
    response = await authenticated_client.post(
        f"{root}/catalog/gmail/install",
        headers=headers,
        json={"connection_mode": "per_user"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["action"] == "oauth"
    url = urlparse(data["consent_url"])
    assert url.netloc == "accounts.google.com"
    query = parse_qs(url.query)
    assert query["client_id"] == ["fixture-client"]
    assert query["access_type"] == ["offline"]
    assert query["state"] == [data["state"]]
    connector = data["connector"]
    assert connector["subclass_slug"] == "gmail"
    assert connector["auth_state"]["catalog_slug"] == "gmail"
    assert (await Connector.get(connector["id"])).workspace_id == workspace.id
