from unittest.mock import AsyncMock

import pytest

from app.services import workspace_feature_lifecycle as feature
from app.services.workspace_feature_admission import ProviderAdmission, ReviewedProvider


@pytest.mark.asyncio
async def test_optional_lifecycle_reconciles_inert_setup_and_fails_closed(monkeypatch):
    provider = ReviewedProvider("optional-package", "test-feature")
    identity = ProviderAdmission(
        "w", "app", "def", "manifest", "library", "artifact", provider
    )
    resolve = AsyncMock(return_value=identity)
    current = AsyncMock(return_value=True)
    monkeypatch.setattr(feature, "resolve_provider", resolve)
    monkeypatch.setattr(feature, "provider_is_current", current)
    await feature.Lifecycle(frozenset()).reconcile("w", "app")
    resolve.assert_not_awaited()
    reviewed = frozenset({provider})
    live = feature.Lifecycle(reviewed)
    await live.reconcile("w", "app")
    assert await live.setup("w", "app", "test-feature") == identity
    restarted = feature.Lifecycle(reviewed)
    resolve.return_value = None
    await restarted.reconcile("w", "app")
    assert await restarted.setup("w", "app", "test-feature") is None
    verify = AsyncMock(return_value=False)
    assert not await live.admit_reviewed_scope(
        feature.ReviewedScope(identity, ""), verify
    )
    verify.assert_not_awaited()
    scope = feature.ReviewedScope(identity, "server-review")
    assert not await live.admit_reviewed_scope(scope, verify)
    verify.return_value = True
    assert await live.admit_reviewed_scope(scope, verify)
    current.side_effect = [True, False]
    assert not await live.admit_reviewed_scope(scope, verify)
    current.side_effect = None
    assert await live.setup("w", "app", "test-feature") is None
