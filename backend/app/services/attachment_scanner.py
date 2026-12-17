"""Pluggable asynchronous file screening before publication.

An unset engine leaves the service available and prevents new file publication.
Operators can register an engine before startup or explicitly select noop.
"""

from __future__ import annotations

import asyncio
import logging
import re
import struct
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional

logger = logging.getLogger(__name__)

# Status values match Attachment.scan_status. Keep this list aligned
# with the model docstring so callers don't drift.
SCAN_STATUS_PENDING = "pending"
SCAN_STATUS_CLEAN = "clean"
SCAN_STATUS_BLOCKED = "blocked"
SCAN_STATUS_FAILED = "failed"
SCAN_STATUS_SKIPPED = "skipped"


@dataclass(frozen=True)
class ScanResult:
    """Verdict from a scanner run."""

    status: str  # one of SCAN_STATUS_*
    engine: str
    message: str = ""

    @property
    def is_blocked(self) -> bool:
        return self.status == SCAN_STATUS_BLOCKED


class AttachmentScanner(ABC):
    """Abstract scanner. Implementations are sync-or-async safe."""

    name: str = "abstract"

    @abstractmethod
    async def scan(
        self, *, content: bytes, mime_type: str, filename: str
    ) -> ScanResult:
        """Inspect ``content`` and return a ScanResult."""
        raise NotImplementedError


class NoopScanner(AttachmentScanner):
    """Explicit operator opt-out that marks every upload as ``skipped``.

    Deliberately not ``clean`` so production audits can detect that no
    real engine was wired.
    """

    name = "noop"

    async def scan(
        self, *, content: bytes, mime_type: str, filename: str
    ) -> ScanResult:
        return ScanResult(
            status=SCAN_STATUS_SKIPPED,
            engine=self.name,
            message="No file inspection was performed.",
        )


class ClamAVScanner(AttachmentScanner):
    """Scan upload bytes over a trusted local clamd Unix socket."""

    name = "clamav"
    _CHUNK_BYTES = 64 * 1024
    _REPLY_LIMIT = 4096

    def __init__(self, *, socket_path: str, timeout_seconds: float) -> None:
        if not Path(socket_path).is_absolute():
            raise ValueError("ATTACHMENT_CLAMD_SOCKET must be an absolute local path")
        self.socket_path = socket_path
        self.timeout_seconds = timeout_seconds

    async def scan(
        self, *, content: bytes, mime_type: str, filename: str
    ) -> ScanResult:
        # Use INSTREAM rather than sending an upload filename or filesystem path.
        # Bound the entire request, including connect, write, reply, and EOF.
        writer = None
        try:
            async with asyncio.timeout(self.timeout_seconds):
                reader, writer = await asyncio.open_unix_connection(
                    self.socket_path, limit=self._REPLY_LIMIT
                )
                writer.write(b"zINSTREAM\0")
                chunks = memoryview(content)
                for start in range(0, len(chunks), self._CHUNK_BYTES):
                    chunk = chunks[start : start + self._CHUNK_BYTES]
                    writer.write(struct.pack("!I", len(chunk)))
                    writer.write(chunk)
                    await writer.drain()
                writer.write(b"\0\0\0\0")
                await writer.drain()
                reply = await reader.readuntil(b"\0")
                if await reader.read(1):
                    return ScanResult(SCAN_STATUS_FAILED, self.name)
        except (
            OSError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ):
            return ScanResult(SCAN_STATUS_FAILED, self.name)
        finally:
            if writer is not None:
                # Do not flush unscanned bytes after a timeout or cancellation.
                writer.transport.abort()

        if reply == b"stream: OK\0":
            return ScanResult(SCAN_STATUS_CLEAN, self.name)
        if re.fullmatch(rb"stream: [^\0\r\n]+ FOUND\0", reply):
            return ScanResult(
                SCAN_STATUS_BLOCKED, self.name, "ClamAV blocked the upload."
            )
        # Engine errors (including size limits) and unrecognized results fail closed.
        return ScanResult(SCAN_STATUS_FAILED, self.name)


def _create_clamav_scanner() -> AttachmentScanner:
    from app.config import settings

    return ClamAVScanner(
        socket_path=settings.ATTACHMENT_CLAMD_SOCKET,
        timeout_seconds=settings.ATTACHMENT_CLAMD_TIMEOUT_SECONDS,
    )


_REGISTRY: Dict[str, Callable[[], AttachmentScanner]] = {
    "clamav": _create_clamav_scanner,
    "noop": NoopScanner,
}


def register_scanner(name: str, factory: Callable[[], AttachmentScanner]) -> None:
    """Register a scanner factory under ``name``.

    Idempotent; later calls overwrite earlier registrations. Real
    scanners should be registered during app startup so the
    ``ATTACHMENT_SCANNER`` setting can resolve them.
    """
    _REGISTRY[name] = factory


_DEFAULT_SCANNER: Optional[AttachmentScanner] = None


def get_attachment_scanner() -> AttachmentScanner:
    """Return the process-wide scanner selected by the config."""
    global _DEFAULT_SCANNER
    if _DEFAULT_SCANNER is not None:
        return _DEFAULT_SCANNER
    # Imported lazily to avoid a config <-> services circular dep at
    # module-import time.
    from app.config import settings

    selected = settings.ATTACHMENT_SCANNER.strip().lower()
    if not selected:
        logger.warning("New uploads require ATTACHMENT_SCANNER to be configured")
        _DEFAULT_SCANNER = NoopScanner()
        return _DEFAULT_SCANNER
    factory = _REGISTRY.get(selected)
    if factory is None:
        raise RuntimeError(f"Attachment scanner {selected!r} is not registered")
    _DEFAULT_SCANNER = factory()
    return _DEFAULT_SCANNER


async def scan_for_publication(
    scanner: AttachmentScanner, *, content: bytes, mime_type: str, filename: str
) -> ScanResult:
    """Wait asynchronously for a definitive result before publishing any bytes."""
    from app.api.errors import ServiceUnavailableError
    from app.config import settings

    try:
        verdict = await scanner.scan(
            content=content, mime_type=mime_type, filename=filename
        )
    except Exception as exc:
        logger.warning(
            "Attachment scanner unavailable", extra={"scanner": scanner.name}
        )
        raise ServiceUnavailableError(
            "File screening is temporarily unavailable"
        ) from exc
    if verdict.status in {SCAN_STATUS_CLEAN, SCAN_STATUS_BLOCKED}:
        return verdict
    if (
        settings.ATTACHMENT_SCANNER.strip().lower() == "noop"
        and scanner.name == "noop"
        and verdict.status == SCAN_STATUS_SKIPPED
    ):
        return verdict
    raise ServiceUnavailableError("File screening did not complete")


def reset_for_testing() -> None:
    """Drop the cached scanner singleton (used by test fixtures)."""
    global _DEFAULT_SCANNER
    _DEFAULT_SCANNER = None
