"""Test-only crash and concurrency barriers around Core effect admission."""

import os
from contextlib import asynccontextmanager

import pytest

from app.agentive.services.work_items import authorized_work_item_effect
from app.services import synergy_observer as p


@asynccontextmanager
async def barrier(execution):
    """Interrupt the proof process only. Normal registrations never use this."""
    if getattr(p, "_ready", None) is not None:
        p._ready.set()
        await p._release.wait()
    async with authorized_work_item_effect(execution) as result:
        yield result
        if getattr(p, "_written", None) is not None:
            p._written.set()
            await p._unlock.wait()
        if (
            os.getenv("TEST_PG_CHILD") == "1"
            and os.getenv("TEST_PG_INTERRUPT") == "before"
        ):
            os._exit(71)
    if os.getenv("TEST_PG_CHILD") == "1" and os.getenv("TEST_PG_INTERRUPT") == "after":
        os._exit(72)


@pytest.fixture
def effect_barriers(monkeypatch):
    """Only explicitly selected local integration tests receive the crash seam."""
    monkeypatch.setattr(p, "admit_effect", barrier)
    for name in ("_ready", "_release", "_written", "_unlock"):
        monkeypatch.setattr(p, name, None, raising=False)
    yield
