"""Host-bound profile tools using Pydantic AI's public JSON Schema tool adapter."""

from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass, replace

from jvspatial.core.context import get_default_context
from jvspatial.db.postgres import PostgresDB

from app.api.errors import InsufficientPermissionsError
from app.contracts.operations import canonical_request_hash
from app.services.app_operations.transaction_scope import postgres_graph_transaction
from app.services.profile_operation_runtime import (
    ProfileInvocation,
    current_profile_grant,
    invoke_profile_operation,
)


@dataclass(frozen=True)
class Requester:
    workspace: str
    profile: str
    publication: int
    channel: str
    identifier: str
    provision: str


def _tool_read_scope():
    """Use one checkout for one check on a plain, unbound Postgres store.

    Leave decorated databases and caller-owned transactions alone. Never
    hold a connection during model I/O, channel admission or tool execution.
    """
    db = get_default_context().database
    if type(db) is PostgresDB:
        return postgres_graph_transaction(db)
    return nullcontext()


async def _read_tool_grant(invocation):
    async with _tool_read_scope():
        return await current_profile_grant(invocation)


async def load_profile_operations(workspace, profile, publication):
    """Resolve the exact signed catalogue shared by public and staff hosts."""
    from app.agentive.services import profile_management
    from app.agentive.services.profile_capability_settings import _load
    from app.agentive.services.profile_grants import _candidate, _enabled
    from app.services.app_operations.registry import get_app_operation

    if not _enabled(workspace):
        return {}, ""
    config = await profile_management.record(workspace)
    grants = (
        config.profile_operation_grants.get(profile, {}).get("apps", {})
        if config
        else {}
    )
    bindings, instructions = {}, []
    for app_id, saved in grants.items():
        async with _tool_read_scope():
            _, _, rows, _ = await _load(
                saved["issuer"],
                workspace,
                _candidate(config, profile, app_id),
                serving=True,
            )
        for operation in saved.get("contracts", {}):
            row = rows[operation]
            if row["type"] == "skill":
                if saved["modes"][operation] != "off" and row.get("instructions"):
                    instructions.append(row["instructions"])
                continue
            if row["type"] not in {"read", "direct", "staged"}:
                continue
            ancestry, key = [], operation
            while key in saved["within_skill"]:
                key = saved["within_skill"][key]
                if key in ancestry:
                    raise InsufficientPermissionsError("Cyclic skill")
                ancestry.append(key)
            invocation = ProfileInvocation(
                workspace,
                profile,
                publication,
                app_id,
                operation,
                tuple(reversed(ancestry)),
            )
            grant = await _read_tool_grant(invocation)
            spec = get_app_operation(workspace, app_id, operation)
            if not spec or not grant.policy_id:
                raise InsufficientPermissionsError("Profile operation unavailable")
            name = (
                "app_"
                + canonical_request_hash({"app": app_id, "operation": operation})[:24]
            )
            schema = deepcopy(spec["input_schema"])
            authorization = spec.get("authorization") or {}
            if authorization.get("target_resolver"):
                resolved = {
                    target["input"] for target in authorization.get("targets", [])
                }
                schema["properties"] = {
                    k: v for k, v in schema["properties"].items() if k not in resolved
                }
                schema["required"] = [
                    k for k in schema.get("required", []) if k not in resolved
                ]
            bindings[name] = (
                invocation,
                grant,
                {
                    "description": (
                        f"{operation}: {spec.get('description') or spec['name']}"
                    ),
                    "input_schema": schema,
                },
            )
    return bindings, "\n\n".join(instructions)


def build_profile_operation_tools(bindings, admitted, *, event_id, requester=None):
    """Adapt exact signed operations without exposing host authority as arguments."""
    from app.agentive.harness.pydantic_ai_compat import (
        ModelRetry,
        build_integral_json_schema_tool,
    )
    from app.services.hooks.errors import ToolValidationFailedError
    from app.services.hooks.tool_dispatch import validate_input

    def argument_validator(schema):
        async def validate(ctx, **arguments):
            # Tool.from_schema skips schema validation. Its supported validator
            # allows correction before invocation; the broker still revalidates
            # the authoritative schema, authority and resolved targets afterwards.
            try:
                validate_input(arguments, schema)
            except ToolValidationFailedError:
                raise ModelRetry(
                    "Arguments must match this tool's disclosed JSON schema. "
                    "Use only declared properties and required values. "
                    "A tool with no properties takes exactly {}."
                ) from None

        return validate

    def handler(invocation):
        async def invoke(ctx, **arguments):
            return await invoke_profile_operation(invocation, arguments, admitted)

        return invoke

    def preparation(invocation, expected):
        async def prepare(ctx, definition):
            if not await admitted() or await _read_tool_grant(invocation) != expected:
                raise InsufficientPermissionsError("Profile capability changed")
            return definition

        return prepare

    tools = []
    for name, (invocation, grant, declaration) in bindings.items():
        invocation = replace(
            invocation, event_id=event_id, requester=deepcopy(requester)
        )
        tools.append(
            build_integral_json_schema_tool(
                function=handler(invocation),
                name=name,
                description=declaration["description"],
                json_schema=declaration["input_schema"],
                prepare=preparation(invocation, grant),
                defer_loading=False,
                sequential=True,
                args_validator=argument_validator(declaration["input_schema"]),
                max_retries=1,
            )
        )
    return tools


async def profile_reply(requester, prompt, admitted, complete, *, event_id=""):
    """Run a bounded public turn with its current App tools and skill instructions."""
    from app.agentive.services.web_chat_profile_inference import ProfileModelInput

    if not await admitted():
        raise InsufficientPermissionsError("Profile channel unavailable")
    bindings, instructions = await load_profile_operations(
        requester.workspace, requester.profile, requester.publication
    )
    if not bindings:
        return await complete(prompt)
    # Transport-verified identity and history are context, never tool arguments.
    context = {
        "channel": requester.channel,
        "identifier": requester.identifier,
        "scope": requester.provision,
        "event_id": event_id,
        "message": prompt.visitor_text,
        "history": [list(turn) for turn in prompt.history],
    }
    tools = build_profile_operation_tools(
        bindings, admitted, event_id=event_id, requester=context
    )
    enriched = ProfileModelInput(
        ProfileModelInput.SYSTEM,
        prompt.persona,
        prompt.history,
        prompt.visitor_text,
        tuple(tools),
        instructions,
    )
    reply = await complete(enriched)
    for invocation, expected, _ in bindings.values():
        if await _read_tool_grant(invocation) != expected or not await admitted():
            raise InsufficientPermissionsError("Profile result release denied")
    return reply
