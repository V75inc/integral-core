"""Adapt Integral's current capability broker to Pydantic AI function tools."""

from __future__ import annotations

import asyncio
import hashlib
import json
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Collection, Sequence
from urllib.parse import quote

from app.agentive.harness.capability_search import (
    build_search_capabilities_tool,
)
from app.agentive.harness.contracts import HarnessExecutionScope
from app.agentive.harness.effect_reconciliation import BUILD_PRE_EFFECT_ERRORS
from app.agentive.harness.pydantic_ai_compat import (
    CallDeferred,
    ModelRetry,
    RunContext,
    Tool,
    ToolReturn,
    build_integral_json_schema_tool,
)
from app.agentive.harness.tool_argument_adapter import normalize_tool_arguments
from app.agentive.harness.turn_progress import TurnProgress
from app.schemas.agentive.work import WorkExecutionContext
from app.services.notification_paths import entry_path

# Fallback visibility for broker fixtures or runtimes without a projected skill
# catalogue. A resident run with skills configured starts with unified
# capability search, which reveals matching unowned tools and loads
# skill-owned tools through Pydantic AI's Skills capability.
_ALWAYS_AVAILABLE_TOOLS = frozenset(
    {
        "integral_get_scope",
        "integral_list_workspaces",
        "integral_list_apps",
        "integral_list_tracks",
        "integral_query_entries",
        "integral_check_design_coverage",
        "integral_propose_design",
        "integral_build_approved_design",
        "integral_verify_build",
    }
)
# App setup is one declared proposal/build contract. Its implementation still
# invokes these authorized primitives through Core, but exposing them as
# separate model tools bypasses the saved blueprint and opens redundant
# staging dialogues. This is API composition, not user-text intent routing.
_BUILD_IMPLEMENTATION_TOOLS = frozenset(
    {
        "integral_create_app",
        "integral_create_app_track",
        "integral_register_track_template",
    }
)
_REQUIRED_SKILLS_BY_TOOL = {
    "integral_check_design_coverage": "integral-scaffold",
    "integral_propose_design": "integral-scaffold",
    "integral_build_approved_design": "integral-scaffold",
    "integral_verify_build": "integral-scaffold",
}
_VALIDATION_RETRY_TOOLS = frozenset({"integral_create_entry", "integral_schedule_task"})
_VALIDATION_RETRY_ERRORS = frozenset({"invalid_arguments", "missing_argument"})


def _resource_links_for_model(
    payload: dict[str, Any], *, _depth: int = 0
) -> dict[str, Any]:
    """Supply canonical navigation URLs on Core resource read results.

    Node identifiers are opaque. The adapter renders the route rather than
    asking each model to infer how a graph identifier becomes a product URL.
    This is presentation only; the original ID and broker receipt are retained.
    """
    paths = {
        "n.WorkspaceApp.": "apps",
        "n.Track.": "tracks",
        "n.Entry.": "entries",
    }

    def resource(item):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            return item
        identifier = item["id"]
        track_id = item.get("track_id")
        if (
            identifier.startswith("n.Entry.")
            and isinstance(track_id, str)
            and track_id.strip()
        ):
            # Chat copies ``url`` exactly. The product deep link opens the
            # entry on its track; ``/entries/{id}`` is only the full-page
            # fallback when the parent track is unknown.
            return {**item, "url": entry_path(identifier, track_id.strip())}
        for prefix, path in paths.items():
            if identifier.startswith(prefix):
                return {**item, "url": f"/{path}/{quote(identifier, safe='')}"}
        return item

    enriched = resource(payload)
    boundary = payload.get("boundary") or payload.get("refused")
    if (
        _depth == 0
        and isinstance(boundary, dict)
        and boundary.get("declared_query_required") is True
        and not payload.get("recovery")
    ):
        # A generic-search boundary is not an App read denial or an empty
        # collection. Advertise discovery; never grant authority or dispatch.
        enriched = {
            **enriched,
            "recovery": {
                "tool": "integral_find_workspace_resources",
                "required_input": "query",
                "message": (
                    "These App records were not read. Discover the relevant "
                    "installed App and its current read contracts using the "
                    "user's information need. Prefer a matching complete "
                    "read_queries contract via integral_governed_query; "
                    "otherwise invoke a matching declared read tool. "
                    "Follow next_offset if more sources are needed. "
                    "Do not report zero records or unavailable workspace access "
                    "based on this generic boundary."
                ),
            },
        }
    # App contracts choose their own collection names. Recognize resources by
    # their canonical IDs, not domain vocabulary; inspect only direct list
    # members, never nested record fields or private receipt metadata.
    for collection, items in payload.items():
        if not collection.startswith("_") and isinstance(items, list):
            enriched = {**enriched, collection: [resource(item) for item in items]}
    # Registered App reads use Core's {tool_key, output} envelope. Project
    # that one known wrapper too, so a returned record already has a usable
    # source link without another resolve/open-view model round-trip. Never
    # recurse through arbitrary record fields or alter the receipt/source.
    if _depth == 0 and isinstance(payload.get("output"), dict):
        enriched = {
            **enriched,
            "output": _resource_links_for_model(payload["output"], _depth=1),
        }
    return enriched


def _schema_preserving_result(source: str, name: str, result: dict[str, Any]) -> bool:
    """Classify only Core's proven non-schema effects, never App/model claims.

    This affects remembered form hints only. It does not classify writes as
    reads, retain record facts, or bypass live admission or approval.
    """
    if source != "core":
        return False
    if name == "integral_create_entry":
        if result.get("error") is True:
            return result.get("error_code") in {"invalid_arguments", "missing_argument"}
        return (
            result.get("_kind") == "batched_op" and result.get("kind") == "create_entry"
        )
    if result.get("error"):
        return False
    return (name, result.get("_kind")) in {
        ("integral_begin_batch", "batch_opened"),
        ("integral_cancel_batch", "batch_cancelled"),
    }


def _idempotency_key(run_id: str, tool_call_id: str | None, tool_name: str) -> str:
    identity = "\0".join((run_id, tool_call_id or "", tool_name))
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return f"native:{digest}"


def _tool_work_context(
    parent: WorkExecutionContext, tool_call_id: str | None, tool_name: str
) -> WorkExecutionContext:
    """Bind a persisted model call to its own durable logical effect slot.

    A replayed call keeps its slot across WorkItem attempts. Distinct calls
    never share the parent turn's slot, even when they invoke the same tool.
    Authority fields remain host-owned and unchanged.
    """
    from app.agentive.services.work_execution import effect_key
    from app.schemas.agentive.work import WorkError

    if not tool_call_id:
        raise WorkError("work.logical_step_missing", "tool call identity is required")
    identity = "\0".join((parent.logical_step_key, tool_call_id, tool_name))
    logical_step = "tool:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return parent.model_copy(
        update={
            "logical_step_key": logical_step,
            "effect_key": effect_key(
                work_item_id=parent.work_item_id, logical_step_key=logical_step
            ),
        }
    )


def _make_handler(
    *,
    scope: HarnessExecutionScope,
    capability_name: str,
    capability_source: str,
    capability_op_class: str,
    input_schema: dict[str, Any],
    skill_allowlist: tuple[str, ...],
    invoke_declared: Callable[..., Any],
    work_execution_context: WorkExecutionContext | None,
    call_state: dict[str, Any],
    no_workspace_writes: bool,
    design_only: bool,
    workflow_skills: frozenset[str] = frozenset(),
    conversation_id: str | None = None,
):
    """Freeze capability identity and host scope into one function tool."""

    call_state.setdefault("turn_progress", TurnProgress())
    build_attempted = False
    build_validation_failures = 0
    guard_validation = (
        capability_source == "core"
        and capability_op_class == "propose"
        and capability_name in _VALIDATION_RETRY_TOOLS
    )
    rejected_arguments: set[str] = set()

    async def effective_operation(arguments: dict[str, Any]) -> str:
        effective_op_class = capability_op_class
        if capability_name == "integral_invoke_app_operation":
            from app.agentive.services.capability_broker import is_declared_app_read

            if await is_declared_app_read(
                principal_id=scope.principal_id,
                workspace_id=scope.workspace_id,
                run_id=scope.run_id,
                arguments=arguments,
            ):
                effective_op_class = "read"
        elif capability_name == "integral_call_workspace_tool":
            from app.api.errors import ResourceNotFoundError
            from app.services.workspace_tools import (
                is_agent_callable,
                is_write_tool,
                lookup_workspace_tool,
            )

            try:
                registered = lookup_workspace_tool(
                    scope.workspace_id, str(arguments.get("tool_key") or "")
                )
            except ResourceNotFoundError:
                registered = None
            if (
                registered is not None
                and is_agent_callable(registered)
                and not await asyncio.to_thread(is_write_tool, registered)
            ):
                # The wrapper also supports staged writes, but a currently
                # registered read tool is valid in a read-only turn. Dispatch
                # still rechecks membership, privilege and owning-App access.
                effective_op_class = "read"
        return effective_op_class

    async def invoke_tool(ctx: RunContext[Any], **arguments: Any) -> Any:
        """Re-resolve access and bind effect evidence to this individual call."""
        from app.middleware.permissions_cache import isolated_permissions_cache

        with isolated_permissions_cache():
            effective_op_class = await effective_operation(arguments)
            result = await invoke_current_tool(ctx, effective_op_class, **arguments)
            # A staged/direct effect receipt always wins over the earlier
            # read classification if registration changed during dispatch.
            if capability_op_class != "read" and result.get("_kind"):
                effective_op_class = capability_op_class
            call_state["turn_progress"].observe(
                capability_name,
                normalize_tool_arguments(arguments, input_schema),
                result,
                is_read=effective_op_class == "read",
            )
            if effective_op_class == "read":
                from app.services.retrieval.history import (
                    RETRIEVAL_EVIDENCE,
                    RETRIEVAL_TOOLS,
                    retrieval_result_evidence,
                )

                if capability_name in RETRIEVAL_TOOLS:
                    return ToolReturn(
                        result,
                        metadata={
                            RETRIEVAL_EVIDENCE: retrieval_result_evidence(
                                result, tool_name=capability_name
                            )
                        },
                    )
            if capability_op_class != "read" and effective_op_class == "read":
                # Framework metadata is checkpointed, never sourced from model
                # arguments or an App payload. Classify calls, not tool names.
                return ToolReturn(result, metadata={"integral_effect_v1": "read"})
            if _schema_preserving_result(capability_source, capability_name, result):
                return ToolReturn(
                    result, metadata={"integral_schema_effect_v1": "preserve"}
                )
            return result

    async def invoke_current_tool(
        ctx: RunContext[Any], effective_op_class: str, **arguments: Any
    ) -> dict[str, Any]:
        """Invoke the declared capability with server-bound identity."""

        nonlocal build_attempted, build_validation_failures
        if capability_name == "integral_build_approved_design":
            # Clarification completion is exclusively pre-build. Even an
            # unknown/denied outcome must not be hidden by a later question.
            call_state["scaffold_build_attempted"] = True
        if call_state.get("scaffold_pending_clarification") and capability_name in {
            "integral_propose_design",
            "integral_check_design_coverage",
            "integral_build_approved_design",
        }:
            # A question queued earlier in the same model response is a real
            # pause, not permission to guess its answer and continue building.
            return {
                "error": True,
                "error_code": "clarification_pending",
                "message": "Ask the queued question and wait for the user's answer.",
                "retryable": False,
            }
        if call_state.get("relational_report_subjects"):
            return {
                "error": True,
                "error_code": "direct_report_ready",
                "message": "Direct read-only report ready. No other operation was attempted.",
                "retryable": False,
            }
        call_state["attempted"] += 1
        if effective_op_class != "read" and capability_name != "integral_ask_user":
            # A question only queues clarification, not a new workspace write.
            # A prior pre-effect refusal is not evidence about a new write.
            # Clear before admission/dispatch, including exceptions or denials.
            call_state.pop("build_plan_repair_pending", None)
        arguments = normalize_tool_arguments(arguments, input_schema)
        if no_workspace_writes and effective_op_class != "read":
            return {
                "error": True,
                "error_code": "user_no_workspace_writes",
                "message": (
                    "The user explicitly asked not to save or create anything. "
                    "Do not call write, batch, proposal, or direct-action tools "
                    "for this turn. Answer in chat only."
                ),
                "retryable": False,
            }
        if (
            design_only
            and capability_op_class != "read"
            and capability_name != "integral_propose_design"
        ):
            return {
                "error": True,
                "error_code": "design_proposal_only",
                "message": (
                    "This turn asked for an App design only. Read the substrate "
                    "and save the design with integral_propose_design; wait for "
                    "the user's affirmation before any staged or direct write."
                ),
                "retryable": False,
            }
        # A saved App design governs its build, not unrelated resource work.
        # Ordinary tools retain skill, policy, scope and staging admission.
        if capability_name == "integral_propose_design":
            if call_state.get("approved_design_ready"):
                return {
                    "error": True,
                    "error_code": "approved_design_immutable",
                    "message": (
                        "This design is approved for this turn. Build the saved "
                        "design; do not replace it with another proposal."
                    ),
                    "retryable": False,
                }
            call_state["proposal_attempted"] = True
        if capability_name == "integral_check_design_coverage":
            call_state["scaffold_coverage_attempted"] = True
        if capability_name == "integral_build_approved_design" and build_attempted:
            return {
                "error": True,
                "error_code": "build_already_attempted",
                "message": (
                    "The approved build was already attempted in this turn. "
                    "Do not call the build tool again or claim success. "
                    "Report the first build result to the user."
                ),
                "retryable": False,
            }
        required_skill = _REQUIRED_SKILLS_BY_TOOL.get(capability_name)
        saved_design_build = (
            capability_name == "integral_build_approved_design"
            and bool(
                call_state.get("approved_design_ready")
                or call_state.get("pending_design")
            )
        )
        # A saved-design continuation can apply without reloading the scaffold
        # procedure. Its permission-checked readback must remain callable too;
        # otherwise the next public Pydantic tool preparation hides the very
        # verifier required by the completion validator. This is per-run host
        # state, never a model argument, and the broker still checks the exact
        # owned design/revision/receipt and current resource permissions.
        saved_design_readback = (
            capability_name == "integral_verify_build"
            and call_state.get("build_succeeded") is True
        )
        if (
            required_skill
            and required_skill not in ctx.active_capability_ids
            and not saved_design_build
            and not saved_design_readback
        ):
            return {
                "error": True,
                "error_code": "required_skill_not_loaded",
                "message": (
                    f"Load the {required_skill} skill with load_capability before "
                    f"calling {capability_name}. Use the initial capability "
                    "search results or search_capabilities to find it."
                ),
                "retryable": False,
            }
        if (
            effective_op_class != "read"
            and workflow_skills
            and not workflow_skills.intersection(ctx.active_capability_ids)
            and not saved_design_build
        ):
            return {
                "error": True,
                "error_code": "required_skill_not_loaded",
                "message": (
                    "Load the relevant authorized workflow with load_capability "
                    "before proposing this change, then follow its procedure. "
                    "The skills declaring this tool are: "
                    + ", ".join(sorted(workflow_skills))
                    + ". Choose the one that fits the user's request."
                    + (
                        " The loaded attachment workflow uses "
                        "integral_file_uploaded_document with an explicit source "
                        "and create/update/attach mode. If content is already saved, "
                        "use attach; do not rewrite it. Load integral-entries only "
                        "for a separate requested record edit or deliberate broader "
                        "composition, not to omit a requested source attachment."
                        if "integral-attachments" in ctx.active_capability_ids
                        and capability_name
                        in {
                            "integral_create_entry",
                            "integral_update_entry",
                            "integral_file_content",
                        }
                        else ""
                    )
                ),
                "retryable": False,
            }
        if guard_validation:
            # These Core proposal tools run sequentially. Remember only
            # fingerprints of rejected inputs for the current model run.
            argument_fingerprint = hashlib.sha256(
                json.dumps(arguments, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            if (
                argument_fingerprint in rejected_arguments
                or len(rejected_arguments) >= 2
            ):
                can_correct = len(rejected_arguments) < 2
                return {
                    "error": True,
                    "error_code": "invalid_arguments",
                    "message": (
                        "These arguments were already rejected. Use the previous "
                        "validation detail to correct the failing input before retrying."
                        if can_correct
                        else "Validation correction attempts are exhausted for this "
                        "tool in this turn. Explain the remaining problem and report "
                        "only changes with a confirmed proposal or application receipt."
                    ),
                    "retryable": can_correct,
                }
        # Pydantic AI owns execution and accounting. The progress observer sees
        # the outcome only after this live authorization/dispatch path; it must
        # never replace a read or effect with a cached earlier result.
        if capability_name == "integral_build_approved_design":
            if not call_state.get("approved_design_ready"):
                if call_state.get("pending_design"):
                    from app.agentive.harness.design_approval import (
                        DesignDecisionRequired,
                        authorize_pending_design_build,
                    )

                    try:
                        call_state["approved_design_ready"] = (
                            await authorize_pending_design_build(
                                scope=scope,
                                expected_user_turn=call_state["active_user_turn"],
                                expected_utterance=call_state["active_user_text"],
                                work_context=work_execution_context,
                            )
                        )
                    except DesignDecisionRequired as exc:
                        call_state["design_decision_required"] = str(exc)
                        call_state["approved_design_ready"] = False
                        return {
                            "error": True,
                            "error_code": "design_decision_required",
                            "message": str(exc),
                            "retryable": False,
                        }
                    except Exception:
                        return {
                            "error": True,
                            "error_code": "design_approval_conflict",
                            "message": (
                                "Core could not persist approval for the current "
                                "design and run. Do not execute or replace the "
                                "design. Resolve by reading current state."
                            ),
                            "retryable": False,
                        }
                if not call_state.get("approved_design_ready"):
                    return {
                        "error": True,
                        "error_code": "design_approval_required",
                        "message": (
                            "No current approved design is ready. Do not build; "
                            "respond to the user or save a requested revision."
                        ),
                        "retryable": False,
                    }
            # This macro may create a complete multi-node App. Permit one
            # dispatch per model turn so a rejected result cannot trigger a
            # repeated batch (and repeated full-plan context) in the same run.
            build_attempted = True

        tool_work_context = (
            _tool_work_context(
                work_execution_context, ctx.tool_call_id, capability_name
            )
            if work_execution_context is not None
            else None
        )

        defer_approval = (
            call_state.get("native_deferred_approvals")
            and tool_work_context is not None
            and capability_source == "core"
            and capability_op_class == "propose"
            and capability_name
            in {
                "integral_create_entry",
                "integral_attach_uploaded_file_to_entry",
            }
        )

        async def dispatch() -> Any:
            connector_id = None
            if capability_source == "connector":
                from app.agentive.connectors.connector_resolution import ResolutionError
                from app.agentive.connectors.tool_binding import (
                    resolve_mounted_tool_connector,
                )
                from app.schemas.capability_broker import CapabilityResult

                try:
                    connector, _ = await resolve_mounted_tool_connector(
                        workspace_id=scope.workspace_id,
                        principal_id=scope.principal_id,
                        capability_key=capability_name,
                    )
                except ResolutionError as exc:
                    return CapabilityResult(
                        ok=False,
                        error_code=exc.error_code,
                        message="Connector tool is unavailable in this scope.",
                    )
                connector_id = str(connector.id)
            from app.agentive.services.proposal_origin import bind_deferred_proposal

            with (
                bind_deferred_proposal(tool_work_context)
                if defer_approval and tool_work_context is not None
                else nullcontext()
            ):
                return await invoke_declared(
                    principal_id=scope.principal_id,
                    workspace_id=scope.workspace_id,
                    capability_key=capability_name,
                    origin="chat",
                    source=capability_source,
                    connector_id=connector_id,
                    op_class=capability_op_class,
                    arguments=arguments,
                    run_id=scope.run_id,
                    work_execution_context=tool_work_context,
                    idempotency_key=_idempotency_key(
                        scope.run_id, ctx.tool_call_id, capability_name
                    ),
                    session_id=conversation_id or scope.session_id,
                    skill_tools_required=(
                        list(skill_allowlist) if skill_allowlist else None
                    ),
                )

        if work_execution_context is None or (
            capability_source == "core"
            and capability_op_class == "propose"
            and capability_name
            in {
                "integral_prepare_document_attachment",
                "integral_attach_uploaded_file_to_entry",
                "integral_file_uploaded_document",
            }
        ):
            # The broker delegates this specific recoverable multi-stage
            # operation to short worker-fenced graph transactions. Its blob
            # I/O must not inherit the generic outer effect transaction.
            result = await dispatch()
        else:
            from app.agentive.services.capability_adapters import AdapterError
            from app.agentive.services.capability_broker import (
                record_rolled_back_refusal,
            )
            from app.agentive.services.work_items import authorized_work_item_effect
            from app.services.app_operations.transaction_scope import (
                OperationTransactionRolledBack,
            )

            result = None
            try:
                async with authorized_work_item_effect(work_execution_context):
                    if capability_name == "integral_get_attachment_text":
                        from app.agentive.work_models import WorkItem
                        from app.services.chat_turn_attachments import (
                            assert_chat_attachment_read_inputs,
                        )

                        item = await WorkItem.get(
                            f"o.WorkItem.{work_execution_context.work_item_id}"
                        )
                        await assert_chat_attachment_read_inputs(item=item)
                    result = await dispatch()
            except OperationTransactionRolledBack as exc:
                # The broker converted an adapter refusal to a result inside
                # the now-rolled-back scope. Persist only its failure receipt
                # after rollback; never retry the adapter or commit partial work.
                cause = exc.__cause__
                if (
                    result is None
                    or result.ok
                    or capability_source != "core"
                    or capability_op_class != "propose"
                    or not isinstance(cause, AdapterError)
                    or cause.error_code != result.error_code
                ):
                    raise
                result = await record_rolled_back_refusal(
                    result=result,
                    context=tool_work_context,
                    source=capability_source,
                    op_class=capability_op_class,
                    arguments=arguments,
                )
        if (
            defer_approval
            and result.ok
            and result.receipt is not None
            and result.receipt.status == "waiting_for_human"
        ):
            from app.agentive.staging import get_token

            token = result.data.get("token") if isinstance(result.data, dict) else ""
            staged = await get_token(token) if token else None
            proof = (staged.origin_proof or {}) if staged is not None else {}
            if (
                proof.get("requires_deferred_link") is True
                and tool_work_context is not None
                and proof.get("work_item_id") == tool_work_context.work_item_id
                and proof.get("run_id") == tool_work_context.run_id
                and proof.get("effect_key") == tool_work_context.effect_key
            ):
                # StepPersistence captures the frontier after the broker commits
                # the proposal and its requirement for a linked approval.
                raise CallDeferred()
        model_result = _resource_links_for_model(result.for_model())
        if (
            capability_source == "core"
            and capability_name == "integral_recall_relationships"
            and arguments.get("presentation", "report") == "report"
            and work_execution_context is not None
            and call_state["attempted"] == 1
            and result.ok
        ):
            # The final answer is rendered from a fresh, scoped read, never
            # from the model's paraphrase or cached tool evidence.
            call_state["relational_report_subjects"] = list(arguments["subjects"])
            call_state["turn_progress"].reason = (
                "Direct relational report collected; Core renders the verified evidence."
            )
            return {
                "relational_report_ready": True,
                "note": "Core will render the current evidence report. Finish with a brief acknowledgment.",
            }
        if guard_validation:
            if result.ok:
                rejected_arguments.clear()
            elif result.error_code in _VALIDATION_RETRY_ERRORS:
                rejected_arguments.add(argument_fingerprint)
                can_correct = len(rejected_arguments) < 2
                model_result["retryable"] = can_correct
                model_result.pop("next_tool", None)
                # Keep Core's existing model-facing detail. Public chat stores
                # only the stable error code and its fixed diagnostic text.
                model_result["message"] = (
                    f"{result.message} This attempt did not stage a proposal. "
                    + (
                        "Correct the failing input against the current tool and "
                        "target schema before retrying once. Ask for any required "
                        "information you cannot infer from verified context."
                        if can_correct
                        else "Stop retrying this tool in this turn. Explain the "
                        "remaining problem and distinguish proposals awaiting "
                        "approval from changes that were applied."
                    )
                )
        if capability_name == "integral_get_attachment_text" and result.ok:
            source_url = model_result.get("source_url")
            if source_url:
                call_state.setdefault("attachment_source_links", {})[source_url] = {
                    "url": source_url,
                    "label": model_result.get("filename") or "Open source file",
                }
        executed = model_result.get("execute_result")
        if (
            not isinstance(executed, dict)
            and model_result.get("_kind") == "unstaged_write"
        ):
            executed = model_result.get("result")
        if not isinstance(executed, dict) and capability_op_class == "execute":
            executed = model_result
        if result.ok and (
            isinstance(executed, dict) or capability_name == "integral_verify_build"
        ):
            from app.services.completion_links import completion_links, completion_refs

            completed = completion_refs(
                (
                    model_result
                    if capability_name == "integral_verify_build"
                    else executed
                ),
                str(
                    model_result.get("kind")
                    or capability_name.removeprefix("integral_")
                ),
                arguments,
            )
            prior = call_state.get("completed_resource_refs") or []
            refs = {
                (r.get("kind"), r.get("id")): r
                for r in [*prior, *completed]
                if isinstance(r, dict)
            }
            call_state["completed_resource_refs"] = list(refs.values())
            try:
                links = await completion_links(
                    {"resources": list(refs.values())},
                    kind="completed",
                    arguments={},
                    user_id=scope.principal_id,
                    workspace_id=scope.workspace_id,
                )
            except (
                Exception
            ):  # noqa: BLE001 — presentation cannot invalidate a committed action
                links = []
            model_result["result_links"] = links
            call_state["completed_resource_links"] = links

        if (
            capability_source == "connector"
            and capability_op_class == "read"
            and result.ok
            and not result.replayed
            and result.receipt is not None
            and result.receipt.step_id
        ):
            from app.services.tool_source_observations import source_projection

            if source_projection(result.data) is not None:
                model_result["_observation_ref"] = {
                    "kind": "tool_observation",
                    "id": result.receipt.step_id,
                    "session_id": scope.session_id,
                }
        if (
            capability_source == "core"
            and capability_name == "integral_build_approved_design"
            and not result.ok
            and result.error_code == "design_decision_required"
        ):
            call_state["design_decision_required"] = result.message
            call_state["approved_design_ready"] = False
        if capability_name == "integral_build_approved_design":
            call_state["build_succeeded"] = bool(result.ok)
            if result.ok:
                # The approved design is now applied. Do not keep rejecting
                # subsequent actions as if its original proposal were pending.
                call_state["pending_design"] = False
                call_state["approved_design_ready"] = False
            if (
                capability_source == "core"
                and not result.ok
                and result.error_code in BUILD_PRE_EFFECT_ERRORS
            ):
                build_validation_failures += 1
                if (
                    build_validation_failures >= 3
                    or getattr(ctx, "last_attempt", False) is True
                ):
                    call_state["build_validation_failure"] = result.message
                    # Return a settled tool result before the framework's retry
                    # budget raises. The model can explain the rejection and
                    # persistence can save a complete conversation checkpoint.
                    # Keep build_attempted set: no fourth dispatch this turn.
                    return {
                        **model_result,
                        "retryable": False,
                        "next_tool": "",
                        "message": (
                            result.message
                            + " Plan correction attempts are exhausted. No build "
                            "changes were applied. Explain this failure; do not "
                            "retry the build in this turn or request approval "
                            "of the unchanged design again."
                        ),
                    }
                # These Core errors are returned only before any substrate
                # effect (including cancellation of the staging-only batch).
                # Let Pydantic AI own bounded argument correction against the
                # already-approved blueprint. Plan drift is a compiler-input
                # defect, not a reason to ask the user to approve the same
                # design again. Applied, partial, authorization and unknown
                # outcomes stay one-shot.
                build_attempted = False
                call_state["build_plan_repair_pending"] = result.message
                raise ModelRetry(
                    result.message
                    + " Correct the generated operation plan to match the saved, "
                    "approved design and retry in this turn. Do not ask the user "
                    "to repeat approval. If the approved design itself cannot be "
                    "built without a material change, present only that specific "
                    "change and ask for approval of the change."
                )
        if (
            call_state.get("verification_succeeded")
            and capability_name != "integral_verify_build"
        ):
            call_state["post_build_activity"] = True
        if capability_name == "integral_verify_build":
            call_state["verification_status"] = model_result.get("status")
            call_state["verification_succeeded"] = bool(
                result.ok and model_result.get("status") == "verified"
            )
            reply = model_result.get("reply")
            if isinstance(reply, str) and reply.strip():
                call_state["verification_reply"] = reply.strip()
            if (
                call_state.get("build_succeeded")
                and call_state["verification_succeeded"]
            ):
                # The setup is settled, but the user's original request may
                # also include work to perform in it. Keep the one-build guard
                # while allowing the resident to continue through normal
                # capability and approval checks.
                call_state["verified_build_resources"] = (
                    model_result.get("resources") or []
                )
        if (
            capability_source == "core"
            and capability_name == "integral_ask_user"
            and result.ok
            and model_result.get("_kind") == "user_question"
            and model_result.get("state") == "pending"
            and model_result.get("queue_open") is True
            and model_result.get("question_id")
            and isinstance(model_result.get("question"), str)
            and model_result["question"].strip()
            and (
                call_state.get("proposal_attempted")
                or call_state.get("scaffold_coverage_attempted")
            )
            and not call_state.get("proposal_succeeded")
            and not call_state.get("scaffold_build_attempted")
            and not call_state.get("build_succeeded")
            and not call_state.get("build_plan_repair_pending")
            and not call_state.get("build_validation_failure")
        ):
            # Only the successful Core queue result establishes a clarification
            # boundary. Reuse the existing public prepare/model-request hooks
            # for tool-free finalization; never infer a pause from model prose.
            call_state["scaffold_pending_clarification"] = {
                key: model_result.get(key) for key in ("question", "options")
            }
            call_state["turn_progress"].reason = (
                "A clarification is queued. Ask it and wait for the user's answer."
            )
        if capability_name == "integral_propose_design" and result.ok:
            call_state["proposal_succeeded"] = True
            call_state.pop("design_decision_required", None)
            if model_result.get("decision_required"):
                call_state["design_decision_required"] = model_result[
                    "decision_required"
                ]
            call_state["approved_design_ready"] = bool(model_result.get("approved"))
            proposal_text = model_result.get("proposal")
            if isinstance(proposal_text, str) and proposal_text.strip():
                call_state["proposal_text"] = proposal_text
        return model_result

    return invoke_tool


def build_brokered_tools(
    *,
    scope: HarnessExecutionScope,
    skill_tools_required: Sequence[str] = (),
    catalogue: Sequence[dict[str, Any]] | None = None,
    always_available_tools: Collection[str] | None = None,
    work_execution_context: WorkExecutionContext | None = None,
    skill_library: Path | None = None,
    run_state: dict[str, Any] | None = None,
    pending_approval_tokens: dict[str, str] | None = None,
    conversation_id: str | None = None,
    no_workspace_writes: bool = False,
    design_only: bool = False,
) -> list[Tool[Any]]:
    """Build Pydantic function tools backed by Core's live authorization gate.

    The supplied catalogue controls only which names and schemas the model can
    see. Every invocation is sent through ``invoke_declared_capability``,
    which verifies the durable run, principal, workspace, original capability
    snapshot, current declaration, policy, and effect receipt before dispatch.
    Model arguments never supply tenant, principal, session, or run identity.
    When ``skill_library`` is supplied, a read-only unified search tool covers
    the authorized projected skills and this same tool catalogue.
    """
    if scope.connection_audience == "public":
        from app.agentive.services.connection_profiles import ProfileDenied

        raise ProfileDenied("Public connections cannot use the authenticated broker")
    if catalogue is None:
        from app.agentive.tooling.catalogue import build_tool_catalogue

        catalogue = build_tool_catalogue()
    if work_execution_context is not None and (
        work_execution_context.principal_id != scope.principal_id
        or work_execution_context.workspace_id != scope.workspace_id
        or work_execution_context.run_id != scope.run_id
    ):
        raise ValueError("WorkItem authority does not match Harness execution scope")
    from app.agentive.services.capability_broker import (
        infer_source_and_op_class,
        invoke_declared_capability,
    )

    tools: list[Tool[Any]] = []
    seen_names: set[str] = set()
    protected_tool_skills: dict[str, tuple[str, ...]] = {}
    call_state = run_state if run_state is not None else {}
    call_state.setdefault("turn_progress", TurnProgress())
    call_state.setdefault("attempted", 0)
    call_state.setdefault("scaffold_coverage_attempted", False)
    call_state.setdefault("proposal_attempted", False)
    call_state.setdefault("proposal_succeeded", False)
    call_state.setdefault("approved_design_ready", False)
    call_state.setdefault("build_succeeded", False)
    call_state.setdefault("verification_succeeded", False)
    call_state.setdefault("capability_search_completed", False)
    call_state["capability_search_required"] = skill_library is not None
    call_state.setdefault("pending_staged_tokens", {})
    immediately_available = (
        (frozenset() if skill_library is not None else _ALWAYS_AVAILABLE_TOOLS)
        if always_available_tools is None
        else frozenset(always_available_tools)
    )
    if always_available_tools is None:
        # Foundational navigation and the App read protocol need no full
        # workflow expansion. The mixed wrapper still gates writes. Schema exposure
        # only: the original run snapshot and live broker still
        # authorize dispatch. Never synthesize a missing catalogue declaration.
        immediately_available |= frozenset(
            {
                "integral_get_page_context",
                "integral_recall_prior_conversation",
                "integral_recall_relationships",
                "integral_open_view",
                "integral_query",
                "integral_governed_query",
                "integral_find_workspace_resources",
                "integral_list_apps",
                "integral_list_tracks",
                "integral_get_track_schema",
                "integral_list_workspace_tools",
                "integral_call_workspace_tool",
                "integral_resolve_entry_labels",
            }
        )
    if call_state.get("approved_design_ready") or call_state.get("pending_design"):
        if skill_library is not None:
            immediately_available -= {
                "integral_list_apps",
                "integral_find_workspace_resources",
                "integral_governed_query",
                "integral_list_tracks",
                "integral_get_track_schema",
                "integral_list_workspace_tools",
                "integral_call_workspace_tool",
                "integral_resolve_entry_labels",
            }
        # A saved design reply is a semantic decision point for the primary
        # model. Expose only its server-owned build macro for that turn; when
        # selected, the handler binds approval to the exact current user turn,
        # design revision, principal, workspace, and session before dispatch.
        # Disclosure still waits for the framework's required initial search.
        immediately_available = immediately_available | frozenset(
            {"integral_build_approved_design"}
        )
    if pending_approval_tokens:
        # A semantic decision by the primary model; Core maps the opaque item
        # reference back to a token from this exact conversation at execution.
        token_map = dict(pending_approval_tokens)
        call_state["pending_staged_tokens"] = token_map
        if token_map:

            async def resolve_pending_write(
                ctx: RunContext[Any], item_reference: str, decision: str
            ) -> dict[str, Any]:
                if decision == "no_decision":
                    return {
                        "ok": True,
                        "decision": decision,
                        "applied": False,
                        "message": "No proposal changed. Answer the user's question or clarify the intended decision; do not restage this proposal.",
                    }
                if decision not in {"approve", "reject"}:
                    return {"ok": False, "error_code": "invalid_decision"}
                if decision == "approve" and no_workspace_writes:
                    return {"ok": False, "error_code": "user_no_workspace_writes"}
                token = call_state["pending_staged_tokens"].get(item_reference)
                if token is None:
                    return {"ok": False, "error_code": "pending_item_not_found"}
                # A resident tool invocation identifies the model as the speaker.
                # The authenticated human reply is handled directly at the review surface.
                return {
                    "ok": False,
                    "applied": False,
                    "error_code": "direct_review_reply_required",
                    "message": "The proposal still needs a direct decision from its reviewer. Ask them to reply to the displayed review or use its controls.",
                }

            tools.append(
                build_integral_json_schema_tool(
                    function=resolve_pending_write,
                    name="integral_resolve_pending_write",
                    description=(
                        "Check whether a staged item still needs the user’s direct review. "
                        "A question or deferral leaves it pending. Only the authenticated review "
                        "surface can record an approval or rejection. Report its verified receipt."
                    ),
                    json_schema={
                        "type": "object",
                        "properties": {
                            "item_reference": {"type": "string"},
                            "decision": {
                                "type": "string",
                                "enum": ["approve", "reject", "no_decision"],
                            },
                        },
                        "required": ["item_reference", "decision"],
                        "additionalProperties": False,
                    },
                    prepare=None,
                    defer_loading=False,
                )
            )
    skill_owners: dict[str, set[str]] = {}
    starter_tool_owners: dict[str, set[str]] = {}
    if skill_library is not None:
        from app.agentive.workspace_agent_profile import allowed_tools_from_skill_path

        definitions = {item.get("name"): item for item in catalogue}
        for path in sorted(skill_library.glob("*/SKILL.md")):
            declared = allowed_tools_from_skill_path(path)
            # Apply one disclosure budget to the whole procedure, including
            # mutations. Native ToolSearch can reveal further schemas on demand.
            starter_count = 0
            starter_bytes = 0
            for tool_name in declared:
                skill_owners.setdefault(tool_name, set()).add(path.parent.name)
                definition = definitions.get(tool_name)
                if definition is None or tool_name in _BUILD_IMPLEMENTATION_TOOLS:
                    continue
                source, _ = infer_source_and_op_class(tool_name)
                if source != "core":
                    continue
                size = len(json.dumps(definition, ensure_ascii=False).encode("utf-8"))
                if starter_count >= 8 or starter_bytes + size > 16000:
                    continue
                starter_count += 1
                starter_bytes += size
                starter_tool_owners.setdefault(tool_name, set()).add(path.parent.name)
    for item in catalogue:
        name = str(item.get("name") or "").strip()
        schema = item.get("input_schema")
        if (
            not name
            or name == "search_capabilities"
            or name in _BUILD_IMPLEMENTATION_TOOLS
            or name in seen_names
            or not isinstance(schema, dict)
        ):
            continue
        if schema.get("type") != "object":
            continue
        seen_names.add(name)
        description = str(item.get("description") or "")
        source, op_class = infer_source_and_op_class(name)
        if source == "connector":
            # Generated from the vetted catalog by connector_tools, never
            # remote readOnlyHint. Unknown classifications remain writes.
            op_class = "read" if item.get("op_class") == "read" else "execute"
        immutable_skill_allowlist = tuple(skill_tools_required)

        invoke_tool = _make_handler(
            scope=scope,
            capability_name=name,
            conversation_id=conversation_id,
            capability_source=source,
            capability_op_class=op_class,
            input_schema=schema,
            skill_allowlist=immutable_skill_allowlist,
            invoke_declared=invoke_declared_capability,
            work_execution_context=work_execution_context,
            call_state=call_state,
            no_workspace_writes=no_workspace_writes,
            design_only=design_only,
            # Standard skill/tool relationships, never user-text intent, bind
            # protected Core writes to their procedure. Reads remain directly
            # discoverable; loading a skill does not grant write authority.
            workflow_skills=(
                frozenset(skill_owners.get(name, ()))
                if source == "core" and op_class != "read"
                else frozenset()
            ),
        )

        # Integral's capability broker validates the exact JSON schema from
        # its catalogue on dispatch. This framework validator enforces only
        # that the top-level arguments are an object; it deliberately avoids a
        # second, potentially divergent interpretation of nested JSON Schema.
        protected_owners = (
            (_REQUIRED_SKILLS_BY_TOOL[name],)
            if name in _REQUIRED_SKILLS_BY_TOOL
            else (
                tuple(sorted(skill_owners.get(name, ())))
                if op_class != "read"
                and name
                not in {"integral_invoke_app_operation", "integral_call_workspace_tool"}
                else ()
            )
        )
        if protected_owners:
            protected_tool_skills[name] = protected_owners
        tool = build_integral_json_schema_tool(
            function=invoke_tool,
            name=name,
            description=description,
            json_schema=schema,
            prepare=_prepare_capability_tool(
                name,
                _REQUIRED_SKILLS_BY_TOOL.get(name),
                (
                    frozenset(skill_owners.get(name, ()))
                    if op_class != "read"
                    and name
                    not in {
                        "integral_invoke_app_operation",
                        "integral_call_workspace_tool",
                    }
                    else frozenset()
                ),
                call_state,
                workflow_tool_owners=frozenset(starter_tool_owners.get(name, ())),
            ),
            defer_loading=name not in immediately_available,
            # Public Pydantic barriers preserve model-emitted order for
            # stateful Core writes, including batch start/append/commit.
            # Independent reads remain eligible for parallel execution.
            sequential=op_class != "read",
            max_retries=2 if name == "integral_build_approved_design" else None,
        )
        # Keep the catalogue's authoritative effect class available to the
        # harness compactor. This is local adapter metadata, never model input.
        tool.metadata = {"integral_op_class": op_class}
        tools.append(tool)
    if skill_library is not None:
        tools.append(
            build_search_capabilities_tool(
                skill_library=skill_library,
                catalogue=[
                    item for item in catalogue if item.get("name") in seen_names
                ],
                immediately_available_tools=tuple(
                    name for name in immediately_available if name in seen_names
                ),
                run_state=call_state,
                protected_tool_skills=protected_tool_skills,
            )
        )
    return tools


def _prepare_capability_tool(
    name: str,
    required_skill: str | None,
    skill_owners: frozenset[str] = frozenset(),
    call_state: dict[str, Any] | None = None,
    *,
    workflow_tool_owners: frozenset[str] = frozenset(),
):
    """Disclose skill tools while preserving the build authority boundary."""

    def prepare(ctx: RunContext[Any], tool_def):
        saved_design_build = name == "integral_build_approved_design" and bool(
            (call_state or {}).get("approved_design_ready")
            or (call_state or {}).get("pending_design")
        )
        saved_design_readback = (
            name == "integral_verify_build"
            and (call_state or {}).get("build_succeeded") is True
        )
        if (
            required_skill
            and required_skill not in ctx.active_capability_ids
            and not saved_design_build
            and not saved_design_readback
        ):
            return None
        if saved_design_build or saved_design_readback:
            # The build tool is the model's semantic selection at this saved
            # design decision point. Its handler persists approval against the
            # exact current turn before any build effect. After that apply,
            # disclose only its readback continuation through the same public
            # preparation hook; no other unloaded procedure is activated.
            return replace(tool_def, defer_loading=False)
        # Skills supplies instructions; Core binds its standard allowed-tools
        # declarations to the already authorized catalogue. Loading the
        # procedure reveals its starter schemas. Others stay discoverable.
        # Shared tools may belong to several procedures. This is presentation,
        # never permission: dispatch still rechecks scope, policy and approval.
        if workflow_tool_owners.intersection(ctx.active_capability_ids):
            return replace(tool_def, defer_loading=False)
        # Unloaded procedures retain the existing protected-write boundary;
        # unowned and independently searchable reads remain deferred.
        if skill_owners and not skill_owners.intersection(ctx.active_capability_ids):
            return None
        return tool_def

    return prepare
