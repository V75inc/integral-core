"""An on-demand, read-only projection of the signed Synergy App for Integral."""

from app.api.errors import InsufficientPermissionsError
from app.middleware.permissions_cache import isolated_permissions_cache
from app.services.workspace_governance import ordinary_authority_only
from app.services.workspace_permissions import can_access_workspace

KEY = "synergy_insights"


def read_spec():
    """Only offer this capability while a discovery grant is installed."""
    return {
        "key": KEY,
        "name": "Ask Synergy",
        "description": (
            "Read the current mission and suggestions in this workspace. Supply query "
            "to search earlier insights by words in their explanations, titles and decisions. "
            "Returns up to four search results with source links. No new scan or action."
        ),
        "agent_callable": True,
        "privileged": True,
        "handler_ref": "app.services.synergy_insights:read",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 100}
            },
            "additionalProperties": False,
        },
        "output_schema": {"type": "object", "required": ["purpose", "suggestions"]},
        "side_effects": "read_only",
    }


async def read(payload, ctx):
    """Resolve scope from Core, never from a tool argument or a remembered answer."""
    from app.services import synergy_discovery, synergy_observer

    denied = InsufficientPermissionsError(message="Synergy insights unavailable")
    with ordinary_authority_only(), isolated_permissions_cache():
        g = synergy_observer._grants.get((ctx.workspace_id, ctx.bundle_slug))
        if (
            not isinstance(payload, dict)
            or set(payload) - {"query"}
            or (
                "query" in payload
                and (
                    not isinstance(payload["query"], str)
                    or not payload["query"].strip()
                    or not payload["query"].isprintable()
                    or len(payload["query"]) > 100
                )
            )
            or ctx.scope != "tool:" + KEY
            or ctx.job_id
            or getattr(ctx, "tool_is_write", True)
            or not g
            or not g.discovery
            or ctx.user_id != g.principal
            or ctx.user_id != g.recipient
            or await can_access_workspace(ctx.user_id, ctx.workspace_id) != "owner"
        ):
            raise denied
        data = await synergy_discovery.landscape(
            g, ctx.user_id, include_chat=False, query=payload.get("query", "")
        )
        if (
            not data
            or not data.get("goal")
            or await synergy_observer.active(g) != g.epoch
        ):
            raise denied
        # No raw source bodies, model packets, reviewer IDs or private Chat IDs.
        return {
            "purpose": g.policy.intent,
            **(
                {
                    "goal": {
                        k: g.focus_goal[k] for k in ("title", "target", "focus", "path")
                    }
                }
                if g.focus_goal
                else {}
            ),
            "latest_review": data["discovery"],
            "suggestions": [
                {
                    "title": item["resource"],
                    "why": item["why"],
                    "uncertainty": item["uncertainty"],
                    "next_decision": item["nextDecision"],
                    "sources": [
                        {"title": item["requestTitle"], "path": item["request"]},
                        {"title": item["offerTitle"], "path": item["offer"]},
                    ],
                }
                for item in [data["proposal"], *data["others"]]
                if item
            ],
        }
