"""Records-only admission is intentionally unable to start the observer."""

import asyncio
import time

from app.api.errors import InsufficientPermissionsError
from app.models.nodes import App
from app.services import synergy_goals
from app.services.permissions import get_user_node
from app.services.synergy_decisions import fresh
from app.services.workspace_feature_lifecycle import lifecycle
from app.services.workspace_permissions import can_access_workspace


class Setup:
    records_only = True

    def __init__(self, admission, scope, current):
        self.admission, self.template, self.current = admission, scope, current
        self.lock = asyncio.Lock()
        self.closed = False

    @property
    def managed_catalog(self):
        return self.template.app

    def stop(self):
        self.closed = True

    async def restore(self):
        """This grant can never restore or enqueue work."""

    async def project(self, user):
        return {"enabled": False}

    async def reviewed_inputs(self):
        s = self.template
        return bool(
            not self.closed
            and s.expires > time.time()
            and self.current()
            and await lifecycle.setup(
                s.workspace, s.app, self.admission.provider.provider
            )
            == self.admission
        )

    async def _app(self):
        s = self.template
        app = await fresh(App, s.app)
        owner = await get_user_node(s.owner)
        if not (
            app
            and owner
            and app.owner_user_id == owner.id
            and app.workspace_id == s.workspace
            and app.visibility == "private"
            and app.lifecycle_state == "active"
            and app.installed_package_slug == self.admission.provider.package
            and not (app.settings or {}).get("synergy_enabled")
            and await can_access_workspace(s.owner, s.workspace) == "owner"
            and await self.reviewed_inputs()
        ):
            raise InsufficientPermissionsError(message="Record setup unavailable")
        return app

    async def configure(self, user, update=None):
        async with self.lock:
            if user != self.template.owner:
                raise InsufficientPermissionsError(message="Owner required")
            app = await self._app()
            if update is not None:
                await synergy_goals.provision(self, user, update)
                app = await self._app()
            data = await synergy_goals.options(self.template, None)
            return {
                "recordsOnly": True,
                "version": app.updated_at,
                "owner": True,
                "running": False,
                "records": {**data, "choices": []},
            }
