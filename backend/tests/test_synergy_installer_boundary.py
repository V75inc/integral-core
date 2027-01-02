"""Fresh workspace has no optional provider and cannot self-authorize one."""

import pytest

from app.agentive.services.app_schedules import enqueue_due_app_schedules
from app.services.workspace_features import _registry


@pytest.mark.asyncio
async def test_uninstalled_workspace_cannot_self_enable(authenticated_client):
    client = authenticated_client
    workspace = await client.post(
        "/api/workspaces", json={"name": "Disposable installer boundary"}
    )
    assert workspace.status_code in (200, 201), workspace.status_code
    ws = workspace.json()["workspace"]["id"]
    route = f"/api/workspaces/{ws}/features/synergy"

    assert (ws, "synergy") not in _registry
    assert (await client.get(route)).status_code == 404
    assert (await client.get(route, params={"edit": "true"})).status_code == 404
    result = await client.put(
        route,
        json={
            "version": "not-an-activation",
            "policy": {
                "enabled": True,
                "needs": True,
                "offers": True,
                "suggest": True,
            },
        },
    )
    assert result.status_code == 404
    assert (ws, "synergy") not in _registry
    assert await enqueue_due_app_schedules() == 0
