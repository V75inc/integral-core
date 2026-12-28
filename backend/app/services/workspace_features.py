"""First-party opt-in workspace features. The empty registry schedules nothing."""

from typing import Any

from app.api.errors import InsufficientPermissionsError, ResourceNotFoundError
from app.middleware.permissions_cache import isolated_permissions_cache
from app.services.workspace_governance import ordinary_authority_only
from app.services.workspace_permissions import can_access_workspace

_registry: dict[tuple[str, str], Any] = {}


def register(workspace: str, key: str, handler: Any):
    """Bind an explicitly provisioned implementation to one exact workspace."""
    if not workspace or not key or (workspace, key) in _registry:
        raise ValueError("Invalid installation")
    _registry[workspace, key] = handler


def detach(workspace: str, key: str):
    """Stop admissions before unregistering an isolated installation."""
    current = _registry.pop((workspace, key), None)
    if current:
        current.stop()


async def access(workspace: str, key: str, user: str, edit: bool, update=None):
    """Recheck actual workspace role without admin elevation on every operation."""
    with ordinary_authority_only(), isolated_permissions_cache():
        handler = _registry.get((workspace, key))
        role = await can_access_workspace(user, workspace)
        if role not in ("owner", "admin", "member") or not handler:
            raise ResourceNotFoundError(message="Workspace feature unavailable")
        if edit and role not in ("owner", "admin"):
            raise InsufficientPermissionsError(
                message="Workspace administration required"
            )
        if edit:
            return await handler.configure(user, update)
        return await handler.project(user)
