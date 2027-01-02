"""Discover inert setup identities, not observer grants."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.services.synergy_provider import PROVIDER
from app.services.workspace_feature_admission import (
    ProviderAdmission,
    ReviewedProvider,
    provider_is_current,
    resolve_provider,
)


@dataclass(frozen=True)
class ReviewedScope:
    """Reference to a separately reviewed server-side scope."""

    admission: ProviderAdmission
    review_id: str


HOST_PROVIDERS: frozenset[ReviewedProvider] = frozenset({PROVIDER})


class Lifecycle:
    def __init__(self, reviewed: frozenset[ReviewedProvider]):
        self.reviewed = reviewed
        self._setups: dict[tuple[str, str, str], ProviderAdmission] = {}

    async def reconcile(self, workspace: str, app: str) -> None:
        self.forget(workspace, app)
        for key in sorted({provider.provider for provider in self.reviewed}):
            identity = await resolve_provider(workspace, app, key, self.reviewed)
            if identity is not None:
                self._setups[workspace, app, key] = identity

    def forget(self, workspace: str, app: str) -> None:
        for key in tuple(self._setups):
            if key[:2] == (workspace, app):
                del self._setups[key]

    async def setup(
        self, workspace: str, app: str, key: str
    ) -> ProviderAdmission | None:
        index = (workspace, app, key)
        candidate = self._setups.get(index)
        if candidate is None:
            return None
        if not await provider_is_current(candidate, self.reviewed):
            if self._setups.get(index) is candidate:
                self._setups.pop(index, None)
            return None
        return candidate if self._setups.get(index) is candidate else None

    async def admit_reviewed_scope(
        self, scope: ReviewedScope, verify: Callable[[ReviewedScope], Awaitable[bool]]
    ) -> bool:
        """Verify a scope without granting effects. Effect owners must fence at commit."""
        if not scope.review_id:
            return False
        a = scope.admission
        try:
            return (
                await self.setup(a.workspace, a.app, a.provider.provider) == a
                and await verify(scope)
                and await self.setup(a.workspace, a.app, a.provider.provider) == a
            )
        except Exception:
            return False


lifecycle = Lifecycle(HOST_PROVIDERS)


# Only this host's optional instances are eligible for detachment.
_managed: dict[str, tuple[str, object]] = {}


def detach_host(workspace: str, app: str) -> None:
    """Detach only the host-managed provider for this exact installation."""
    from app.services import workspace_features

    old = _managed.get(workspace)
    if old is not None and old[0] == app:
        _managed.pop(workspace)
        workspace_features.detach(workspace, PROVIDER.provider)


async def refresh_host(workspace: str, app: str) -> None:
    """Refresh setup and restore independently reviewed activation if present."""
    from app.services import workspace_features
    from app.services.synergy_provider import factory

    detach_host(workspace, app)
    await lifecycle.reconcile(workspace, app)
    identity = await lifecycle.setup(workspace, app, PROVIDER.provider)
    if identity is None or workspace in _managed:
        return
    candidate = await factory(identity)
    if (
        candidate is None
        or await lifecycle.setup(workspace, app, PROVIDER.provider) != identity
    ):
        return
    workspace_features.register(workspace, PROVIDER.provider, candidate)
    _managed[workspace] = (app, candidate)
    try:
        await candidate.restore()
    except BaseException:
        detach_host(workspace, app)
        raise
