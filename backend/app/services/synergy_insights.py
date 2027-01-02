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
            "to search by Outcome, explanation, insight title or decision. A historical item was retained from a previous review. "
            "Returns up to four search results with source links. No new scan or action."
        ),
        "agent_callable": True,
        "privileged": True,
        "handler_ref": "app.services.synergy_insights:read",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 180}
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
                    or len(payload["query"]) > 180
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
        # A merged Field is not owned by its first Outcome. Keep each
        # measurement, review state and explanation attached to its own row.
        ids = data["goal"].get("outcomeIds", [])
        multiple = len(ids) > 1
        return {
            "purpose": (
                f"{len(ids)} active Outcomes"
                if multiple
                else data["goal"].get("intent", g.policy.intent)
            ),
            **(
                {
                    "goals": data["goal"]["outcomes"],
                    "guidance": data["goal"].get("guidance", []),
                }
                if data["goal"].get("outcomes")
                else {}
            ),
            **{
                k: data["goal"].get(k, getattr(g.policy, k, ""))
                for k in ("priorities", "measure")
                if not multiple and data["goal"].get(k, getattr(g.policy, k, ""))
            },
            **(
                {
                    "goal": {
                        k: g.focus_goal[k] for k in ("title", "target", "focus", "path")
                    }
                }
                if g.focus_goal
                else {}
            ),
            "latest_review": (
                "per_outcome"
                if multiple
                else (data["goal"]["outcomeStates"][0] if ids else data["discovery"])
            ),
            **(
                {
                    "outcome_reviews": [
                        {"outcome": title, "state": state, "path": path}
                        for title, state, path in zip(
                            data["goal"]["outcomes"],
                            data["goal"]["outcomeStates"],
                            data["goal"]["goalPaths"],
                            strict=True,
                        )
                    ]
                }
                if multiple
                else {}
            ),
            "suggestions": [
                {
                    **(
                        {"outcome": data["goal"]["outcomes"][item["goalIndex"]]}
                        if "goalIndex" in item
                        else {}
                    ),
                    **(
                        {"outcome_path": data["goal"]["goalPaths"][item["goalIndex"]]}
                        if item.get("outcomeId")
                        else {}
                    ),
                    "historical": item.get("historical", False),
                    "title": item["resource"],
                    "why": item["why"],
                    "uncertainty": item["uncertainty"],
                    "next_decision": item["nextDecision"],
                    **(
                        {"would_change": item["countercheck"]}
                        if item.get("countercheck")
                        else {}
                    ),
                    "sources": [
                        {"title": item["requestTitle"], "path": item["request"]},
                        {"title": item["offerTitle"], "path": item["offer"]},
                    ],
                }
                for item in [data["proposal"], *data["others"]]
                if item
            ],
        }
