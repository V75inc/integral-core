from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services import profile_operation_runtime as runtime
from app.services.app_operations import dispatch


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["read", "direct", "staged"])
async def test_public_event_can_compare_reads_but_fences_writes(monkeypatch, kind):
    grant = SimpleNamespace(
        kind=kind,
        policy_id="policy",
        source=SimpleNamespace(profile_principal_id="agent"),
    )
    monkeypatch.setattr(runtime, "current_profile_grant", AsyncMock(return_value=grant))
    invoke = AsyncMock(return_value={})
    monkeypatch.setattr(dispatch, "invoke_app_operation", invoke)
    event = runtime.ProfileInvocation(
        "workspace", "profile", 1, "app", "lookup", event_id="turn"
    )
    for value in ("first", "second", "first"):
        await runtime.invoke_profile_operation(
            event, {"value": value}, AsyncMock(return_value=True)
        )
    first, second, repeat = [
        call.kwargs["idempotency_key"] for call in invoke.await_args_list
    ]
    assert first == repeat
    assert (first != second) == (kind == "read")
