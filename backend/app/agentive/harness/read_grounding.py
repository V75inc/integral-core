"""Contract-grounded source discovery for a resident information handoff."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from app.services.chat_page_context import wrap_injected_context, wrap_system_context

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GroundedRead:
    context: str = ""
    sources: tuple[dict, ...] = ()


def selected_declared_read(selected: Any, snapshot: dict) -> bool:
    """A selected installed procedure is a read only if its binding says so.

    The run snapshot is not permission-filtered; never expose it. The selected
    skill has already passed the host's current skill-admission projection.
    This classification only selects the metadata preparation path.
    """
    if selected is None:
        return False
    metadata = selected.metadata or {}
    app_id = metadata.get("app_id")
    key = metadata.get("skill_key")
    if not app_id or not key:
        return False
    for app in snapshot.get("apps", []):
        if app.get("app_id") != app_id:
            continue
        return any(
            item.get("key") == key and item.get("kind") == "read"
            for item in app.get("operations", [])
        ) or any(item.get("key") == key for item in app.get("queries", []))
    return False


async def prepare_read_grounding(
    *, principal_id: str, workspace_id: str, question: str
) -> GroundedRead:
    """Reuse bounded, current authorized discovery, without executing a read.

    A failed or incomplete discovery is not evidence of absent records. The
    existing tools remain available for ordinary discovery and retry.
    """
    from app.services.workspace_resource_search import discover_workspace_resources

    question = question.strip()[:500]
    if len(question) < 2:
        return GroundedRead()
    try:
        async with asyncio.timeout(5):
            result = await discover_workspace_resources(
                user_id=principal_id,
                workspace_id=workspace_id,
                query=question,
                limit=4,
                ranking_mode="lexical",
                source_contracts_only=True,
            )
    except Exception as exc:
        logger.info("Initial read grounding unavailable: %s", type(exc).__name__)
        return GroundedRead()
    if not result.get("results"):
        return GroundedRead()
    logger.info(
        "Initial read grounding sources=%s incomplete=%s",
        len(result["results"]),
        bool(result.get("has_more")),
    )
    # Escape markup delimiters so metadata cannot forge a host context block.
    payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e")
    context = (
        "\n\n"
        + wrap_injected_context("current_read_contracts", payload)
        + "\n"
        + wrap_system_context(
            "read_contract_selection",
            "These are current, permission-filtered source addresses and declared "
            "read contracts, not record evidence. Select by the requested facts and "
            "the contract's declared inputs and result meaning. When the question "
            "needs individual records, counts, status, or facts across multiple "
            "sources, prefer the matching complete source-record query and read each "
            "necessary source. Use a specialized aggregate/report only when it "
            "actually answers the requested scope. A report's empty filtered result "
            "does not prove the referenced records do not exist, that they are settled, "
            "or that an unrelated collection is empty. Resolve named entities to real "
            "identifiers when a contract needs IDs; do not supply display names as IDs. "
            "Use a prepared page tool for a matching Track when the question needs a bounded overview or the exact filter fields are not yet known. A prepared source tool supports the whole declared schema. Otherwise use the supplied exact App, query key, generation and declared parameters. "
            "Use normal discovery by source name if a necessary source or contract is missing. "
            "Load a more specialized procedure only if its declared purpose is needed. "
            "Every subsequent read or action still passes live authority and review.",
        )
    )

    return GroundedRead(context, tuple(result["results"]))


def build_grounded_read_tools(grounding: GroundedRead, tools: list) -> list:
    """Materialize typed, bound aliases for the ordinary governed-query handler.

    No model-supplied App, capability key, or generation enters the wrapper.
    Its existing run broker and governed engine still validate every call.
    """
    from app.agentive.harness.pydantic_ai_compat import build_integral_json_schema_tool

    base = next(
        (tool for tool in tools if tool.name == "integral_governed_query"), None
    )
    if base is None:
        return []
    result = []
    seen = {tool.name for tool in tools}

    def bind(arguments, fixed=None, allowed=None):
        async def read(ctx, **params):
            if allowed is not None and not set(params).issubset(allowed):
                return {
                    "error": True,
                    "error_code": "invalid_arguments",
                    "message": "Use only the declared page parameters; use the full source query for filters.",
                }
            return await base.function(
                ctx, **arguments, params={**params, **(fixed or {})}
            )

        return read

    for row in grounding.sources:
        for query in row.get("read_queries", []):
            schema = query.get("input_schema")
            args = {
                **(row.get("query_invoke_args") or {}),
                **(query.get("arguments") or {}),
            }
            key = query.get("capability_key")
            if (
                not query.get("input_schema_complete")
                or not isinstance(schema, dict)
                or schema.get("type") != "object"
                or not key
                or args.get("mode") != "declared_capability"
                or args.get("app_id") != row.get("id")
                or not args.get("catalogue_generation")
            ):
                continue
            args = {
                "mode": "declared_capability",
                "app_id": args["app_id"],
                "capability_key": key,
                "catalogue_generation": args["catalogue_generation"],
            }
            suffix = hashlib.sha256(f"{args['app_id']}:{key}".encode()).hexdigest()[:8]
            name = (
                "integral_source_"
                + re.sub(r"[^a-zA-Z0-9_]", "_", str(key))[:38]
                + "_"
                + suffix
            )
            if name in seen:
                continue
            description = (
                f"Read {row.get('name', 'this App')} using {query.get('name', key)}: "
                f"{query.get('description', '')}. This is a read-only declared query; "
                "supply only its typed parameters. Source tracks: "
                + ", ".join(str(t.get("name", "")) for t in row.get("tracks", []))
            )[:1200]
            tool = build_integral_json_schema_tool(
                function=bind(args),
                name=name,
                description=description,
                json_schema=schema,
                prepare=None,
                defer_loading=False,
            )
            tool.metadata = {"integral_op_class": "read"}
            result.append(tool)
            seen.add(name)
            properties = schema.get("properties") or {}
            if (
                {"track", "filters", "count_only", "group_by"}.issubset(properties)
                and properties["track"].get("type") == "string"
                and set(schema.get("required") or []) <= {"track"}
            ):
                # A bounded page is a strict subset of a structured declared
                # read. The host supplies the exact admitted Track title; no
                # guessed selector or complex filter is needed for discovery.
                page_schema = {
                    "type": "object",
                    "properties": {
                        key: properties[key]
                        for key in ("limit", "cursor", "fields")
                        if key in properties
                    },
                    "additionalProperties": False,
                }
                for track in row.get("tracks", [])[:2]:
                    if not track.get("unique_title") or not track.get("name"):
                        continue
                    title = track["name"]
                    label = f"{row.get('name', '')}_{title}"
                    track_suffix = hashlib.sha256(
                        f"{args['app_id']}:{key}:{track['id']}".encode()
                    ).hexdigest()[:8]
                    track_name = (
                        "integral_page_"
                        + re.sub(r"[^a-zA-Z0-9_]", "_", label)[:39]
                        + "_"
                        + track_suffix
                    )
                    if track_name in seen:
                        continue
                    page_tool = build_integral_json_schema_tool(
                        function=bind(
                            args, {"track": title}, frozenset(page_schema["properties"])
                        ),
                        name=track_name,
                        description=f"Read a bounded current record page from {row.get('name')} / {title}. Use this for a record-level overview. Omit fields for the declared compact defaults; continue with the returned cursor when needed. No filters or source selector are required.",
                        json_schema=page_schema,
                        prepare=None,
                        defer_loading=False,
                    )
                    page_tool.metadata = {"integral_op_class": "read"}
                    result.append(page_tool)
                    seen.add(track_name)
            if len(result) >= 12:
                return result
    return result
