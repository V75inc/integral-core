"""ClamAV adapter tests with a disposable Unix socket, no malware or clamd."""

import asyncio
import struct
import tempfile
from pathlib import Path

import pytest

from app.api.errors import ServiceUnavailableError
from app.config import settings
from app.services.attachment_scanner import (
    SCAN_STATUS_BLOCKED,
    SCAN_STATUS_CLEAN,
    SCAN_STATUS_FAILED,
    ClamAVScanner,
    get_attachment_scanner,
    reset_for_testing,
    scan_for_publication,
)


@pytest.fixture
def socket_path():
    # macOS limits Unix socket paths to 103 bytes; pytest temp roots can be long.
    with tempfile.TemporaryDirectory(prefix="core-scan-", dir="/tmp") as temp:
        yield str(Path(temp) / "clamd.sock")


async def _receive_upload(reader):
    command = await reader.readuntil(b"\0")
    chunks = []
    while size := struct.unpack("!I", await reader.readexactly(4))[0]:
        chunks.append(await reader.readexactly(size))
    return command, chunks


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        (b"stream: OK\0", SCAN_STATUS_CLEAN),
        (b"stream: Test.Signature FOUND\0", SCAN_STATUS_BLOCKED),
        (b"INSTREAM size limit exceeded. ERROR\0", SCAN_STATUS_FAILED),
        (b"stream: OK", SCAN_STATUS_FAILED),
        (b"stream: OK\0another reply\0", SCAN_STATUS_FAILED),
        (b"stream: " + b"x" * 5000 + b"\0", SCAN_STATUS_FAILED),
    ],
    ids=["clean", "blocked", "daemon-error", "truncated", "extra", "oversize"],
)
@pytest.mark.asyncio
async def test_clamd_framing_and_verdicts(socket_path, reply, status):
    received = asyncio.get_running_loop().create_future()
    upload = b"fixture content\0" * 9000

    async def scanner_daemon(reader, writer):
        try:
            received.set_result(await _receive_upload(reader))
            writer.write(reply)
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    scanner = ClamAVScanner(socket_path=socket_path, timeout_seconds=2)
    async with await asyncio.start_unix_server(scanner_daemon, socket_path):
        verdict = await scanner.scan(
            content=upload, mime_type="text/plain", filename="not-sent.txt"
        )
        command, chunks = await asyncio.wait_for(received, timeout=1)

    assert command == b"zINSTREAM\0"
    assert len(chunks) > 1
    assert b"".join(chunks) == upload
    assert verdict.status == status
    assert verdict.engine == "clamav"
    assert "Test.Signature" not in verdict.message


@pytest.mark.asyncio
async def test_unavailable_clamd_prevents_publication(socket_path, monkeypatch):
    monkeypatch.setattr(settings, "ATTACHMENT_SCANNER", "clamav")
    monkeypatch.setattr(settings, "ATTACHMENT_CLAMD_SOCKET", socket_path)
    reset_for_testing()
    try:
        scanner = get_attachment_scanner()
        assert isinstance(scanner, ClamAVScanner)
        with pytest.raises(ServiceUnavailableError, match="screening did not complete"):
            await scan_for_publication(
                scanner, content=b"fixture", mime_type="text/plain", filename="a.txt"
            )
    finally:
        reset_for_testing()


@pytest.mark.asyncio
async def test_stalled_clamd_times_out_and_closes_socket(socket_path):
    closed = asyncio.Event()

    async def stalled_daemon(reader, writer):
        try:
            await _receive_upload(reader)
            await reader.read()
        finally:
            writer.close()
            await writer.wait_closed()
            closed.set()

    scanner = ClamAVScanner(socket_path=socket_path, timeout_seconds=0.1)
    async with await asyncio.start_unix_server(stalled_daemon, socket_path):
        with pytest.raises(ServiceUnavailableError, match="screening did not complete"):
            await asyncio.wait_for(
                scan_for_publication(
                    scanner,
                    content=b"fixture",
                    mime_type="text/plain",
                    filename="a.txt",
                ),
                timeout=2,
            )
        await asyncio.wait_for(closed.wait(), timeout=1)
