"""Provider-aware finite browser calls, without paid providers or wall-clock waits."""

import asyncio
import base64
from unittest.mock import AsyncMock

import pytest

from app.services import native_voice as voice
from app.services.native_live_voice_relay import NativeLiveVoiceRelay
from app.services.openai_voice_protocol import OpenAILiveSession
from tests.test_native_voice import Browser, Provider, event
from tests.test_openai_voice_protocol import FakeSocket, started


@pytest.mark.asyncio
async def test_provider_expiry_can_only_shorten_monotonic_budget(monkeypatch):
    """Provider metadata can shorten but cannot extend a call."""
    relay = voice.VoiceRelay(Browser(), Provider(), voice.VoiceScope("p", "w", "", "t"))
    monkeypatch.setattr(voice, "time", lambda: 1000.0)
    relay._start_call_budget(voice.BROWSER_REALTIME_CALL_SECONDS)
    before = relay.call_deadline_at
    relay._observe_call_expiry(1000 + 600)
    assert relay.call_deadline_at < before
    assert relay.call_deadline_at - asyncio.get_running_loop().time() == pytest.approx(
        585, abs=0.1
    )
    short = relay.call_deadline_at
    relay._observe_call_expiry(1000 + 3600)
    relay._observe_call_expiry(True)
    relay._observe_call_expiry("1001")
    assert relay.call_deadline_at == short


@pytest.mark.asyncio
async def test_warning_waits_for_quiet_and_never_repeats(monkeypatch):
    """Show the notice at deadline lead and defer speech until quiet."""
    relay = voice.VoiceRelay(
        Browser(), Provider(), voice.VoiceScope("p", "w", "", "t"), check=AsyncMock()
    )
    relay.ready = True
    relay.speaking = True
    monkeypatch.setattr(voice, "CALL_WARNING_POLL_SECONDS", 0.01)
    monkeypatch.setattr(voice, "RESULT_IDLE_SECONDS", 0)
    relay._speak_result = AsyncMock()
    relay._start_call_budget(0.4)
    task = asyncio.create_task(relay._watch_call_duration())
    try:
        warning = await event(relay.browser.outbox)
        assert warning["type"] == "call_limit_warning"
        assert "hang up and start a new call" in warning["message"]
        relay._speak_result.assert_not_awaited()
        relay.speaking = False
        await asyncio.wait_for(relay.end_requested.wait(), 1)
        relay._speak_result.assert_awaited_once()
        assert relay.end_reason == "duration"
        assert relay.protocol_counts["duration_warning_attempted"] == 1
        assert relay.browser.outbox.empty()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_explicit_end_does_not_let_budget_watcher_win_graceful_drain():
    """Keep the normal end worker authoritative on explicit hangup."""
    relay = voice.VoiceRelay(Browser(), Provider(), voice.VoiceScope("p", "w", "", "t"))
    relay._start_call_budget(0.04)
    task = asyncio.create_task(relay._watch_call_duration())
    relay._request_call_end()
    try:
        await asyncio.sleep(0.06)
        assert not task.done()
        assert relay.end_reason == "explicit"
        assert relay.protocol_counts["duration_limit_reached"] == 0
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_live_passes_expiry_and_shortens_updates_only():
    """Use the startup and valid same-session shorter expiry."""
    socket = FakeSocket()
    socket.enqueue(started(expires_at=4000))
    session = OpenAILiveSession(socket, "gpt-live-1.1")
    await session.start(voice="marin", instructions="test")
    assert session.expires_at == 4000
    socket.enqueue(
        {
            "type": "session.updated",
            "session": {"id": "live-synthetic", "expires_at": 3500},
        }
    )
    await session.receive()
    assert session.expires_at == 3500
    socket.enqueue(
        {
            "type": "session.updated",
            "session": {"id": "live-synthetic", "expires_at": 4500},
        }
    )
    await session.receive()
    assert session.expires_at == 3500
    socket.enqueue(
        {"type": "session.updated", "session": {"id": "other", "expires_at": 1000}}
    )
    await session.receive()
    assert session.expires_at == 3500


@pytest.mark.asyncio
async def test_live_short_duration_warns_on_existing_model_channel_and_gracefully_closes(
    monkeypatch,
):
    """Exercise real Live media lifecycle with a synthetic provider."""
    socket, browser = FakeSocket(), Browser()
    socket.enqueue(started(expires_at=9999))
    session = OpenAILiveSession(socket, "gpt-live-1.1")
    relay = NativeLiveVoiceRelay(
        browser,
        session,
        voice.VoiceScope("p", "w", "", "same-thread"),
        check=AsyncMock(),
    )
    monkeypatch.setattr(voice, "RESULT_IDLE_SECONDS", 0)
    monkeypatch.setattr(voice, "CALL_WARNING_POLL_SECONDS", 0.01)
    monkeypatch.setattr(voice, "time", lambda: 9983.2)  # 0.8s before safety deadline
    relay._watch_peer_conversation = AsyncMock(side_effect=asyncio.Event().wait)
    relay._watch_authority = AsyncMock(side_effect=asyncio.Event().wait)
    # The real commentary transport receives simulated provider acknowledgment,
    # transcript and voiced PCM (not a paid provider call).
    relay._can_announce_result = lambda: not relay.speaking and not relay.closing
    relay._input_clock.set()
    task = asyncio.create_task(relay.run())
    try:
        assert (await event(browser.outbox))["thread_id"] == "same-thread"
        warning = await event(browser.outbox)
        assert warning["type"] == "call_limit_warning"
        async with asyncio.timeout(2):
            while not any(
                f["type"] == "session.commentary.append" for f in socket.sent
            ):
                await asyncio.sleep(0.005)
        sent = [f for f in socket.sent if f["type"] == "session.commentary.append"]
        assert len(sent) == 1 and "hang up and start a new call" in str(sent[0])
        socket.enqueue(
            {
                "type": "session.commentary.appended",
                "client_event_id": sent[0]["event_id"],
                "end_ms": 1000,
            }
        )
        socket.enqueue(
            {
                "type": "session.output_transcript.delta",
                "event_id": "warning-transcript",
                "start_ms": 1000,
                "end_ms": 1100,
                "delta": "This call is nearing its time limit. Please start a new call.",
            }
        )
        pcm = b"\xff\x7f" * 2400
        socket.enqueue(
            {
                "type": "session.output_audio.delta",
                "delta": base64.b64encode(pcm).decode(),
            }
        )
        assert await event(browser.outbox) == pcm
        assert (await event(browser.outbox)) == {
            "type": "call_ending",
            "reason": "duration",
        }
        async with asyncio.timeout(2):
            while not any(f["type"] == "session.close" for f in socket.sent):
                await asyncio.sleep(0.005)
        socket.enqueue(
            {
                "type": "session.closed",
                "reason": "close_requested",
                "session": {"id": "live-synthetic"},
                "usage": {},
            }
        )
        assert await event(browser.outbox) == {
            "type": "call_ended",
            "reason": "duration",
        }
        await asyncio.wait_for(task, 2)
        assert relay.scope.thread == "same-thread"
        assert sum(f["type"] == "session.close" for f in socket.sent) == 1
        assert sum(f["type"] == "session.commentary.append" for f in socket.sent) == 1
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_live_review_batch_consumes_all_verified_members_once():
    """Keep prior review series coalescing intact on Live transport."""
    from app.services.native_voice_thread_status import VoiceThreadStatus, _ReviewProof

    relay = NativeLiveVoiceRelay(
        Browser(),
        OpenAILiveSession(FakeSocket(), "gpt-live-1.1"),
        voice.VoiceScope("p", "w", "", "t"),
        check=AsyncMock(),
    )
    proofs = tuple(
        _ReviewProof(("p", "w", "t"), f"proof-{i}", "create_entry", "intent", "hash")
        for i in range(3)
    )
    relay._observe_review_outcomes(VoiceThreadStatus(awaiting=3))
    relay._observe_review_outcomes(
        VoiceThreadStatus(outcomes=tuple((p, "applied") for p in proofs))
    )
    key, text, members = relay._next_peer_delivery()
    relay.review_delivery_members = members
    relay.thread_status = AsyncMock(
        return_value=(
            VoiceThreadStatus(outcomes=tuple((p, "applied") for p in proofs)),
            proofs,
        )
    )
    relay._append = AsyncMock(return_value=True)
    await relay._speak_result(relay.generation, result=text, peer_key=key)
    assert not relay.peer_readouts
    assert not relay.review_readouts
    assert relay._next_peer_delivery() is None
    relay._append.assert_awaited_once()
    assert "3 approved changes were applied" in relay._append.call_args.args[0]


@pytest.mark.asyncio
async def test_realtime_warning_uses_existing_provider_and_normal_end(monkeypatch):
    """Confirm one tool-free warning enters real Realtime speech framing."""
    from types import SimpleNamespace

    browser, provider = Browser(), Provider()
    relay = voice.VoiceRelay(
        browser,
        provider,
        voice.VoiceScope("p", "w", "", "thread"),
        check=AsyncMock(return_value=SimpleNamespace(id="thread")),
    )
    monkeypatch.setattr(voice, "BROWSER_REALTIME_CALL_SECONDS", 0.8)
    monkeypatch.setattr(voice, "CALL_WARNING_POLL_SECONDS", 0.01)
    monkeypatch.setattr(voice, "RESULT_IDLE_SECONDS", 0)
    monkeypatch.setattr(voice, "END_FAREWELL_SECONDS", 0.05)
    monkeypatch.setattr(voice, "END_PLAYBACK_SECONDS", 0.05)
    relay.conversation_baselined.set()
    relay._seed_conversation_history = AsyncMock()
    relay._poll_review_outcomes = AsyncMock()
    relay._watch_authority = AsyncMock(side_effect=asyncio.Event().wait)
    relay._watch_peer_conversation = AsyncMock(side_effect=asyncio.Event().wait)
    task = asyncio.create_task(relay.run())
    try:
        assert (await event(provider.outbox))["type"] == "session.update"
        await provider.inbox.put({"type": "session.updated", "session": {}})
        assert (await event(browser.outbox))["thread_id"] == "thread"
        assert (await event(browser.outbox))["type"] == "call_limit_warning"
        warning = await event(provider.outbox)
        assert warning["type"] == "response.create"
        assert warning["response"]["tool_choice"] == "none"
        assert "hang up and start a new call" in warning["response"]["instructions"]
        await provider.inbox.put(
            {
                "type": "response.created",
                "response": {
                    "id": "warning",
                    "metadata": warning["response"]["metadata"],
                },
            }
        )
        await provider.inbox.put(
            {
                "type": "response.output_audio.delta",
                "response_id": "warning",
                "delta": "AAE=",
            }
        )
        assert await event(browser.outbox) == b"\x00\x01"
        await provider.inbox.put(
            {
                "type": "response.done",
                "response": {"id": "warning", "status": "completed"},
            }
        )
        assert await event(browser.outbox) == {
            "type": "call_ending",
            "reason": "duration",
        }
        while True:
            frame = await event(browser.outbox)
            if frame.get("type") == "call_ended":
                assert frame["reason"] == "duration"
                break
        await asyncio.wait_for(task, 2)
        assert relay.protocol_counts["duration_warning_attempted"] == 1
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_duration_ends_endpoint_without_cancelling_admitted_work(monkeypatch):
    """The duration end uses the same endpoint cleanup as explicit hangup."""
    from types import SimpleNamespace

    from app.agentive.api import native_voice as endpoint
    from app.agentive.services import work_items
    from app.services import chat_turn_submissions
    from tests.test_native_voice_completion import _send_tool
    from tests.test_native_voice_endpoint_delivery import (
        _EndpointBrowser,
        _patch_endpoint,
    )

    browser, provider = _EndpointBrowser(), Provider()
    _patch_endpoint(monkeypatch, provider)
    submit = AsyncMock(
        return_value=SimpleNamespace(
            work_item_id="resident-work", message_id="accepted"
        )
    )
    monkeypatch.setattr(chat_turn_submissions, "submit_chat_turn", submit)
    monkeypatch.setattr(
        voice, "_delegated_status", AsyncMock(return_value=("running", None))
    )
    monkeypatch.setattr(voice, "BROWSER_REALTIME_CALL_SECONDS", 0.8)
    monkeypatch.setattr(voice, "END_FAREWELL_SECONDS", 0.05)
    monkeypatch.setattr(voice, "END_PLAYBACK_SECONDS", 0.05)
    cancel = AsyncMock()
    monkeypatch.setattr(work_items, "cancel_work_item", cancel)
    task = asyncio.create_task(endpoint.native_voice(browser))
    try:
        await event(provider.outbox)
        await provider.inbox.put({"type": "session.updated"})
        assert (await event(browser.outbox))["type"] == "ready"
        await _send_tool(provider, "submit", "work")
        assert "accepted" in (await event(provider.outbox))["item"]["output"]
        while True:
            frame = await event(browser.outbox)
            if isinstance(frame, dict) and frame.get("type") == "call_ended":
                assert frame["reason"] == "duration"
                break
        await asyncio.wait_for(task, 2)
        submit.assert_awaited_once()
        cancel.assert_not_awaited()
        provider.close.assert_awaited_once()
        assert "caller" not in endpoint._active_calls
    finally:
        if not task.done():
            await browser.inbox.put({"type": "websocket.disconnect"})
            await task
