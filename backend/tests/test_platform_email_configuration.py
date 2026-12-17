"""Platform readiness and local-delivery contract; all transports mocked."""

from unittest.mock import AsyncMock

import pytest

from app.config import settings
from app.exceptions import BadRequestError
from app.schemas.workspace_email import EmailConfiguration
from app.services import email_configuration, email_service
from app.services.email_service import EmailMessage


@pytest.fixture(autouse=True)
def baseline(monkeypatch):
    values = {
        "EMAIL_PROVIDER": "console",
        "EMAIL_FROM": "sender@example.test",
        "EMAIL_FROM_NAME": "Integral",
        "RESEND_API_KEY": None,
        "SENDGRID_API_KEY": None,
        "SMTP_HOST": "",
        "SMTP_PORT": 587,
        "SMTP_TLS": "starttls",
        "SMTP_USERNAME": "",
        "SMTP_PASSWORD": None,
        "DEBUG": False,
    }
    for key, value in values.items():
        monkeypatch.setattr(settings, key, value)


@pytest.mark.parametrize(
    "provider, key",
    [(" ReSend ", "RESEND_API_KEY"), ("sendgrid", "SENDGRID_API_KEY")],
)
def test_platform_ready_with_explicit_http_provider(monkeypatch, provider, key):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", provider)
    monkeypatch.setattr(settings, key, "synthetic-key")
    assert email_configuration.platform_delivery_configured()
    config = email_configuration.platform_configuration()
    assert config.provider == provider.strip().lower()
    assert config.api_key == "synthetic-key"


def test_platform_snapshot_compatible_with_retained_queued_intents(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "fixture-key")
    old_snapshot = EmailConfiguration(
        provider=settings.EMAIL_PROVIDER,
        from_email=settings.EMAIL_FROM,
        from_name=settings.EMAIL_FROM_NAME,
        api_key=settings.RESEND_API_KEY,
        smtp_host=settings.SMTP_HOST,
        smtp_port=settings.SMTP_PORT,
        smtp_username=settings.SMTP_USERNAME,
        smtp_password=settings.SMTP_PASSWORD,
        smtp_tls=settings.SMTP_TLS,
    )
    assert (
        email_configuration.platform_configuration().model_dump_json()
        == old_snapshot.model_dump_json()
    )


@pytest.mark.parametrize(
    "values",
    [
        {"EMAIL_PROVIDER": "console"},
        {"EMAIL_PROVIDER": "unknown"},
        {"EMAIL_PROVIDER": "resend"},
        {"EMAIL_PROVIDER": "sendgrid"},
        {
            "EMAIL_PROVIDER": "smtp",
            "SMTP_HOST": "relay.example.test",
            "SMTP_USERNAME": "fixture",
        },
        {"EMAIL_PROVIDER": "smtp", "SMTP_HOST": "relay.example.test", "SMTP_PORT": 123},
        {
            "EMAIL_PROVIDER": "resend",
            "RESEND_API_KEY": "synthetic-secret",
            "EMAIL_FROM": "",
        },
    ],
)
def test_unconfigured_platform_is_not_ready_or_queueable(monkeypatch, values):
    for key, value in values.items():
        monkeypatch.setattr(settings, key, value)
    assert not email_configuration.platform_delivery_configured()
    with pytest.raises(BadRequestError) as result:
        email_configuration.platform_configuration()
    assert "synthetic-secret" not in str(result.value)


def test_smtp_password_required_for_authenticated_relay(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "relay.example.test")
    monkeypatch.setattr(settings, "SMTP_USERNAME", "fixture")
    assert not email_configuration.platform_delivery_configured()
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "fixture-password")
    assert email_configuration.platform_delivery_configured()


@pytest.mark.asyncio
async def test_platform_only_mail_uses_configured_provider_without_workspace_resolution(
    monkeypatch,
):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "synthetic-platform-key")
    workspace = AsyncMock()
    monkeypatch.setattr(
        "app.services.workspace_email_delivery.resolve_active_delivery", workspace
    )
    send = AsyncMock(return_value=email_service._SendOutcome(success=True))
    monkeypatch.setattr(email_service, "_send_via_resend", send)
    monkeypatch.setattr(email_service, "_persist_mail_attempt", AsyncMock())
    monkeypatch.setattr(email_service, "_dispatch_workspace_email_hooks", AsyncMock())
    outcome = await email_service.send_email_with_outcome(
        EmailMessage(
            to="recipient@example.test",
            subject="Fixture",
            text="Fixture body",
            html="<p>Fixture body</p>",
            workspace_id="synthetic-workspace",
            source_kind="email_verification",
        )
    )
    assert outcome.success
    workspace.assert_not_awaited()
    send.assert_awaited_once()
    assert send.await_args.args[1].api_key == "synthetic-platform-key"


@pytest.mark.asyncio
async def test_scoped_notification_distinguishes_configuration_failure_without_fallback(
    monkeypatch,
):
    from types import SimpleNamespace

    from app.services.notification_channels import email_channel

    notification = SimpleNamespace(
        id="fixture-notification", metadata={"email_workspace_id": "fixture-workspace"}
    )
    user = SimpleNamespace(
        id="fixture-user", preferences={"email": "recipient@example.test"}
    )
    queue = AsyncMock(
        side_effect=email_configuration.EmailDeliveryConfigurationError(
            "Email delivery is not configured"
        )
    )
    direct = AsyncMock()
    monkeypatch.setattr("app.services.email_delivery.send_system_email", queue)
    monkeypatch.setattr(email_channel, "send_email", direct)
    result = await email_channel.EmailChannel().dispatch(
        user,
        "mention",
        {
            "actor_name": "Sample person",
            "snippet": "A sample note.",
            "resource_label": "Sample project",
            "resource_id": "entry-fixture",
            "app_url": "https://integral.example.test",
        },
        notification,
        "fixture-author",
        "human",
    )
    assert result.status == "failed"
    assert result.reason == "email_delivery_not_configured"
    queue.assert_awaited_once()
    direct.assert_not_awaited()
