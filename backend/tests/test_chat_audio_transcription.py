"""Ordinary, authorized chat audio upload through the stored-file speech tool.

Uses isolated disk/graph storage, an explicit test scanner and a batch-provider
double. No channel admission, production scanner or speech accuracy is implied.
"""

from __future__ import annotations

import io
import wave

import pytest
from jvspatial.storage import create_storage
from starlette.datastructures import Headers, UploadFile

from app.agentive.services.speech import service as speech_service
from app.agentive.services.speech.base import SttProviderCapabilities, Transcript
from app.agentive.services.speech.rate_limit import reset_rate_limits
from app.api.attachments import _persist_uploaded_chat_file
from app.services import attachment_storage, chat_attachment_upload, chat_threads
from app.services.attachment_scanner import AttachmentScanner, ScanResult
from app.services.model_credential_resolver import SpeechCredential


def _wav(*, silent: bool) -> bytes:
    """A small, valid mono PCM WAV (tone-free silence or a simple test signal)."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        samples = bytes(32) if silent else b"\x00\x00\x00\x10" * 8
        audio.writeframes(samples * 1000)
    return buffer.getvalue()


@pytest.fixture
def local_audio(monkeypatch, tmp_path):
    calls = []
    scans = []
    status = {"verdict": "clean", "no_words": ""}
    reset_rate_limits()
    storage = attachment_storage.AttachmentStorageService(
        create_storage(
            "local",
            root_dir=str(tmp_path / "audio-files"),
            allowed_mime_types=attachment_storage._storage_allowed_mime_types(),
            create_root=True,
        )
    )
    monkeypatch.setattr(attachment_storage, "_ATTACHMENT_STORAGE_SERVICE", storage)

    class FixtureScanner(AttachmentScanner):
        name = "fixture-scanner"

        async def scan(self, *, content, mime_type, filename):
            scans.append((content, mime_type, filename))
            return ScanResult(status=status["verdict"], engine=self.name)

    monkeypatch.setattr(
        chat_attachment_upload, "get_attachment_scanner", FixtureScanner
    )

    class FixtureBatchProvider:
        capabilities = SttProviderCapabilities(
            streaming=False,
            batch=True,
            max_batch_bytes=2 * 1024 * 1024,
            batch_mime_types=frozenset({"audio/wav", "audio/x-wav"}),
        )

        async def transcribe(self, ctx, audio, *, mime_type, filename, opts):
            calls.append((audio, mime_type, filename, opts.language))
            with wave.open(io.BytesIO(audio), "rb") as recording:
                frames = recording.readframes(recording.getnframes())
            return Transcript(
                provider="fixture",
                model="fixture-batch",
                text=status["no_words"] if not any(frames) else "Please send a quote.",
                language="en",
            )

    async def resolve(workspace_id, *, touch=True):
        assert workspace_id == "ws-audio"
        return SpeechCredential(
            provider="fixture",
            model="fixture-batch",
            api_key="fixture-only",
            source="byok",
        )

    monkeypatch.setattr(speech_service, "resolve_speech_credential", resolve)
    monkeypatch.setattr(
        speech_service, "get_stt_provider", lambda _: FixtureBatchProvider()
    )
    yield storage, calls, scans, status
    reset_rate_limits()


async def _upload(thread, audio):
    return await _persist_uploaded_chat_file(
        thread=thread,
        user_id="u-audio",
        file=UploadFile(
            file=io.BytesIO(audio),
            filename="message.wav",
            headers=Headers({"content-type": "audio/wav"}),
        ),
    )


async def _thread():
    return await chat_threads.create_thread(
        user_id="u-audio", provider_id="integral_native", workspace_id="ws-audio"
    )


async def _text(attachment_id):
    return await speech_service.transcribe_attachment_for_agent(
        user_id="u-audio",
        attachment_id=attachment_id,
        workspace_id="ws-audio",
        language="en",
    )


@pytest.mark.asyncio
async def test_valid_audio_upload_dedup_and_transcript(local_audio):
    _, calls, scans, _ = local_audio
    thread = await _thread()
    audio = _wav(silent=False)
    upload = await _upload(thread, audio)
    duplicate = await _upload(thread, audio)
    attachment = upload["attachment"]
    assert duplicate["attachment"]["id"] == attachment["id"]
    assert duplicate["deduplicated"] is True
    assert len(scans) == 1
    assert attachment["scan_status"] == "clean"
    transcript = await _text(attachment["id"])
    assert transcript["text"] == "Please send a quote."
    assert transcript["content_untrusted"] is True
    assert len(calls) == 1
    assert calls[0][0] == audio
    assert calls[0][3] == "en"


@pytest.mark.asyncio
@pytest.mark.parametrize("no_words", ["", " \t\n "])
async def test_silent_upload_has_clear_fallback(local_audio, no_words):
    _, calls, scans, status = local_audio
    status["no_words"] = no_words
    thread = await _thread()
    upload = await _upload(thread, _wav(silent=True))
    result = await _text(upload["attachment"]["id"])
    assert result["error"] == "empty_transcript"
    assert "text" not in result
    assert len(scans) == len(calls) == 1


@pytest.mark.asyncio
async def test_rejected_recording_never_reaches_batch_provider(local_audio):
    _, calls, scans, status = local_audio
    status["verdict"] = "blocked"
    thread = await _thread()
    upload = await _upload(thread, _wav(silent=False))
    with pytest.raises(ValueError, match="Attachment not found"):
        await _text(upload["attachment"]["id"])
    assert len(scans) == 1
    assert calls == []
