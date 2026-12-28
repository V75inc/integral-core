import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.synergy import Policy
from app.services import synergy_workspace as sw
from app.services.synergy_observer import Grant
from app.services.workspace_feature_admission import ProviderAdmission, ReviewedProvider


@pytest.mark.asyncio
async def test_optional_review_matches_current_durable_policy_and_consent(monkeypatch):
    policy = Policy(enabled=True, chat=True, needs=True, offers=True, suggest=True)
    g = Grant(
        workspace="w",
        app="app",
        slug="synergy",
        principal="owner",
        purpose=policy.purpose,
        needs="needs",
        offers="offers",
        need_type="need",
        offer_type="offer",
        write_to="",
        recipient="owner",
        epoch="e1",
        expires=time.time() + 600,
        destination="native_chat",
        actor="agent",
        profile_version="2",
        policy=policy,
    )
    provider = ReviewedProvider("synergy", "synergy")
    identity = ProviderAdmission("w", "app", "d", "m", "l", "a", provider)
    host = sw.Workspace(
        g,
        SimpleNamespace(_identifier=lambda *args: "review"),
        "entry",
        admission=identity,
    )
    app = SimpleNamespace(
        owner_user_id="owner",
        updated_at="e1",
        settings={"synergy_enabled": True, "policy": policy.model_dump()},
    )
    host._app = AsyncMock(return_value=app)
    monkeypatch.setattr(
        sw, "get_user_node", AsyncMock(return_value=SimpleNamespace(id="owner"))
    )
    monkeypatch.setattr(sw, "valid_actor", AsyncMock(return_value=True))
    monkeypatch.setattr(sw, "can_access_workspace", AsyncMock(return_value="owner"))
    monkeypatch.setattr(
        sw,
        "get_default_context",
        lambda: SimpleNamespace(
            _evict_from_cache=AsyncMock(),
        ),
    )
    receipt = SimpleNamespace(
        workspace="w",
        installed="app",
        binding=host.scope(),
        reviewer="owner",
        actor="agent",
        revision="2",
        epoch="e1",
        expires=time.time() + 600,
        reviewed_policy=policy.model_dump(),
    )
    monkeypatch.setattr(sw.Activation, "get", AsyncMock(return_value=receipt))
    destination = AsyncMock(return_value=True)
    monkeypatch.setattr(sw.notices, "destination", destination)

    async def admit(scope, verify):
        assert scope.admission == identity
        return await verify(scope)

    monkeypatch.setattr(sw.feature_lifecycle.lifecycle, "admit_reviewed_scope", admit)
    assert await host._current_optional_review(g)
    destination.return_value = False
    assert not await host._current_optional_review(g)
    destination.return_value = True
    receipt.reviewed_policy = {}
    assert not await host._current_optional_review(g)
    receipt.reviewed_policy = policy.model_dump()
    app.updated_at = "e2"
    assert not await host._current_optional_review(g)
    with pytest.raises(ValueError):
        sw.Workspace(
            replace(g, operations=("publish",)), object(), "entry", admission=identity
        )
