"""WP-01: Core boot remains available when the resident harness cannot start."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_native_bootstrap_qualifies_skills_without_vendor_runtime():
    """Optional vendor startup does not prevent native skill qualification."""
    from app import main
    from app.modules.intelligence import intelligence_runtime_status

    await main._bootstrap_resident_harness()
    assert intelligence_runtime_status().available


@pytest.mark.asyncio
async def test_readiness_remains_ready_when_intelligence_is_unavailable() -> None:
    """Database readiness is independent from an optional model provider."""
    from app.api.meta import readiness
    from app.modules.intelligence import mark_intelligence_unavailable

    database = type("Database", (), {"get": AsyncMock(return_value=None)})()
    manager = type("Manager", (), {"get_prime_database": lambda _self: database})()
    mark_intelligence_unavailable("bootstrap_failed")

    with patch("jvspatial.db.get_database_manager", return_value=manager):
        response = await readiness()

    assert response == {
        "status": "ready",
        "work_kernel": {"status": "not_started"},
        "intelligence": {"available": False, "reason": "bootstrap_failed"},
    }
    database.get.assert_awaited_once_with("object", "o.ReadinessProbe.__sentinel__")


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["recovering", "ready"])
async def test_readiness_exposes_work_recovery_without_blocking_http(
    status, monkeypatch
):
    """Pending recovery remains visible alongside HTTP/database readiness."""
    from app.agentive.services import work_lifecycle
    from app.api.meta import readiness

    database = type("Database", (), {"get": AsyncMock(return_value=None)})()
    manager = type("Manager", (), {"get_prime_database": lambda _self: database})()
    monkeypatch.setattr(work_lifecycle, "_kernel_status", status)
    with patch("jvspatial.db.get_database_manager", return_value=manager):
        response = await readiness()
    assert response["status"] == "ready"
    assert response["work_kernel"] == {"status": status}


@pytest.mark.asyncio
async def test_readiness_reports_failed_work_recovery(monkeypatch):
    """Failed recovery degrades readiness without exposing internal errors."""
    from app.agentive.services import work_lifecycle
    from app.api.errors import ServiceUnavailableError
    from app.api.meta import readiness

    database = type("Database", (), {"get": AsyncMock(return_value=None)})()
    manager = type("Manager", (), {"get_prime_database": lambda _self: database})()
    monkeypatch.setattr(work_lifecycle, "_kernel_status", "failed")
    with (
        patch("jvspatial.db.get_database_manager", return_value=manager),
        pytest.raises(ServiceUnavailableError, match="Work recovery is unavailable"),
    ):
        await readiness()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error", [asyncio.TimeoutError(), RuntimeError("private diagnostic")]
)
async def test_readiness_keeps_database_failures_unavailable(error, monkeypatch):
    """A failed bounded store read remains a refusal, never a ready response."""
    from app.agentive.services import work_lifecycle
    from app.api.errors import ServiceUnavailableError
    from app.api.meta import readiness

    database = type("Database", (), {"get": AsyncMock(side_effect=error)})()
    manager = type("Manager", (), {"get_prime_database": lambda _self: database})()
    monkeypatch.setattr(work_lifecycle, "_kernel_status", "ready")
    with (
        patch("jvspatial.db.get_database_manager", return_value=manager),
        pytest.raises(ServiceUnavailableError),
    ):
        await readiness()
