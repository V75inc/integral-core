"""First-party opt-in workspace features. The empty registry schedules nothing."""

import logging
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


async def retained_inputs(workspace: str, user: str, *, app_id: str | None = None):
    """Legacy source IDs excluded from default catalogues, never from record reads.

    A provider only sees its own inputs. Explicit inventory, the Feed and Entry
    routes use their usual independent authorization.
    """
    if not workspace:
        return frozenset()
    # Legacy sources remain directly addressable for authorized readers.
    # A private installation binding hides them even with the observer off.
    from jvspatial.core.context import get_default_context

    criteria = {"entity": "SynergyRecords", "context.workspace": workspace}
    if app_id:
        criteria["context.app"] = app_id
    retained = set()
    for row in await get_default_context().database.find("object", criteria, limit=64):
        retained.update(row["context"].get("retained_tracks", {}).values())
    for (wid, key), handler in tuple(_registry.items()):
        if wid != workspace:
            continue
        describe = getattr(handler, "navigation_sources", None)
        owner = getattr(handler, "navigation_app_id", None)
        if describe is None or not owner or (app_id and owner != app_id):
            continue
        try:
            with ordinary_authority_only(), isolated_permissions_cache():
                if await can_access_workspace(user, workspace) not in (
                    "owner",
                    "admin",
                    "member",
                ):
                    continue
                ids = await describe(user)
                if _registry.get((wid, key)) is handler:
                    retained.update(ids)
        except Exception:
            logging.getLogger(__name__).warning("Track inventory metadata unavailable")
    return frozenset(retained)


def check_catalog_change(workspace: str, app_id: str, *, installer=None):
    """A registered App can reserve its Track catalogue to its own installer.

    This check never replaces ordinary App permissions. No request field can
    supply the in-process installer instance.
    """
    for (wid, _), handler in tuple(_registry.items()):
        if (
            wid == workspace
            and getattr(handler, "managed_catalog", None) == app_id
            and handler is not installer
        ):
            raise InsufficientPermissionsError(
                message="This App manages its own Tracks"
            )
