"""Local App notices, real native thread and disposable signer."""

import json
from dataclasses import replace

import pytest
from nacl.encoding import Base64Encoder
from nacl.signing import SigningKey

from app.models.edges import EXCLUDED_FROM
from app.models.nodes import Entry
from app.services import chat_threads
from app.services import native_app_notices as n
from app.services import synergy_observer as p
from app.services import workspace_features as features
from app.services.authorization_scope import authorization_scope
from app.services.operational_model_signature import compute_bundle_payload
from tests import test_workspace_feature as fixture
from tests import test_workspace_observer as f


async def bind(m, folder):
    """Provision a single signed authorization, distinct from workspace consent."""
    g = m.template
    t = await chat_threads.create_thread(
        user_id=g.principal,
        workspace_id=g.workspace,
        provider_id="integral_native",
        title="Dispatch review",
        agent_profile_key="staff",
    )
    bundle = folder / "notice"
    bundle.mkdir(mode=0o700)
    grant = {
        "operation": "deliver_proposal_notice_v1",
        "workspace": g.workspace,
        "app": g.app,
        "slug": g.slug,
        "profile": "staff",
        "principal": g.actor,
        "version": g.profile_version,
        "recipient": g.principal,
        "purpose": g.purpose,
        "source_tracks": [g.needs, g.offers],
        "objective": g.objective,
        "objective_revision": g.objective_revision,
        "retain_existence": True,
        "thread": t.id,
        "title": t.title,
        "expires": g.expires,
    }
    (bundle / "notice.json").write_text(json.dumps(grant))
    sk = SigningKey.generate()
    payload = compute_bundle_payload(bundle)
    (bundle / "signature.bin").write_bytes(sk.sign(payload).signature)
    auth = n.Authority(
        bundle,
        sk.verify_key.encode(encoder=Base64Encoder).decode(),
        payload.hex(),
        t.id,
        t.title,
    )
    m.template = replace(g, notice=auth)
    return t


async def enable(c, g, **settings):
    """Send explicit owner consent through the actual settings endpoint."""
    url = fixture.route(g)
    before = (await c.get(url + "?edit=true")).json()
    policy = {
        **before["policy"],
        "enabled": True,
        "needs": True,
        "offers": True,
        "suggest": True,
        "inbox": True,
        "chat": True,
        **settings,
    }
    payload = {"version": before["version"], "policy": policy}
    if policy["chat"]:
        assert (await c.put(url, json=payload)).status_code == 400
        payload["consent"] = before["chatOffer"]["consent"]
    res = await c.put(url, json=payload)
    assert res.status_code == 200, (res.status_code, res.text[:100])
    return res.json()


@pytest.mark.asyncio
async def test_notice(
    authenticated_client, test_user, second_user, second_user_client, tmp_path
):
    """Bind, commit, withhold, revoke, and never fallback after success."""
    c, d = authenticated_client, second_user_client
    m, goal = await fixture.provision(c, test_user, second_user)
    t = await bind(m, tmp_path)
    g = m.template
    features.register(g.workspace, "synergy", m)
    h = {"X-Integral-Scope": "ws:" + g.workspace}
    path = "/api/chat/threads/" + t.id
    try:
        assert g.notice.valid(g)
        assert not g.notice.valid(replace(g, existence_allowed=False))
        assert not g.notice.valid(replace(g, actor=g.principal))
        with pytest.raises(PermissionError):
            await chat_threads.append_message(thread=t, role="app", parts=[])
        await enable(c, g)
        assert m.bound.destination == "native_chat"
        b = await fixture.supply(c, m, goal)
        await f._run(g, 1)
        (msg,) = await chat_threads.list_messages(t)
        assert msg.role == "app" and not msg.parts and not msg.provider_metadata
        assert not await f._inbox(c)
        (record,) = await n.AppNotice.find({})
        assert record.actor == g.actor != g.principal and record.reviewer == g.principal
        field = fixture.route(g)
        owner_view = (await c.get(field)).json()["proposal"]
        assert owner_view["conversation"] == t.id
        reader_view = await d.get(field)
        assert reader_view.json()["proposal"]["available"] == 3
        assert t.id not in reader_view.text and "conversation" not in reader_view.text
        assert not await n.conversation_for(m.bound, g.principal, msg.id, "other")
        assert not await n.conversation_for(m.bound, g.principal, "", record.proposal)
        url = path + "/app-notices/" + msg.id
        result = await c.get(url, headers=h)
        assert result.status_code == 200 and result.json()["notice"][
            "link"
        ] == p.entry_path(b, g.offers)
        assert (await d.get(url, headers=h)).status_code in (403, 404)
        assert (await d.get(path, headers=h)).status_code in (403, 404)
        response = await d.get("/api/chat/threads", headers=h)
        assert (
            response.status_code == 200
            and t.id not in response.text
            and t.title not in response.text
        )
        from app.services.app_operations.event_outbox import (
            deliver_pending_operation_events,
        )
        from app.services.change_event_logger import (
            envelope_from_dblog,
            get_change_event_logger,
        )
        from app.services.chat_thread_event_delivery import current_chat_payload

        await deliver_pending_operation_events()
        logs = await get_change_event_logger().find_all(scope="user:" + g.principal)
        events = [
            e
            for e in logs
            if e.event_code == "chat.message.create"
            and e.log_data.get("resource_id") == t.id
        ]
        assert len(events) == 1, [e.event_code for e in logs]
        data = events[0].log_data
        assert (
            data["actor_id"] == g.actor
            and data["details"]["message_id"] == msg.id
            and "barcode" not in str(data)
        )
        event = envelope_from_dblog(events[0])
        assert await current_chat_payload(g.principal, event)
        assert await current_chat_payload(second_user.user_id, event) is None
        await m.restore()
        await f._run(g, 2)
        assert (await c.get(field)).json()["proposal"]["conversation"] == t.id
        assert len(await chat_threads.list_messages(t)) == 1 and not await f._inbox(c)
        async with authorization_scope(g.workspace, authority_mutation=True):
            await (await p.get_user_node(g.actor)).connect(
                await Entry.get(b), edge=EXCLUDED_FROM
            )
        assert (await c.get(url, headers=h)).json() == {"notice": None}
        assert t.id not in (await c.get(field)).text
        await enable(c, g, chat=False)
        await f._run(g, 3)
        assert not await f._inbox(c) and len(await chat_threads.list_messages(t)) == 1
        assert (await c.get(url, headers=h)).json() == {"notice": None}
        (g.notice.bundle / "notice.json").write_text("{}")
        assert not g.notice.valid(g)
    finally:
        features.detach(g.workspace, "synergy")


@pytest.mark.asyncio
async def test_channel_off(authenticated_client, test_user, second_user, tmp_path):
    """No delivery before enabling. A later preference change cannot interrupt again."""
    c = authenticated_client
    m, goal = await fixture.provision(c, test_user, second_user)
    t = await bind(m, tmp_path)
    g = m.template
    features.register(g.workspace, "synergy", m)
    try:
        await enable(c, g, chat=False, inbox=False)
        await fixture.supply(c, m, goal)
        await f._run(g, 1)
        assert not await chat_threads.list_messages(t) and not await f._inbox(c)
        await enable(c, g)
        await f._run(g, 2)
        assert len(await chat_threads.list_messages(t)) == 1
        await enable(c, g, chat=False, inbox=True)
        assert t.id not in (await c.get(fixture.route(g))).text
        await f._run(g, 3)
        assert len(await chat_threads.list_messages(t)) == 1 and not await f._inbox(c)
        assert len(await p.ObserverInterruption.find({})) == 1
    finally:
        features.detach(g.workspace, "synergy")


@pytest.mark.asyncio
async def test_denied_source(authenticated_client, test_user, second_user, tmp_path):
    """A revoked reference, a near miss and an unlinked exact offer remain quiet."""
    c = authenticated_client
    m, goal = await fixture.provision(c, test_user, second_user)
    t = await bind(m, tmp_path)
    g = m.template
    features.register(g.workspace, "synergy", m)
    try:
        await enable(c, g)
        b = await fixture.supply(c, m, goal)
        await fixture.supply(c, m, goal, units=1)
        await f.seed(c, g)
        async with authorization_scope(g.workspace, authority_mutation=True):
            await (await p.get_user_node(g.actor)).connect(
                await Entry.get(b), edge=EXCLUDED_FROM
            )
        await f._run(g, 1)
        assert not await chat_threads.list_messages(t) and not await f._inbox(c)
        assert not await p.SynergyProposal.find({}) and not await n.AppNotice.find({})
    finally:
        features.detach(g.workspace, "synergy")


@pytest.mark.asyncio
async def test_changed_offer_has_no_stale_chat_link(
    authenticated_client, test_user, second_user, tmp_path
):
    """A still-compatible correction must not inherit the old message authority."""
    c = authenticated_client
    m, goal = await fixture.provision(c, test_user, second_user)
    t = await bind(m, tmp_path)
    g = m.template
    features.register(g.workspace, "synergy", m)
    try:
        await enable(c, g)
        offer = await fixture.supply(c, m, goal)
        await f._run(g, 1)
        (msg,) = await chat_threads.list_messages(t)
        field = fixture.route(g)
        assert (await c.get(field)).json()["proposal"]["conversation"] == t.id
        await f.request(
            c,
            "PUT",
            "entries/" + offer,
            custom_fields={
                "dispatch": "D7",
                "equipment_available": "barcode reader",
                "units": 4,
            },
        )
        assert (await c.get(field)).json()["proposal"] is None
        await f._run(g, 2)
        current = (await c.get(field)).json()["proposal"]
        assert current["available"] == 4 and "conversation" not in current
        url = f"/api/chat/threads/{t.id}/app-notices/{msg.id}"
        headers = {"X-Integral-Scope": "ws:" + g.workspace}
        assert (await c.get(url, headers=headers)).json() == {"notice": None}
        assert len(await chat_threads.list_messages(t)) == 1
        assert not await f._inbox(c)
    finally:
        features.detach(g.workspace, "synergy")
