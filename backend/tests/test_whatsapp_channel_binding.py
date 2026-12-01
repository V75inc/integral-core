"""WhatsApp channel binding storage: encryption, ownership, and redaction."""

import asyncio
import json

import pytest

from app.agentive.clients.jvconnect_whatsapp import JvconnectResult
from app.agentive.services.whatsapp_channel_binding import (
    voice_key_last4,
    webhook_pointer_state,
)
from app.config import settings
from app.services.credential_crypto import decrypt_secret_from_storage


@pytest.mark.unit
def test_webhook_pointer_is_green_only_for_this_callback():
    """A matching callback is ok, another address is warn, and none is error."""
    expected = "https://integral.example/api/agentive/channels/whatsapp/webhook"
    assert webhook_pointer_state(expected + "/", expected) == "ok"
    assert webhook_pointer_state("https://other.example/hook", expected) == "warn"
    assert webhook_pointer_state("", expected) == "error"
    assert webhook_pointer_state(expected, "") == "warn"


@pytest.mark.unit
def test_voice_key_last4_hides_short_keys():
    """A key shorter than four characters is not returned as the last four."""
    assert voice_key_last4("abcd") == "abcd"
    assert voice_key_last4("abc") == ""
    assert voice_key_last4("  voice-secret-key  ") == "-key"


def _user_id(user) -> str:
    """Principal id stored on channel records."""
    return getattr(user, "user_id", None) or user.id


def _stub_jvconnect_account_failure(monkeypatch) -> None:
    """Account lookup fails closed so PUT does not open a socket."""

    async def fetch_account(*args: object, **kwargs):
        return JvconnectResult(
            ok=False,
            status_code=503,
            data={},
            error="account unavailable",
        )

    async def register_webhook(*args: object, **kwargs):
        raise AssertionError("register_webhook must not be called")

    async def fetch_calling_settings(*args: object, **kwargs):
        return JvconnectResult(
            ok=True, status_code=200, data={"status": "DISABLED"}, error=""
        )

    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.fetch_account",
        fetch_account,
    )
    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.register_webhook",
        register_webhook,
    )
    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.fetch_calling_settings",
        fetch_calling_settings,
    )
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "")
    monkeypatch.setattr(settings, "DEBUG", False)


@pytest.fixture
def enc_key(monkeypatch):
    """32-byte hex credential key for this test."""
    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", "ab" * 32)
    return "ab" * 32


@pytest.mark.asyncio
async def test_create_stores_personal_binding_and_round_trips_secrets(
    enc_key, test_user
):
    """Encrypt both secrets with the binding id and keep them off the public view."""
    from app.agentive.services.whatsapp_channel_binding import (
        create_whatsapp_channel_binding,
        public_binding_view,
        read_api_key,
        read_webhook_secret,
        store_webhook_secret,
    )
    from app.services.personal_workspace import ensure_personal_workspace

    workspace = await ensure_personal_workspace(test_user)
    binding = await create_whatsapp_channel_binding(
        user_id=_user_id(test_user),
        jvconnect_base_url="https://connect.example",
        api_key="jvk_test_secret_value",
    )

    assert binding.workspace_id == workspace.id
    assert binding.jvconnect_base_url == "https://connect.example"
    assert binding.phone_number_id == ""
    assert binding.display_phone == ""
    assert binding.enabled is False
    assert binding.last_error == ""
    assert binding.api_key_ciphertext.startswith("v1:")
    assert "jvk_test_secret_value" not in binding.api_key_ciphertext
    assert read_api_key(binding) == "jvk_test_secret_value"
    assert (
        decrypt_secret_from_storage(binding.api_key_ciphertext, aad="someone-else")
        == ""
    )

    await store_webhook_secret(binding, "jvs_hook_secret")
    assert read_webhook_secret(binding) == "jvs_hook_secret"
    assert "jvs_hook_secret" not in binding.webhook_secret_ciphertext

    view = public_binding_view(binding)
    rendered = json.dumps(view)
    assert "jvk_" not in rendered
    assert "jvs_" not in rendered
    assert view["api_key_last4"] == "alue"

    from app.agentive.edges import HAS_WHATSAPP_CHANNEL_BINDING
    from app.services.permissions import get_user_node

    owner = await get_user_node(_user_id(test_user))
    linked = await owner.nodes(
        edge=[HAS_WHATSAPP_CHANNEL_BINDING],
        direction="out",
        node=["WhatsAppChannelBinding"],
    )
    assert [node.id for node in linked] == [binding.id]


@pytest.mark.asyncio
async def test_a_second_line_replaces_the_workspace_grant(enc_key, test_user):
    """A workspace keeps one line. A second create moves the grant."""
    from app.agentive.services.whatsapp_channel_binding import (
        binding_for_workspace,
        create_whatsapp_channel_binding,
    )

    first = await create_whatsapp_channel_binding(
        user_id=_user_id(test_user),
        jvconnect_base_url="https://connect.example",
        api_key="jvk_first_key",
    )
    second = await create_whatsapp_channel_binding(
        user_id=_user_id(test_user),
        jvconnect_base_url="https://connect.example",
        api_key="jvk_second_key",
    )

    assert first.id != second.id
    current = await binding_for_workspace(second.workspace_id)
    assert current is not None
    assert current.id == second.id
    assert first.enabled is False


@pytest.mark.asyncio
async def test_create_rolls_back_when_the_ownership_edge_fails(
    enc_key, test_user, monkeypatch
):
    """A failed ownership edge leaves no binding row."""
    from app.agentive.nodes import WhatsAppChannelBinding
    from app.agentive.services.whatsapp_channel_binding import (
        create_whatsapp_channel_binding,
    )

    async def fail_connect(self, *args: object, **kwargs: object) -> None:
        raise RuntimeError("edge failed")

    monkeypatch.setattr("app.models.nodes.User.connect", fail_connect)

    with pytest.raises(RuntimeError, match="edge failed"):
        await create_whatsapp_channel_binding(
            user_id=_user_id(test_user),
            jvconnect_base_url="https://connect.example",
            api_key="jvk_orphan_key",
        )

    assert await WhatsAppChannelBinding.find(user_id=_user_id(test_user)) == []


@pytest.mark.asyncio
async def test_disable_keeps_ciphertext(enc_key, test_user):
    """Disabling the channel does not wipe the stored API key."""
    from app.agentive.nodes import WhatsAppChannelBinding
    from app.agentive.services.whatsapp_channel_binding import (
        create_whatsapp_channel_binding,
        disable_whatsapp_channel_binding,
    )

    created = await create_whatsapp_channel_binding(
        user_id=_user_id(test_user),
        jvconnect_base_url="https://connect.example",
        api_key="jvk_keep_me",
    )
    ciphertext = created.api_key_ciphertext
    disabled = await disable_whatsapp_channel_binding(_user_id(test_user))

    assert disabled.enabled is False
    assert disabled.api_key_ciphertext == ciphertext
    reloaded = await WhatsAppChannelBinding.get(created.id)
    assert reloaded is not None
    assert reloaded.enabled is False
    assert reloaded.api_key_ciphertext == ciphertext


@pytest.mark.asyncio
async def test_binding_api_returns_last4_and_hides_the_key(
    enc_key, authenticated_client, monkeypatch
):
    """A missing public URL or a failed account leaves the channel disabled."""
    _stub_jvconnect_account_failure(monkeypatch)
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_test_secret_value",
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()["binding"]
    assert body["enabled"] is False
    assert body["api_key_last4"] == "alue"
    assert "api_key" not in body
    assert "jvk_test_secret_value" not in saved.text

    fetched = await authenticated_client.get("/api/agentive/channels/whatsapp/binding")
    assert fetched.status_code == 200
    assert fetched.json()["binding"]["api_key_last4"] == "alue"
    assert "jvk_test_secret_value" not in fetched.text


@pytest.mark.asyncio
async def test_binding_api_rejects_non_https_and_non_jvconnect_keys(
    enc_key, authenticated_client
):
    """Reject a non-https host and a key that is not a jvconnect key."""
    http_url = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={"jvconnect_base_url": "http://connect.example", "api_key": "jvk_ok"},
    )
    assert http_url.status_code == 400
    assert "jvk_ok" not in http_url.text

    bad_key = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "meta-token",
        },
    )
    assert bad_key.status_code == 400
    assert "meta-token" not in bad_key.text


@pytest.mark.asyncio
async def test_delete_binding_is_owner_only(
    enc_key, authenticated_client, second_user_client, monkeypatch
):
    """Another user cannot disable this binding; the owner can."""
    _stub_jvconnect_account_failure(monkeypatch)
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_owner_key",
        },
    )
    assert saved.status_code == 200, saved.text
    binding_id = saved.json()["binding"]["id"]

    foreign = await second_user_client.delete(
        f"/api/agentive/channels/whatsapp/binding/{binding_id}"
    )
    assert foreign.status_code == 404

    disabled = await authenticated_client.delete(
        f"/api/agentive/channels/whatsapp/binding/{binding_id}"
    )
    assert disabled.status_code == 200
    assert disabled.json()["binding"]["enabled"] is False
    assert "jvk_owner_key" not in disabled.text


@pytest.mark.asyncio
async def test_binding_save_fails_when_encryption_is_unavailable(
    authenticated_client, monkeypatch
):
    """Refuse to store a key when credential encryption is not configured."""
    monkeypatch.setattr(
        "app.agentive.services.whatsapp_channel_binding.encryption_available",
        lambda: False,
    )
    monkeypatch.setattr(
        "app.agentive.services.whatsapp_channel_binding.encryption_unavailable_reason",
        lambda: "INTEGRAL_CREDENTIAL_ENC_KEY is not set",
    )
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_should_not_persist",
        },
    )
    assert saved.status_code == 503
    assert "jvk_should_not_persist" not in saved.text
    fetched = await authenticated_client.get("/api/agentive/channels/whatsapp/binding")
    assert fetched.json()["binding"] is None


def _stub_jvconnect_registration(
    monkeypatch, *, secret="whsec_registered", phone="109876543210"
):
    """Account and webhook registration succeed without a socket."""
    calls = {"register": []}

    async def fetch_account(*args: object, **kwargs):
        assert kwargs.get("client") is None
        return JvconnectResult(
            ok=True,
            status_code=200,
            data={
                "phone_number_id": phone,
                "display_phone_number": "+15550001111",
            },
            error="",
        )

    async def register_webhook(base_url, api_key, callback_url, *, client=None):
        assert client is None
        calls["register"].append(callback_url)
        return JvconnectResult(
            ok=True,
            status_code=200,
            data={"webhook_secret": secret},
            error="",
        )

    async def fetch_calling_settings(*args: object, **kwargs):
        return JvconnectResult(
            ok=True, status_code=200, data={"status": "DISABLED"}, error=""
        )

    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.fetch_account",
        fetch_account,
    )
    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.register_webhook",
        register_webhook,
    )
    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.fetch_calling_settings",
        fetch_calling_settings,
    )
    return calls


@pytest.mark.asyncio
async def test_put_registers_webhook_and_hides_secrets(
    enc_key, authenticated_client, monkeypatch
):
    """A mocked register stores the webhook secret and enables the channel."""
    from app.agentive.services.whatsapp_channel_binding import (
        get_whatsapp_channel_binding,
        read_webhook_secret,
    )

    calls = _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    monkeypatch.setattr(settings, "DEBUG", False)
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_test_secret_value",
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()["binding"]
    assert body["enabled"] is True
    assert body["phone_number_id"] == "109876543210"
    assert body["display_phone"] == "+15550001111"
    assert body["last_error"] == ""
    assert "api_key" not in body
    assert "webhook_secret" not in body
    assert "whsec_registered" not in saved.text
    assert "jvk_test_secret_value" not in saved.text
    assert calls["register"] == [
        "https://integral.example/api/agentive/channels/whatsapp/webhook"
    ]

    binding = await get_whatsapp_channel_binding(body["user_id"])
    assert binding is not None
    assert read_webhook_secret(binding) == "whsec_registered"

    fetched = await authenticated_client.get("/api/agentive/channels/whatsapp/binding")
    fetched_body = fetched.json()["binding"]
    assert "api_key" not in fetched_body
    assert "webhook_secret" not in fetched_body
    assert "whsec_registered" not in fetched.text
    assert "jvk_test_secret_value" not in fetched.text


@pytest.mark.asyncio
async def test_post_reregisters_the_webhook(enc_key, authenticated_client, monkeypatch):
    """Admins can point JV Connect at the current public webhook again."""
    calls = _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_test_secret_value",
        },
    )
    assert saved.status_code == 200, saved.text
    assert calls["register"] == [
        "https://integral.example/api/agentive/channels/whatsapp/webhook"
    ]
    reregistered = await authenticated_client.post(
        "/api/agentive/channels/whatsapp/binding/webhook"
    )
    assert reregistered.status_code == 200, reregistered.text
    body = reregistered.json()["binding"]
    assert body["enabled"] is True
    assert body["webhook_registered"] is True
    assert "webhook_secret" not in body
    assert "jvk_test_secret_value" not in reregistered.text
    assert calls["register"] == [
        "https://integral.example/api/agentive/channels/whatsapp/webhook",
        "https://integral.example/api/agentive/channels/whatsapp/webhook",
    ]


@pytest.mark.asyncio
async def test_reregister_reports_a_locked_callback_domain(
    enc_key, authenticated_client, monkeypatch
):
    """A locked JV Connect domain fails the reregister and leaves the line enabled."""
    _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_test_secret_value",
        },
    )
    assert saved.status_code == 200, saved.text
    locked = (
        "Callback domain is locked for this phone. Unlock it in "
        "JVConnect (My Webhooks), then re-register with the new host."
    )

    async def register_webhook(*args: object, **kwargs: object):
        return JvconnectResult(
            ok=False,
            status_code=403,
            data={"code": "callback_domain_locked"},
            error=locked,
        )

    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.register_webhook",
        register_webhook,
    )
    failed = await authenticated_client.post(
        "/api/agentive/channels/whatsapp/binding/webhook"
    )
    assert failed.status_code == 400, failed.text
    assert locked in failed.json()["message"]
    stored = (
        await authenticated_client.get("/api/agentive/channels/whatsapp/binding")
    ).json()["binding"]
    assert stored["enabled"] is True
    assert stored["last_error"] == locked


@pytest.mark.asyncio
async def test_reachability_compares_the_stored_callback_and_voice_health(
    enc_key, authenticated_client, monkeypatch
):
    """Green when the forward matches, yellow when voice answers unexpectedly."""
    _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_test_secret_value",
        },
    )
    assert saved.status_code == 200, saved.text
    expected = "https://integral.example/api/agentive/channels/whatsapp/webhook"

    async def fetch_webhook_status(*args: object, **kwargs: object):
        return JvconnectResult(
            ok=True,
            status_code=200,
            data={"forward": {"callback_url": expected}},
            error="",
        )

    async def probe_jvvoice_health(base_url: str, *, client: object = None) -> str:
        assert base_url == "https://voice.example"
        return "warn"

    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.fetch_webhook_status",
        fetch_webhook_status,
    )
    monkeypatch.setattr(
        "app.agentive.services.whatsapp_call_control.probe_jvvoice_health",
        probe_jvvoice_health,
    )
    from app.agentive.services.whatsapp_channel_binding import binding_for_workspace

    binding = await binding_for_workspace(saved.json()["binding"]["workspace_id"])
    assert binding is not None
    binding.jvvoice_base_url = "https://voice.example"
    await binding.save()

    checked = await authenticated_client.get(
        "/api/agentive/channels/whatsapp/binding/reachability"
    )
    assert checked.status_code == 200, checked.text
    assert checked.json() == {
        "webhook": {"state": "ok"},
        "voice": {"state": "warn"},
    }
    assert "jvk_test_secret_value" not in checked.text


@pytest.mark.asyncio
async def test_two_adds_cannot_replace_the_workspace_line(
    enc_key, authenticated_client, monkeypatch
):
    """Only one explicit Add may claim an empty workspace."""
    calls = _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    path = "/api/agentive/channels/whatsapp/binding"
    body = {
        "jvconnect_base_url": "https://connect.example",
        "api_key": "jvk_fixture_key",
        "expected_binding_id": None,
    }
    replies = await asyncio.gather(
        authenticated_client.put(path, json=body),
        authenticated_client.put(path, json=body),
    )
    assert sorted(reply.status_code for reply in replies) == [200, 409]
    winner = next(
        reply.json()["binding"] for reply in replies if reply.status_code == 200
    )
    stored = (await authenticated_client.get(path)).json()["binding"]
    assert stored["id"] == winner["id"]
    assert len(calls["register"]) == 1

    stale = await authenticated_client.put(
        path, json={**body, "expected_binding_id": "stale-binding"}
    )
    assert stale.status_code == 409
    assert len(calls["register"]) == 1

    updated = await authenticated_client.put(
        path, json={**body, "expected_binding_id": winner["id"]}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["binding"]["id"] == winner["id"]
    assert len(calls["register"]) == 1


@pytest.mark.asyncio
async def test_configure_cannot_replace_verified_line_with_a_different_number(
    enc_key, authenticated_client, monkeypatch
):
    """Configure keeps the verified number when the replacement phone differs."""
    calls = _stub_jvconnect_registration(monkeypatch, phone="fixture-first")
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    path = "/api/agentive/channels/whatsapp/binding"
    body = {
        "jvconnect_base_url": "https://connect.example",
        "api_key": "jvk_fixture_key",
        "expected_binding_id": None,
    }
    first = await authenticated_client.put(path, json=body)
    assert first.status_code == 200, first.text
    binding = first.json()["binding"]
    other_calls = _stub_jvconnect_registration(monkeypatch, phone="fixture-other")
    other = await authenticated_client.put(
        path, json={**body, "expected_binding_id": binding["id"]}
    )
    assert other.status_code == 409
    assert len(calls["register"]) == 1
    assert other_calls["register"] == []
    stored = (await authenticated_client.get(path)).json()["binding"]
    assert {key: stored[key] for key in binding} == binding


@pytest.mark.asyncio
async def test_late_registration_cannot_restore_a_disconnected_workspace_line(
    enc_key, authenticated_client, monkeypatch
):
    """A registration that finishes after disconnect does not restore the line."""
    _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    started, complete = asyncio.Event(), asyncio.Event()

    async def register_webhook(*args: object, **kwargs: object):
        started.set()
        await complete.wait()
        return JvconnectResult(
            ok=True, status_code=200, data={"webhook_secret": "whsec_fixture"}, error=""
        )

    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.register_webhook", register_webhook
    )
    path = "/api/agentive/channels/whatsapp/binding"
    adding = asyncio.create_task(
        authenticated_client.put(
            path,
            json={
                "jvconnect_base_url": "https://connect.example",
                "api_key": "jvk_fixture_key",
                "expected_binding_id": None,
            },
        )
    )
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        pending = (await authenticated_client.get(path)).json()["binding"]
        assert pending["enabled"] is False
        removed = await authenticated_client.delete(f"{path}/{pending['id']}")
        assert removed.status_code == 200
    finally:
        complete.set()
        result = await adding
    assert result.status_code == 409
    assert (await authenticated_client.get(path)).json()["binding"] is None


@pytest.mark.asyncio
async def test_put_without_public_url_stays_disabled_outside_debug(
    enc_key, authenticated_client, monkeypatch
):
    """An empty PUBLIC_API_BASE_URL outside DEBUG does not register a webhook."""
    calls = _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "")
    monkeypatch.setattr(settings, "DEBUG", False)
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_test_secret_value",
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()["binding"]
    assert body["enabled"] is False
    assert "PUBLIC_API_BASE_URL" in body["last_error"]
    assert calls["register"] == []
    assert "jvk_test_secret_value" not in saved.text


@pytest.mark.asyncio
async def test_second_put_updates_the_binding_and_registers(
    enc_key, authenticated_client, monkeypatch
):
    """Saving again replaces credentials and retries webhook registration."""
    from app.agentive.services.whatsapp_channel_binding import read_api_key

    calls = _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "")
    monkeypatch.setattr(settings, "DEBUG", False)
    first = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_test_secret_value",
        },
    )
    assert first.status_code == 200, first.text
    first_body = first.json()["binding"]
    assert first_body["enabled"] is False
    assert "PUBLIC_API_BASE_URL" in first_body["last_error"]

    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    second = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_replaced_secret",
        },
    )
    assert second.status_code == 200, second.text
    body = second.json()["binding"]
    assert body["id"] == first_body["id"]
    assert body["enabled"] is True
    assert body["last_error"] == ""
    assert body["api_key_last4"] == "cret"
    assert calls["register"] == [
        "https://integral.example/api/agentive/channels/whatsapp/webhook"
    ]
    assert "jvk_replaced_secret" not in second.text

    from app.agentive.services.whatsapp_channel_binding import (
        get_whatsapp_channel_binding,
    )

    stored = await get_whatsapp_channel_binding(body["user_id"])
    assert stored is not None
    assert read_api_key(stored) == "jvk_replaced_secret"


@pytest.mark.asyncio
async def test_second_admin_attaches_the_same_phone(
    enc_key, authenticated_client, second_user_client, monkeypatch
):
    """A second workspace admin with the same phone joins the existing line."""
    calls = _stub_jvconnect_registration(monkeypatch, phone="phone-shared")
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    monkeypatch.setattr(settings, "DEBUG", False)
    first = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_first_owner",
        },
    )
    assert first.status_code == 200, first.text
    first_id = first.json()["binding"]["id"]
    assert first.json()["binding"]["enabled"] is True

    second = await second_user_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_second_owner",
        },
    )
    assert second.status_code == 200, second.text
    assert second.json()["binding"]["id"] == first_id
    assert second.json()["binding"]["enabled"] is True
    assert "jvk_second_owner" not in second.text
    assert len(calls["register"]) == 1
    fetched = await second_user_client.get("/api/agentive/channels/whatsapp/binding")
    assert fetched.json()["binding"]["id"] == first_id
    assert fetched.json()["binding"]["enabled"] is True


@pytest.mark.asyncio
async def test_member_cannot_attach_a_line(enc_key, authenticated_client, monkeypatch):
    """A caller who is not an owner or admin cannot save the line."""

    async def not_admin(*args: object, **kwargs: object) -> bool:
        return False

    monkeypatch.setattr(
        "app.services.workspace_permissions.is_workspace_admin_or_owner",
        not_admin,
    )
    saved = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_member_key",
        },
    )
    assert saved.status_code == 403
    assert "jvk_member_key" not in saved.text


@pytest.mark.asyncio
async def test_a_different_phone_stays_a_separate_line(
    enc_key, authenticated_client, second_user_client, monkeypatch
):
    """A key for another phone does not join the first line."""
    phones = {"jvk_first_owner": "phone-a", "jvk_second_owner": "phone-b"}

    async def fetch_account(base_url, api_key, *, client=None):
        return JvconnectResult(
            ok=True,
            status_code=200,
            data={
                "phone_number_id": phones[api_key],
                "display_phone_number": "+15550001111",
            },
            error="",
        )

    async def register_webhook(base_url, api_key, callback_url, *, client=None):
        return JvconnectResult(
            ok=True,
            status_code=200,
            data={"webhook_secret": "whsec_registered"},
            error="",
        )

    async def fetch_calling_settings(*args: object, **kwargs):
        return JvconnectResult(
            ok=True, status_code=200, data={"status": "DISABLED"}, error=""
        )

    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.fetch_account", fetch_account
    )
    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.register_webhook", register_webhook
    )
    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.fetch_calling_settings",
        fetch_calling_settings,
    )
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    first = await authenticated_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_first_owner",
        },
    )
    second = await second_user_client.put(
        "/api/agentive/channels/whatsapp/binding",
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_second_owner",
        },
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["binding"]["id"] != second.json()["binding"]["id"]
    assert second.json()["binding"]["phone_number_id"] == "phone-b"
    still = await authenticated_client.get("/api/agentive/channels/whatsapp/binding")
    assert still.json()["binding"]["phone_number_id"] == "phone-a"


@pytest.mark.asyncio
async def test_disconnect_disables_the_line_only_after_the_last_grant(
    enc_key, test_user
):
    """One workspace can leave while another grant keeps the line enabled."""
    from app.agentive.nodes import WhatsAppChannelBinding
    from app.agentive.services.whatsapp_channel_binding import (
        create_whatsapp_channel_binding,
        disconnect_workspace_whatsapp_line,
        grant_whatsapp_line,
        granted_workspace_ids,
    )
    from app.models.edges import IS_MEMBER_OF
    from app.models.nodes import Workspace
    from app.services.app_graph import catalog_workspace
    from app.services.permissions import get_user_node
    from app.utils.time import utc_now_iso

    user_id = _user_id(test_user)
    binding = await create_whatsapp_channel_binding(
        user_id=user_id,
        jvconnect_base_url="https://connect.example",
        api_key="jvk_keep_me",
    )
    binding.enabled = True
    await binding.save()
    user = await get_user_node(user_id)
    now = utc_now_iso()
    org = await Workspace.create(
        kind="organization",
        name="Alpha Org",
        name_fold="alpha org",
        created_at=now,
        updated_at=now,
    )
    await catalog_workspace(org)
    await user.connect(org, edge=IS_MEMBER_OF, role="admin", joined_at=now)
    await grant_whatsapp_line(org.id, binding, user_id)

    from app.connectors.channel_packages import ChannelPackageRegistry
    from app.connectors.package_channels import (
        read_host_grant_for_workspace,
        register_packaged_managed_text,
    )
    from app.connectors.package_discovery import rescan, start_package_discovery

    start_package_discovery()
    register_packaged_managed_text(ChannelPackageRegistry())
    rescan()
    for workspace_id in (org.id, binding.workspace_id):
        grant = await read_host_grant_for_workspace("whatsapp", workspace_id)
        assert grant == {
            "id": binding.id,
            "edge": "USES_WHATSAPP_LINE",
            "present": True,
            "enabled": True,
        }
    reloaded = await WhatsAppChannelBinding.get(binding.id)
    assert reloaded.api_key_ciphertext == binding.api_key_ciphertext
    assert reloaded.webhook_secret_ciphertext == binding.webhook_secret_ciphertext

    await disconnect_workspace_whatsapp_line(user_id, org.id, binding.id)
    kept = await WhatsAppChannelBinding.get(binding.id)
    assert kept is not None
    assert kept.enabled is True
    assert binding.workspace_id in await granted_workspace_ids(kept)

    await disconnect_workspace_whatsapp_line(user_id, binding.workspace_id, binding.id)
    closed = await WhatsAppChannelBinding.get(binding.id)
    assert closed is not None
    assert closed.enabled is False
    assert await granted_workspace_ids(closed) == []


@pytest.mark.asyncio
async def test_managed_whatsapp_lifecycle_preserves_other_grants(
    enc_key, authenticated_client, test_user, monkeypatch
):
    """Use the registered managed endpoint to disable, enable and remove one grant."""
    from app.agentive.services.whatsapp_channel_binding import (
        binding_for_workspace,
        grant_whatsapp_line,
        workspace_line_grant_id,
    )
    from app.services.personal_workspace import ensure_personal_workspace

    calls = _stub_jvconnect_registration(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    created = await authenticated_client.post(
        "/api/workspaces", json={"name": "Managed WhatsApp lifecycle"}
    )
    workspace = created.json()["workspace"]["id"]
    personal = await ensure_personal_workspace(test_user)
    headers = {"X-Integral-Scope": f"ws:{workspace}"}
    params = {"workspace_id": workspace}
    saved = await authenticated_client.put(
        "/api/agentive/managed-channels/whatsapp/credentials",
        headers=headers,
        params=params,
        json={
            "expected_binding_id": None,
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_test_secret_value",
        },
    )
    assert saved.status_code == 200, saved.text
    connection = await binding_for_workspace(workspace)
    await grant_whatsapp_line(personal.id, connection, test_user.id)
    other = await workspace_line_grant_id(personal.id, connection.id)
    assert other
    base = "/api/agentive/managed-channels"

    async def current():
        response = await authenticated_client.get(base, headers=headers, params=params)
        assert response.status_code == 200, response.text
        return next(
            row
            for row in response.json()["channels"]
            if row["definition"]["slug"] == "whatsapp"
        )

    metadata = await authenticated_client.get(
        f"{base}/whatsapp/credentials",
        headers=headers,
        params=params,
    )
    assert metadata.status_code == 200, metadata.text
    assert metadata.json()["binding"]["id"] == connection.id
    assert "jvk_test_secret_value" not in metadata.text
    prepared = await current()
    assert prepared["state"] in {"inactive", "unavailable"} and prepared["can_enable"]
    assert calls["register"] == []
    first_change = {key: prepared[key] for key in ("provision_id", "route_epoch")}
    first_enable = await authenticated_client.put(
        f"{base}/whatsapp/enabled",
        headers=headers,
        params=params,
        json={**first_change, "enabled": True},
    )
    assert first_enable.status_code == 200, first_enable.text
    connected = await current()
    assert connected["state"] == "active"
    change = {key: connected[key] for key in ("provision_id", "route_epoch")}
    disabled = await authenticated_client.put(
        f"{base}/whatsapp/enabled",
        headers=headers,
        params=params,
        json={**change, "enabled": False},
    )
    assert disabled.status_code == 200, disabled.text
    assert not await workspace_line_grant_id(workspace, connection.id)
    assert await workspace_line_grant_id(personal.id, connection.id) == other
    stale = await authenticated_client.put(
        f"{base}/whatsapp/enabled",
        headers=headers,
        params=params,
        json={**change, "enabled": True},
    )
    assert stale.status_code == 409, stale.text
    inactive = await current()
    assert inactive["state"] == "inactive" and inactive["can_enable"]
    change["route_epoch"] = inactive["route_epoch"]
    enabled = await authenticated_client.put(
        f"{base}/whatsapp/enabled",
        headers=headers,
        params=params,
        json={**change, "enabled": True},
    )
    assert enabled.status_code == 200, enabled.text
    active = await current()
    connection = await binding_for_workspace(workspace)
    change["route_epoch"] = active["route_epoch"]
    removed = await authenticated_client.delete(
        f"{base}/whatsapp",
        headers=headers,
        params={**params, **change},
    )
    assert removed.status_code == 200, removed.text
    assert await binding_for_workspace(workspace) is None
    kept = await binding_for_workspace(personal.id)
    assert kept.id == connection.id and kept.enabled
    assert kept.api_key_ciphertext == connection.api_key_ciphertext
    assert kept.webhook_secret_ciphertext == connection.webhook_secret_ciphertext
    assert len(calls["register"]) == 1


@pytest.mark.asyncio
async def test_public_profile_assigns_only_while_the_line_is_disabled(
    enc_key, test_user, authenticated_client, monkeypatch
):
    """A disabled grant stores one public profile. An enabled line rejects a change."""
    from app.agentive.services.whatsapp_channel_binding import (
        assign_workspace_line_public_profile,
        binding_for_workspace,
        create_whatsapp_channel_binding,
        workspace_line_epoch,
        workspace_line_grant,
    )
    from app.api.errors import ResourceConflictError
    from app.services.personal_workspace import ensure_personal_workspace

    class _Record:
        def __init__(self, workspace_id: str) -> None:
            self.revision = 2
            self.workspace_id = workspace_id
            self.profiles = {
                "greeter": {
                    "published": {
                        "key": "greeter",
                        "name": "Greeter",
                        "version": 1,
                        "audience": "public",
                        "tools": [],
                        "persona": "Be brief.",
                    }
                }
            }

    async def record(workspace_id, *, create=False):
        return _Record(workspace_id)

    monkeypatch.setattr("app.agentive.services.profile_management.record", record)
    workspace = await ensure_personal_workspace(test_user)
    await create_whatsapp_channel_binding(
        user_id=_user_id(test_user),
        jvconnect_base_url="https://connect.example",
        api_key="jvk_test_secret_value",
        workspace_id=workspace.id,
    )
    binding = await binding_for_workspace(workspace.id)
    grant = await workspace_line_grant(workspace.id, binding.id)
    epoch = workspace_line_epoch(binding, grant)
    headers = {"X-Integral-Scope": f"ws:{workspace.id}"}
    params = {
        "workspace_id": workspace.id,
        "provision_id": grant.id,
        "route_epoch": epoch,
    }
    described = await authenticated_client.get(
        "/api/agentive/managed-channels/whatsapp/configuration",
        headers=headers,
        params=params,
    )
    assert described.status_code == 200, described.text
    body = described.json()
    assert body["profile_key"] is None
    assert body["editable"] is True
    assert body["eligible_profiles"] == [{"key": "greeter", "name": "Greeter"}]
    assert "Be brief." not in described.text
    assert "persona" not in body

    await assign_workspace_line_public_profile(
        _user_id(test_user),
        workspace.id,
        grant.id,
        epoch,
        2,
        "greeter",
    )
    saved = await workspace_line_grant(workspace.id, binding.id)
    assert saved.public_profile_key == "greeter"
    assert saved.revision == grant.revision + 1

    binding.enabled = True
    await binding.save()
    enabled_epoch = workspace_line_epoch(binding, saved)
    with pytest.raises(ResourceConflictError):
        await assign_workspace_line_public_profile(
            _user_id(test_user),
            workspace.id,
            saved.id,
            enabled_epoch,
            2,
            None,
        )
    unchanged = await workspace_line_grant(workspace.id, binding.id)
    assert unchanged.public_profile_key == "greeter"


@pytest.mark.asyncio
async def test_registered_line_accepts_verified_member_call(
    enc_key, authenticated_client, monkeypatch
):
    """Exercise the signed webhook with a stored line, grant, identity and thread."""
    import httpx

    from app.agentive.services import whatsapp_ingress
    from app.agentive.services.channel_identity import (
        create_channel_identity_with_otp,
        verify_channel_otp,
    )
    from app.agentive.services.whatsapp_chat_bridge import _session_id
    from app.models.nodes import ChatThread
    from app.models.whatsapp_inbound import WhatsAppInboundReceipt
    from tests.test_whatsapp_call_control import (
        _calls_payload,
        _hook_signature,
        _offer_call,
        _raw,
    )

    phone = "109876543210"
    caller = "+15551212000"
    call_id = "wacid.registered-member"
    secret = "fixture-line-secret"
    _stub_jvconnect_registration(monkeypatch, secret=secret, phone=phone)
    monkeypatch.setattr(settings, "PUBLIC_API_BASE_URL", "https://integral.example")
    monkeypatch.setattr(settings, "JVVOICE_BASE_URL", "https://voice.example")
    monkeypatch.setattr(settings, "JVVOICE_API_KEY", "fixture-voice-key")

    async def enable_calling(base_url, api_key, enabled, **kwargs):
        assert enabled
        return JvconnectResult(
            ok=True, status_code=200, data={"status": "ENABLED"}, error=""
        )

    monkeypatch.setattr(
        "app.agentive.clients.jvconnect_whatsapp.set_calling_settings", enable_calling
    )
    path = "/api/agentive/channels/whatsapp/binding"
    saved = await authenticated_client.put(
        path,
        json={
            "jvconnect_base_url": "https://connect.example",
            "api_key": "jvk_integral_fixture",
        },
    )
    assert saved.status_code == 200
    fetched = await authenticated_client.get(path)
    assert fetched.status_code == 200
    view = fetched.json()["binding"]
    enabled = await authenticated_client.put(
        path + "/calling",
        json={
            "expected_grant_id": view["calling_grant_id"],
            "expected_revision": view["calling_revision"],
            "calling_enabled": True,
        },
    )
    assert enabled.status_code == 200, enabled.text
    owner = view["user_id"]
    pending = await create_channel_identity_with_otp(owner, "whatsapp", caller)
    verified = await verify_channel_otp("whatsapp", caller, pending["otp_code"])
    assert verified["verified"]

    accepted = []
    disconnected = []

    def provider(request):
        if request.url.path.endswith("/calling/credentials"):
            return httpx.Response(
                200,
                json={"access_token": "fixture-call-token", "phone_number_id": phone},
            )
        if request.url.path == "/api/calls/disconnect":
            disconnected.append(json.loads(request.content)["whatsapp_call_id"])
            return httpx.Response(200, json={"status": "disconnected"})
        assert request.url.path == "/api/calls/accept"
        accepted.append(json.loads(request.content))
        return httpx.Response(200, json={"status": "connected"})

    receive = whatsapp_ingress.receive_whatsapp_webhook
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(provider)
    ) as provider_client:

        async def with_provider_transport(raw, signature):
            return await receive(raw, signature, http_client=provider_client)

        monkeypatch.setattr(
            whatsapp_ingress, "receive_whatsapp_webhook", with_provider_transport
        )
        raw = _raw(_calls_payload(_offer_call(id=call_id), phone_number_id=phone))
        result = await authenticated_client.post(
            "/api/agentive/channels/whatsapp/webhook",
            content=raw,
            headers={"X-JVConnect-Signature": _hook_signature(raw, secret)},
        )
        assert result.status_code == 200
        ended = _raw(
            _calls_payload(
                {"id": call_id, "from": caller, "event": "terminate"},
                phone_number_id=phone,
            )
        )
        result = await authenticated_client.post(
            "/api/agentive/channels/whatsapp/webhook",
            content=ended,
            headers={"X-JVConnect-Signature": _hook_signature(ended, secret)},
        )
        assert result.status_code == 200
    assert disconnected == [call_id]
    receipts = await WhatsAppInboundReceipt.find(
        binding_id=view["id"], meta_message_id=call_id
    )
    assert [(r.status, r.last_error) for r in receipts] == [("accepted", "")]
    assert len(accepted) == 1
    thread = await ChatThread.get(accepted[0]["session_id"])
    assert thread.user_id == owner
    assert thread.provider_session_id == _session_id(thread.workspace_id, caller)
