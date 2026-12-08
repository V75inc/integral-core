"""Quiet status reaches only the current relay without starting any response."""

from unittest.mock import AsyncMock

import pytest

from app.api.errors import InsufficientPermissionsError
from app.services import native_voice
from app.services.native_voice_thread_status import VoiceThreadStatus
from tests.test_native_voice import Browser, Provider

pytestmark = [pytest.mark.asyncio, pytest.mark.smoke]


def relay(reader, check=None):
    service = native_voice.VoiceRelay(
        Browser(),
        Provider(),
        native_voice.VoiceScope(
            "private-person", "private-workspace", "private-profile", "private-thread"
        ),
        check=check or AsyncMock(),
        thread_status=reader,
    )
    service.ready = True
    return service


async def test_status_feed_is_quiet_and_dedupes_same_snapshot():
    initial = VoiceThreadStatus(typed_turn="finished", awaiting=1)
    applied = VoiceThreadStatus(typed_turn="finished", applied=1)
    reader = AsyncMock(
        side_effect=[
            (initial, ("private-proof",)),
            (initial, ("private-proof",)),
            (applied, ()),
        ]
    )
    service = relay(reader)
    for _ in range(3):
        await service._sync_thread_status()
    assert service.upstream.outbox.qsize() == 2
    pending, completed = [service.upstream.outbox.get_nowait() for _ in range(2)]
    for update in (pending, completed):
        assert update["type"] == "conversation.item.create"
        assert update["item"]["role"] == "system"
        entry = update["item"]["content"][0]
        assert (
            entry["type"] == "input_text"
            and "do not proactively speak" in entry["text"]
        )
        assert "private-" not in str(update)
    assert "1 awaiting review" in pending["item"]["content"][0]["text"]
    assert "1 applied" in completed["item"]["content"][0]["text"]
    assert service.browser.outbox.empty()
    assert reader.await_args_list[0].args == (
        "private-person",
        "private-workspace",
        "private-thread",
        (),
    )
    assert reader.await_args_list[1].args[-1] == ("private-proof",)
    assert service.check.await_count == 2


async def test_status_feed_drops_interrupted_or_unauthorized_update():
    current = VoiceThreadStatus(awaiting=1)
    service = relay(AsyncMock())

    async def late(*_scope):
        await service._interrupt()
        return current, ()

    service.thread_status = late
    await service._sync_thread_status()
    assert service.upstream.outbox.empty()
    assert await service.browser.outbox.get() == {"type": "flush"}

    service.thread_status = AsyncMock(return_value=(current, ()))
    service.check.side_effect = InsufficientPermissionsError("Lost access")
    with pytest.raises(InsufficientPermissionsError):
        await service._sync_thread_status()
    assert service.upstream.outbox.empty()


async def test_status_feed_remains_silent_while_provider_is_speaking_and_caps_updates(
    monkeypatch,
):
    monkeypatch.setattr(native_voice, "MAX_THREAD_STATUS_UPDATES", 2)
    reader = AsyncMock(
        side_effect=[
            (VoiceThreadStatus(awaiting=1), ()),
            (VoiceThreadStatus(applied=1), ()),
        ]
    )
    service = relay(reader)
    service.response_generation = "provider-response"
    await service._sync_thread_status()
    reader.assert_not_awaited()
    service.response_generation = None
    for _ in range(3):
        await service._sync_thread_status()
    assert reader.await_count == 2
    service.upstream.outbox.get_nowait()
    assert "has reached its limit" in str(service.upstream.outbox.get_nowait())
    assert service.upstream.outbox.empty() and service.browser.outbox.empty()


async def test_rejected_optional_context_does_not_end_voice():
    import asyncio

    from tests.test_native_voice import event

    service = relay(AsyncMock(return_value=(VoiceThreadStatus(awaiting=1), ())))
    await service._sync_thread_status()
    sent = service.upstream.outbox.get_nowait()
    reader = asyncio.create_task(service._read_provider())
    try:
        await service.upstream.inbox.put(
            {"type": "error", "error": {"event_id": sent["event_id"]}}
        )
        await service.upstream.inbox.put(
            {"type": "response.created", "response": {"id": "ordinary"}}
        )
        await service.upstream.inbox.put(
            {
                "type": "response.output_audio.delta",
                "response_id": "ordinary",
                "delta": "AAE=",
            }
        )
        assert await event(service.browser.outbox) == b"\x00\x01"
        assert service.thread_status_updates == native_voice.MAX_THREAD_STATUS_UPDATES
        assert service.upstream.outbox.empty()
    finally:
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)


async def test_pending_review_transition_queues_one_verified_announcement():
    """A GUI decision wakes speech only for a previously observed proposal."""
    from app.services.native_voice_thread_status import _ReviewProof

    proof = _ReviewProof(
        ("private-person", "private-workspace", "private-thread"),
        "private-token",
        "create_entry",
        "intent",
        "hash",
    )
    pending = VoiceThreadStatus(awaiting=1, outcomes=((proof, "awaiting"),))
    applied = VoiceThreadStatus(applied=1, outcomes=((proof, "applied"),))
    service = relay(
        AsyncMock(
            side_effect=[(pending, (proof,)), (applied, (proof,)), (applied, (proof,))]
        )
    )
    await service._sync_thread_status()
    assert not service.peer_readouts
    await service._sync_thread_status()
    assert list(service.peer_readouts.values()) == ["Your approved change was applied."]
    await service._sync_thread_status()
    assert len(service.peer_readouts) == 1
    assert "private-token" not in str(service.peer_readouts)


async def test_series_successes_wait_then_coalesce_and_preserve_failure():
    from app.services.native_voice_thread_status import _ReviewProof

    scope = ("private-person", "private-workspace", "private-thread")
    proofs = tuple(
        _ReviewProof(scope, f"token-{n}", "create_entry", "intent", "hash")
        for n in range(10)
    )
    service = relay(AsyncMock())
    service._observe_review_outcomes(VoiceThreadStatus(awaiting=10))
    for count in range(1, 10):
        service._observe_review_outcomes(
            VoiceThreadStatus(
                awaiting=10 - count,
                outcomes=tuple((p, "applied") for p in proofs[:count]),
            )
        )
        assert service._next_peer_delivery() is None
    service._observe_review_outcomes(
        VoiceThreadStatus(
            awaiting=0,
            outcomes=tuple((p, "applied") for p in proofs),
        )
    )
    peer, text, members = service._next_peer_delivery()
    assert len(members) == 10 and "10 approved changes were applied" in text
    assert peer == members[0]

    async def read(*args):
        assert args[:3] == scope and len(args[3]) <= 8
        return VoiceThreadStatus(outcomes=tuple((p, "applied") for p in args[3])), ()

    service.thread_status = AsyncMock(side_effect=read)
    assert await service._verify_review_delivery(members)
    assert service.thread_status.await_count == 2

    # Recheck before audio: one changed proof invalidates the group rather
    # than speaking an unverified count; the next pass can regroup the rest.
    async def changed(*args):
        return (
            VoiceThreadStatus(
                outcomes=tuple(
                    (p, "failed" if p == proofs[2] else "applied") for p in args[3]
                )
            ),
            (),
        )

    service.thread_status = AsyncMock(side_effect=changed)
    assert not await service._verify_review_delivery(members)
    assert len(service._next_peer_delivery()[2]) == 9
    # A genuine application blocker must not wait behind routine successes.
    failure = _ReviewProof(scope, "failed", "create_entry", "intent", "hash")
    service._observe_review_outcomes(
        VoiceThreadStatus(awaiting=1, outcomes=((failure, "failed"),))
    )
    _, text, members = service._next_peer_delivery()
    assert len(members) == 1 and "reported an error" in text


async def test_partial_series_eventually_reports_only_verified_success(monkeypatch):
    from app.services.native_voice_thread_status import _ReviewProof

    now = [100.0]
    monkeypatch.setattr(native_voice, "monotonic", lambda: now[0])
    service = relay(AsyncMock())
    proof = _ReviewProof(
        ("private-person", "private-workspace", "private-thread"),
        "one",
        "create_entry",
        "intent",
        "hash",
    )
    service._observe_review_outcomes(VoiceThreadStatus(awaiting=2))
    service._observe_review_outcomes(
        VoiceThreadStatus(awaiting=1, outcomes=((proof, "applied"),))
    )
    assert service._next_peer_delivery() is None
    now[0] += native_voice.REVIEW_SUCCESS_QUIET_SECONDS
    assert service._next_peer_delivery()[1] == "Your approved change was applied."


async def test_grouped_peer_audio_rechecks_and_consumes_all_members(monkeypatch):
    import asyncio

    from app.services.native_voice_thread_status import _ReviewProof
    from tests.test_native_voice import event
    from tests.test_native_voice_peer_conversation import _audio

    scope = ("private-person", "private-workspace", "private-thread")
    proofs = tuple(
        _ReviewProof(scope, f"token-{n}", "create_entry", "intent", "hash")
        for n in range(3)
    )

    async def read(*args):
        assert args[:3] == scope
        assert args[3] == proofs
        return VoiceThreadStatus(outcomes=tuple((p, "applied") for p in proofs)), ()

    service = relay(AsyncMock(side_effect=read))
    monkeypatch.setattr(native_voice, "RESULT_IDLE_SECONDS", 0)
    monkeypatch.setattr(native_voice, "RESULT_POLL_SECONDS", 0.01)
    service._observe_review_outcomes(VoiceThreadStatus(awaiting=3))
    service._observe_review_outcomes(
        VoiceThreadStatus(
            awaiting=1, outcomes=tuple((p, "applied") for p in proofs[:2])
        )
    )
    watch = asyncio.create_task(service._watch_results())
    reader = asyncio.create_task(service._read_provider())
    try:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(service.upstream.outbox.get(), 0.06)
        service._observe_review_outcomes(
            VoiceThreadStatus(outcomes=tuple((p, "applied") for p in proofs))
        )
        frame = await event(service.upstream.outbox)
        assert "3 approved changes were applied" in frame["response"]["instructions"]
        await _audio(service.upstream, service.browser, "batch", frame)
        await asyncio.sleep(0.03)
        assert not service.peer_readouts
        assert service.protocol_counts["peer_readout_sent"] == 1
        assert service.thread_status.await_count >= 2
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(service.upstream.outbox.get(), 0.06)
    finally:
        watch.cancel()
        reader.cancel()
        await asyncio.gather(watch, reader, return_exceptions=True)


def test_review_tool_distinguishes_plan_followthrough_from_exact_staged_change():
    review = next(
        tool
        for tool in native_voice._REALTIME_TOOLS
        if tool["name"] == native_voice.REQUEST_REVIEW
    )
    description = review["description"]
    assert "exact pending staged change" in description
    assert "Do not use this for an App design" in description
    assert "delegate_integral_action" in description
    assert "ordinary review and authorization checks" in description
    assert "Never infer a decision from ambiguous assent" in description
