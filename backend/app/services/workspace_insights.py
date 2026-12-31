"""Closed Integral Insights workflow for an App-owned resource match."""

import asyncio
from contextvars import ContextVar
from pathlib import Path
from tempfile import TemporaryDirectory

from app.agentive.harness.skill_sources import (
    load_selected_workflow,
    materialize_standard_skill_library,
)
from app.agentive.tooling.dispatch import dispatch_tool
from app.services.skill_compliance import iter_core_skill_paths
from app.services.skill_format import allowed_tool_names, parse_skill_document

_reviewed_read: ContextVar[tuple | None] = ContextVar(
    "synergy_reviewed_read", default=None
)

ROUTE = "load_selected_workflow / integral-insights / integral_list_workspace_tools / integral_call_workspace_tool / shared_context"


def _read_insights_skill():
    path = next(
        (f for f in iter_core_skill_paths() if f.parent.name == "integral-insights"),
        None,
    )
    if path is None:
        raise PermissionError("Insights unavailable")
    return parse_skill_document(path)


async def insights(uid, workspace, app, a, b, goal, *, reviewed=False, discovery=None):
    """Require the installed SOP allowlist and current scoped read catalogue."""
    meta, body = await asyncio.to_thread(_read_insights_skill)
    tools = allowed_tool_names(meta["allowed-tools"])
    permitted = {"integral_list_workspace_tools", "integral_call_workspace_tool"}
    if meta.get("name") != "integral-insights" or not permitted.issubset(tools):
        raise PermissionError("Insights unavailable")
    sources = [("integral-insights", meta["description"], body)]
    tmp = await asyncio.to_thread(TemporaryDirectory, prefix="insights-")
    try:
        directory = Path(tmp.name)
        allowed = await asyncio.to_thread(
            materialize_standard_skill_library,
            sources,
            root=directory,
            allowed_tools={"integral-insights": sorted(permitted)},
        )
        selected = await load_selected_workflow(
            selected_key="integral-insights",
            skill_sources=sources,
            skill_directory=directory,
            allowed_skill_names=allowed,
        )
    finally:
        await asyncio.to_thread(tmp.cleanup)
    if (
        not selected
        or selected[0] != "integral-insights"
        or not all(name in selected[1] for name in permitted)
    ):
        raise PermissionError("No current Insights read workflow")

    async def call(key, args):
        if not body or meta["name"] != "integral-insights" or key not in permitted:
            raise PermissionError("Missing skill")
        result = await dispatch_tool(
            key,
            args,
            principal_id=uid,
            scope=workspace,
            skill_tools_required=sorted(permitted),
        )
        if result.is_error:
            raise PermissionError(result.error_code)
        return result.data

    catalogue = await call(
        "integral_list_workspace_tools", {"app_id": app, "read_only": True}
    )
    if (
        sum(row.get("key") == "shared_context" for row in catalogue.get("tools", []))
        != 1
    ):
        raise PermissionError("Missing read contract")
    if discovery and (
        not reviewed
        or not discovery.discovery
        or (uid, workspace, app, goal)
        != (discovery.actor, discovery.workspace, discovery.app, discovery.objective)
    ):
        raise PermissionError("Discovery context mismatch")
    token = (
        _reviewed_read.set((uid, workspace, a, b, goal, discovery))
        if reviewed
        else None
    )
    try:
        result = await call(
            "integral_call_workspace_tool",
            {
                "tool_key": "shared_context",
                "input": {"request": a, "offer": b, "objective": goal},
            },
        )
    finally:
        if token is not None:
            _reviewed_read.reset(token)
    return result.get("output", {}).get("common") is True


async def shared_context(payload, ctx):
    """Return a boolean only for an explicitly linked, readable pair and goal."""
    a, b = payload["request"], payload["offer"]
    left, right = await ctx.get_entry(a), await ctx.get_entry(b)
    if not left or not right or left.track_id == right.track_id:
        return {"common": False}

    async def anchors(entry):
        targets = await ctx.get_related_entries(
            entry.id, edge_type="REFERENCES", limit=8
        )
        return {
            t.id
            for t in targets
            if t.status == "active"
            and t.id == payload.get("objective")
            and t.id not in {a, b}
            and t.track_id == right.track_id
        }

    return {"common": bool(await anchors(left) & await anchors(right))}


async def reviewed_shared_context(payload, ctx):
    """The optional App's read contract is not callable by chat or a user tool grant."""
    ticket = _reviewed_read.get()
    if not ticket or ticket[:5] != (
        ctx.user_id,
        ctx.workspace_id,
        payload.get("request"),
        payload.get("offer"),
        payload.get("objective"),
    ):
        raise PermissionError("No admitted observer read")
    if ticket[5] is not None:
        # In discovery, either record can play either role. Only the signed
        # discovery job may use this check, including for same-Track evidence.
        g = ticket[5]
        ids = (payload["request"], payload["offer"])
        if g.policy.watch_sources:
            # For this signed job common context is the authorized Track set.
            # Do not invent REFERENCES edges or require a hand-linked pair.
            from app.services.synergy_stream import read

            if (
                ctx.user_id != g.actor
                or ctx.workspace_id != g.workspace
                or payload["objective"] != g.objective
            ):
                return {"common": False}
            records = await read(g, ids)
            return {"common": len(records) == 2 and {e.id for e in records} == set(ids)}
        source = await goal_sources(g, ctx.user_id)
        return {
            "common": len(set(ids)) == 2
            and all(
                k != g.objective
                and k in source
                and source[k].status == "active"
                and (source[k].track_id, source[k].type_id)
                in {(g.needs, g.need_type), (g.offers, g.offer_type)}
                for k in ids
            )
        }
    from app.services.hooks.registry import ToolContext

    read_only = ToolContext(
        user_id=ctx.user_id,
        workspace_id=ctx.workspace_id,
        scope=ctx.scope,
        read_only=True,
    )
    return await shared_context(payload, read_only)


def context_tool(*, reviewed=False):
    """A private App read registered by the owning fixture."""
    return {
        "key": "shared_context",
        "name": "Shared purpose",
        "description": "Check a shared objective for two permitted records.",
        "agent_callable": True,
        "handler_ref": "app.services.workspace_insights:"
        + ("reviewed_shared_context" if reviewed else "shared_context"),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "request": {"type": "string"},
                "offer": {"type": "string"},
                "objective": {"type": "string"},
            },
            "required": ["request", "offer", "objective"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {"common": {"type": "boolean"}},
        },
        "side_effects": "read_only",
    }


async def goal_sources(g, uid):
    """Permission-scoped inverse of the REFERENCES used by shared_context."""
    from app.services.hooks.registry import ToolContext

    ctx = ToolContext(
        user_id=uid, workspace_id=g.workspace, scope="app:" + g.app, read_only=True
    )
    goal = await ctx.get_entry(g.objective)
    if (
        not goal
        or goal.status != "active"
        or goal.track_id != g.offers
        or f"{goal.record_revision}@{goal.updated_at}" != g.objective_revision
    ):
        return {}
    neighbours = await ctx.get_related_entries(
        g.objective, edge_type="REFERENCES", direction="in", limit=25
    )
    return {e.id: e for e in (goal, *neighbours)}
