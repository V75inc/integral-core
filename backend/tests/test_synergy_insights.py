"""Exercise scoped App reads through the actual Insights workflow."""

import pytest

from app.agentive.tooling.dispatch import dispatch_tool
from app.models.edges import COLLABORATES_ON, EXCLUDED_FROM, REFERENCES
from app.models.nodes import App, Entry
from app.services.authorization_scope import authorization_scope
from app.services.hooks.registry import register_workspace_tools
from app.services.workspace_insights import ROUTE, context_tool, insights
from tests import test_workspace_observer as f


async def attach(eid, goal):
    """A fixture producer commits an explicit relationship on a synthetic Entry."""
    source = await Entry.get(eid)
    await source.connect(await Entry.get(goal), edge=REFERENCES, field_key="objective")


@pytest.mark.asyncio
async def test_insights(authenticated_client, test_user, second_user):
    """Use an approved resource read, then exclude one source and refuse unbound recall."""
    c = authenticated_client
    g, a = await f._arm(c, test_user, second_user)
    try:
        await second_user.connect(
            await App.get(g.app), edge=COLLABORATES_ON, role="viewer"
        )
        register_workspace_tools(g.workspace, g.slug, [context_tool()])
        goal = await f.seed(c, g, dispatch="objective")
        b = await f.seed(c, g)
        await attach(a, goal)
        assert not await insights(g.principal, g.workspace, g.app, a, b, goal)
        await attach(b, goal)
        assert await insights(g.principal, g.workspace, g.app, a, b, goal)
        assert await insights(g.recipient, g.workspace, g.app, a, b, goal)
        assert not await insights(g.recipient, g.workspace, g.app, a, b, b)
        async with authorization_scope(g.workspace, authority_mutation=True):
            await second_user.connect(await Entry.get(goal), edge=EXCLUDED_FROM)
        assert not await insights(g.recipient, g.workspace, g.app, a, b, goal)
        result = await dispatch_tool(
            "integral_recall_relationships",
            {"subjects": ["Dispatch request"], "presentation": "context"},
            principal_id=g.principal,
            scope=g.workspace,
        )
        assert result.is_error
        print(
            ROUTE,
            "no link, common link, excluded, headless recall denied",
            result.error_code,
        )
    finally:
        f._drop(g)
