"""Server-managed OAuth application credentials and account hints."""

from urllib.parse import parse_qs, urlparse

import pytest

from app.agentive.connectors.mcp_oauth import catalog_oauth_client_credentials
from app.connectors import catalog_loader


@pytest.fixture
def managed_client(monkeypatch):
    """Configure synthetic operator credentials, never mailbox passwords."""
    monkeypatch.setenv("MICROSOFT_365_MAIL_CLIENT_ID", "fixture-application")
    monkeypatch.setenv("MICROSOFT_365_MAIL_CLIENT_SECRET", "fixture-application-secret")
    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", "01" * 32)
    catalog_loader.reset_catalog_cache()
    yield
    catalog_loader.reset_catalog_cache()


async def scope(client):
    """Use the authenticated fixture's own workspace."""
    response = await client.get("/api/workspaces")
    response.raise_for_status()
    payload = response.json()
    rows = payload if isinstance(payload, list) else payload.get("workspaces", [])
    return {"X-Integral-Scope": "ws:" + rows[0]["id"]}


@pytest.mark.asyncio
async def test_catalog_exposes_configuration_names_without_secret_values(
    authenticated_client, managed_client
):
    """The browser receives availability flags, never operator credentials."""
    response = await authenticated_client.get(
        "/api/agentive/connectors/catalog/microsoft_365_mail",
        headers=await scope(authenticated_client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["platform_configured"] == ["client_id", "client_secret"]
    assert "fixture-application" not in response.text
    assert "client_credentials_env" not in response.text
    assert "oauth" not in body


@pytest.mark.asyncio
async def test_email_only_install_starts_scoped_pkce_and_encrypts_credentials(
    authenticated_client, managed_client
):
    """Email plus Connect starts Microsoft consent without browser app secrets."""
    from app.agentive.nodes import Connector
    from app.agentive.services.connector_registry_node import decrypt_auth_state

    headers = await scope(authenticated_client)
    response = await authenticated_client.post(
        "/api/agentive/connectors/catalog/microsoft_365_mail/install",
        headers=headers,
        json={"secrets": {"account_email": "inbox@example.com"}},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["action"] == "oauth"
    url = urlparse(data["consent_url"])
    params = parse_qs(url.query)
    assert url.hostname == "login.microsoftonline.com"
    assert params["login_hint"] == ["inbox@example.com"]
    assert params["client_id"] == ["fixture-application"]
    assert params["code_challenge_method"] == ["S256"]
    assert "Mail.Send" not in params["scope"][0]
    assert "fixture-application-secret" not in response.text
    saved = await Connector.get(data["connector"]["id"])
    assert saved.label == "inbox@example.com"
    assert saved.workspace_id == headers["X-Integral-Scope"].removeprefix("ws:")
    assert saved.auth_state["oauth"]["client_secret"].startswith("v1:")
    assert (
        decrypt_auth_state(saved.auth_state)["oauth"]["client_secret"]
        == "fixture-application-secret"
    )


@pytest.mark.asyncio
async def test_invalid_account_hint_does_not_create_connection(
    authenticated_client, managed_client
):
    """Bad account input is refused before any connector is persisted."""
    headers = await scope(authenticated_client)
    response = await authenticated_client.post(
        "/api/agentive/connectors/catalog/microsoft_365_mail/install",
        headers=headers,
        json={"secrets": {"account_email": "not an email"}},
    )
    assert response.status_code == 400
    response = await authenticated_client.get(
        "/api/agentive/connectors", headers=headers
    )
    assert response.status_code == 200
    assert response.json()["connectors"] == []


def test_declared_provider_never_borrows_google_credentials(monkeypatch):
    """An unconfigured provider cannot fall back to a different OAuth client."""
    monkeypatch.delenv("MICROSOFT_365_MAIL_CLIENT_ID", raising=False)
    monkeypatch.delenv("MICROSOFT_365_MAIL_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "wrong-provider")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "wrong-secret")
    entry = catalog_loader.get_catalog_entry("microsoft_365_mail")
    assert catalog_oauth_client_credentials(entry) == ("", "")


@pytest.mark.asyncio
async def test_unconfigured_application_is_refused_without_creating_connection(
    authenticated_client, managed_client, monkeypatch
):
    """Missing operator configuration is a readable refusal, not an OAuth attempt."""
    monkeypatch.delenv("MICROSOFT_365_MAIL_CLIENT_ID")
    monkeypatch.delenv("MICROSOFT_365_MAIL_CLIENT_SECRET")
    headers = await scope(authenticated_client)
    response = await authenticated_client.post(
        "/api/agentive/connectors/catalog/microsoft_365_mail/install",
        headers=headers,
        json={"secrets": {"account_email": "inbox@example.com"}},
    )
    assert response.status_code == 400
    assert "application sign-in is not configured" in response.text
    response = await authenticated_client.get(
        "/api/agentive/connectors", headers=headers
    )
    assert response.json()["connectors"] == []


@pytest.mark.asyncio
async def test_separate_workspace_install_does_not_replace_existing_account(
    authenticated_client, managed_client
):
    """A second mailbox retains a distinct OAuth state and original account binding."""
    import copy

    from app.agentive.nodes import Connector

    original_scope = await scope(authenticated_client)
    first = await authenticated_client.post(
        "/api/agentive/connectors/catalog/microsoft_365_mail/install",
        headers=original_scope,
        json={"secrets": {"account_email": "original@example.com"}},
    )
    assert first.status_code == 200, first.text
    first_id = first.json()["connector"]["id"]
    original = copy.deepcopy((await Connector.get(first_id)).auth_state)
    workspace = await authenticated_client.post(
        "/api/workspaces",
        json={"name": "Separate mailbox test", "workspace_type": "personal"},
    )
    assert workspace.status_code in (200, 201), workspace.text
    body = workspace.json()
    workspace_id = body.get("workspace", body)["id"]
    second = await authenticated_client.post(
        "/api/agentive/connectors/catalog/microsoft_365_mail/install",
        headers={"X-Integral-Scope": "ws:" + workspace_id},
        json={"secrets": {"account_email": "another@example.com"}},
    )
    assert second.status_code == 200, second.text
    assert second.json()["connector"]["id"] != first_id
    unchanged = await Connector.get(first_id)
    assert unchanged.auth_state == original
    assert unchanged.workspace_id == original_scope["X-Integral-Scope"].removeprefix(
        "ws:"
    )


@pytest.mark.parametrize(
    "names",
    [
        [],
        {"client_id": "ONLY_ONE"},
        {"client_id": "BAD-NAME", "client_secret": "VALID"},
    ],
)
def test_catalog_rejects_invalid_operator_bindings(names):
    """Only complete, valid catalog-owned environment bindings are accepted."""
    from pathlib import Path

    raw = {
        "authorization_endpoint": "https://example.com/authorize",
        "token_endpoint": "https://example.com/token",
        "scopes": ["read"],
        "client_credentials_env": names,
    }
    with pytest.raises(ValueError):
        catalog_loader._normalize_oauth(
            raw,
            path=Path("test.yaml"),
            kind="mcp",
            auth_type="oauth2",
            transport="stdio",
        )


def test_admitted_package_credentials_take_precedence_over_catalog(monkeypatch):
    """Rebased catalog support must retain admitted package credential selection."""
    from app.connectors import package_runtime

    monkeypatch.setattr(
        package_runtime,
        "admitted_oauth",
        lambda slug: {
            "client": {"id_env": ["PACKAGE_ID"], "secret_env": ["PACKAGE_SECRET"]}
        },
    )
    monkeypatch.setenv("PACKAGE_ID", "package-client")
    monkeypatch.setenv("PACKAGE_SECRET", "package-secret")
    monkeypatch.setenv("CATALOG_ID", "catalog-client")
    monkeypatch.setenv("CATALOG_SECRET", "catalog-secret")
    entry = {
        "slug": "fixture",
        "oauth": {
            "client_credentials_env": {
                "client_id": "CATALOG_ID",
                "client_secret": "CATALOG_SECRET",
            }
        },
    }
    assert catalog_oauth_client_credentials(entry) == (
        "package-client",
        "package-secret",
    )


def test_undeclared_catalog_credentials_do_not_borrow_another_provider(monkeypatch):
    """An absent binding cannot restore the old implicit Google fallback."""
    from app.connectors import package_runtime

    monkeypatch.setattr(package_runtime, "admitted_oauth", lambda slug: None)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "unrelated-client")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "unrelated-secret")
    assert catalog_oauth_client_credentials({"slug": "fixture", "oauth": {}}) == (
        "",
        "",
    )
