"""Leased work worker — static handlers + supervised heartbeat."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from contextlib import aclosing
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Awaitable, Callable, Optional, cast

from app.agentive.services import work_execution, work_items
from app.agentive.work_models import WorkItem
from app.exceptions import BadRequestError
from app.schemas.agentive.work import WorkError, WorkFailure
from app.services.chat_turn_transcript import (
    fold_chat_transcript as _native_chat_transcript,
)

log = logging.getLogger(__name__)


def _submitted_file_parts(worker_input, deferred_resume) -> tuple[dict[str, Any], ...]:
    """Project only verified accepted user files, not metadata or resumed effects."""
    if (
        worker_input.execution_context.host_control is not None
        or deferred_resume is not None
    ):
        return ()
    return tuple(
        dict(part)
        for part in worker_input.message.parts or []
        if part.get("type") == "file"
    )


async def _pending_write_references(
    *, principal_id: str, workspace_id: str, session_id: Optional[str]
) -> dict[str, str]:
    """Rebind approval authority from live server state, never serialized input."""
    from app.agentive.staging import get_pending_for_user

    staged = await get_pending_for_user(principal_id)
    return {
        hashlib.sha256(change.token.encode()).hexdigest()[:16]: change.token
        for change in staged
        if change.kind != "design_proposal"
        and change.user_id == principal_id
        and change.session_id == session_id
        and change.workspace_id == workspace_id
    }


DEFAULT_LEASE_SECONDS = work_items.DEFAULT_LEASE_SECONDS
#: Work kinds served by the dedicated App job worker, not the main worker.
APP_JOB_KINDS = frozenset({"app_tool"})
# Platform-owned chat_title work uses the bounded main worker; it must not
# occupy either the interactive chat workers or the dedicated App job lane.
HANDLED_KINDS = frozenset(
    {
        "email_dispatch",
        "capability",
        "routine_turn",
        "approval_resume",
        "event_trigger",
        "migration",
        "app_lifecycle",
        "app_tool",
        "chat_turn",
        "chat_title",
        "attachment_analysis",
        "resident_assignment",
        "mandate_entry_read",
        "entry_revision_check",
    }
)

# Optional crash injection for chaos tests (process-local only).
_CRASH_POINT: Optional[str] = None

# Test-only handler registry keyed by work_item_id (callables are not JSON-safe).
_TEST_HANDLERS: dict[str, Callable[..., Awaitable[Any]]] = {}


def _chat_turn_timeout_seconds(item: WorkItem) -> float:
    """Return the remaining persisted deadline, bounded by the configured cap."""
    from app.config import settings

    maximum = float(settings.INTEGRAL_HARNESS_CHAT_TURN_TIMEOUT_SECONDS)
    if not item.deadline_at:
        return maximum
    try:
        deadline = datetime.fromisoformat(item.deadline_at.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return maximum
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    return max(
        0.01, min(maximum, (deadline - datetime.now(timezone.utc)).total_seconds())
    )


def set_crash_point(name: Optional[str]) -> None:
    global _CRASH_POINT
    _CRASH_POINT = name


def register_test_handler(
    work_item_id: str, handler: Callable[..., Awaitable[Any]]
) -> None:
    _TEST_HANDLERS[work_item_id] = handler


def clear_test_handlers() -> None:
    _TEST_HANDLERS.clear()


def _maybe_crash(point: str) -> None:
    if _CRASH_POINT == point:
        import os

        os._exit(77)


async def _heartbeat_loop(
    work_item_id: str,
    *,
    lease_token: str,
    lease_fence: int,
    worker_id: str,
    lease_seconds: float,
    stop: asyncio.Event,
    lease_lost: asyncio.Event,
    failure_code: dict[str, str],
) -> None:
    interval = work_items.recommended_heartbeat_interval(lease_seconds)
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
            return
        except asyncio.TimeoutError:
            pass
        try:
            await work_items.heartbeat_lease(
                work_item_id,
                lease_token=lease_token,
                lease_fence=lease_fence,
                worker_id=worker_id,
                lease_seconds=lease_seconds,
            )
        except WorkError as exc:
            log.warning("work heartbeat failed: %s", exc.code)
            failure_code["code"] = (
                exc.code
                if exc.code in {"work.cancelled", "work.deadline_exceeded"}
                else "work.lease_lost"
            )
            lease_lost.set()
            return
        except Exception:  # noqa: BLE001
            log.exception("work heartbeat failed; stopping the leased handler")
            failure_code["code"] = "work.lease_lost"
            lease_lost.set()
            return


async def _with_supervised_heartbeat(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
    body: Callable[[], Awaitable[Any]],
) -> Any:
    stop = asyncio.Event()
    lease_lost = asyncio.Event()
    failure_code = {"code": "work.lease_lost"}
    hb = asyncio.create_task(
        _heartbeat_loop(
            item.work_item_id,
            lease_token=item.lease_token,
            lease_fence=int(item.lease_fence or 0),
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            stop=stop,
            lease_lost=lease_lost,
            failure_code=failure_code,
        )
    )
    handler: asyncio.Task[Any] = asyncio.create_task(body())
    lost_waiter = asyncio.create_task(lease_lost.wait())
    try:
        done, _ = await asyncio.wait(
            {handler, lost_waiter}, return_when=asyncio.FIRST_COMPLETED
        )
        if handler in done:
            return await handler
        handler.cancel()
        await asyncio.gather(handler, return_exceptions=True)
        code = failure_code["code"]
        message = (
            "durable cancellation stopped the handler"
            if code == "work.cancelled"
            else "lease heartbeat failed; handler was cancelled"
        )
        raise WorkError(code, message)
    finally:
        stop.set()
        lost_waiter.cancel()
        await asyncio.gather(lost_waiter, return_exceptions=True)
        if not handler.done():
            handler.cancel()
            await asyncio.gather(handler, return_exceptions=True)
        try:
            await hb
        except Exception:  # noqa: BLE001
            pass


async def _recheck_principal_workspace(item: WorkItem) -> None:
    if not (item.principal_id or "").strip() or not (item.workspace_id or "").strip():
        raise WorkError(
            "work.policy_denied",
            "principal_id and workspace_id required",
        )


async def _handle_capability(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    from app.agentive.services.capability_broker import invoke_declared_capability
    from app.agentive.services.execution_runs import start_run

    await _recheck_principal_workspace(item)
    from app.agentive.services.work_mandates import is_mandate_work

    if await is_mandate_work(item):
        raise WorkError(
            "work.mandate_admission_required",
            "Reviewed mandate work requires a dedicated capability admission path",
        )
    payload = dict(item.input_payload or {})
    capability_key = str(payload.get("capability_key") or "").strip()
    if not capability_key:
        raise WorkError("work.permanent", "capability_key missing from input")

    logical = work_execution.logical_step_key_for(kind="capability")
    ctx = work_execution.build_work_execution_context(
        work_item=item, logical_step_key=logical
    )
    from app.agentive.services.work_approval_recovery import recover_staged_capability

    recovered = await recover_staged_capability(item, ctx)
    if recovered is not None:
        return recovered
    run = await start_run(
        thread_id=item.thread_id or "",
        user_id=item.principal_id,
        workspace_id=item.workspace_id,
        provider_id="work-worker",
        origin="http",
        app_id=item.app_id or None,
        run_id=ctx.run_id,
        work_item_id=item.work_item_id,
        deadline_at=item.deadline_at or "",
        metadata={"work_item_id": item.work_item_id},
    )
    _maybe_crash("after_agent_run_create")

    async def _body() -> Any:
        _maybe_crash("before_capability_effect")
        await work_execution.assert_effect_boundary_allowed(ctx)
        result = await invoke_declared_capability(
            principal_id=item.principal_id,
            workspace_id=item.workspace_id,
            capability_key=capability_key,
            origin="http",
            source=str(payload.get("source") or "core"),
            op_class=str(payload.get("op_class") or "read"),
            arguments=dict(payload.get("arguments") or {}),
            run_id=run.run_id,
            app_id=item.app_id or None,
            work_execution_context=ctx,
        )
        _maybe_crash("after_effect_receipt_before_completion")
        return result

    result = await _with_supervised_heartbeat(
        item, worker_id=worker_id, lease_seconds=lease_seconds, body=_body
    )
    # Re-check lease before completion.
    await work_execution.assert_effect_boundary_allowed(ctx)
    if not getattr(result, "ok", False):
        code = str(getattr(result, "error_code", "") or "capability.adapter_failed")
        if code.startswith("work."):
            raise WorkError(code, str(getattr(result, "message", "") or code))
        return await work_items.schedule_retry(
            item.work_item_id,
            lease_token=item.lease_token,
            lease_fence=int(item.lease_fence or 0),
            failure=WorkFailure(
                class_="transient",
                code=code,
                message=str(getattr(result, "message", "") or code),
                retryable=True,
            ),
        )
    # Staged / approval-gated capabilities park via durable WorkApproval.
    receipt = getattr(result, "receipt", None)
    step_status = str(getattr(receipt, "status", "") or "")
    if step_status == "waiting_for_human":
        from app.agentive.services import work_approvals

        data = getattr(result, "data", None) or {}
        staging_token = ""
        if isinstance(data, dict):
            staging_token = str(
                data.get("token") or getattr(receipt, "approval_ref", "") or ""
            )
        if not staging_token:
            staging_token = str(getattr(result, "approval_ref", "") or "")
        # Prefer broker-persisted step approval_ref when present on receipt path.
        if not staging_token and isinstance(data, dict):
            staging_token = str(data.get("token") or "")
        if not staging_token:
            raise WorkError(
                "work.approval_required",
                "waiting_for_human without staging token",
            )
        approval, parked = await work_approvals.propose_work_approval_unit(
            work_item_id=item.work_item_id,
            lease_token=item.lease_token,
            lease_fence=int(item.lease_fence or 0),
            run_id=ctx.run_id,
            run_step_id=str(getattr(receipt, "step_key", "") or ""),
            staging_token=staging_token,
            staged_change_fields=dict(data) if isinstance(data, dict) else {},
            authority_digest=ctx.effect_key,
            expires_at=item.deadline_at or "",
        )
        _ = approval
        return parked
    data = getattr(result, "data", None)
    obligations = (
        list(data.get("remaining_obligations") or []) if isinstance(data, dict) else []
    )
    return await work_items.transition_leased(
        item.work_item_id,
        lease_token=item.lease_token,
        lease_fence=int(item.lease_fence or 0),
        expected_status="running",
        target="succeeded",
        fields={
            "result_fingerprint": ctx.effect_key,
            "receipt_refs": work_execution.receipt_refs_from_capability_result(result),
            "remaining_obligations": obligations,
        },
    )


async def _handle_routine_turn(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    """Execute routine body under lease; body injectable for tests."""
    await _recheck_principal_workspace(item)
    handler = _TEST_HANDLERS.get(item.work_item_id)
    logical = work_execution.logical_step_key_for(kind="routine_turn", ordinal=0)
    ctx = work_execution.build_work_execution_context(
        work_item=item, logical_step_key=logical
    )

    async def _body() -> None:
        _maybe_crash("during_routine_provider_turn")
        await work_execution.assert_effect_boundary_allowed(ctx)
        if handler is not None:
            await handler(item, ctx)
            return
        # Production path: invoke existing routine execution when wired (Task 8).
        from app.agentive.services import routine_tasks

        execute = getattr(routine_tasks, "execute_routine_turn_under_lease", None)
        if execute is None:
            raise WorkError(
                "work.non_replayable_effect",
                "routine_turn handler not wired",
            )
        await execute(item, ctx)

    await _with_supervised_heartbeat(
        item, worker_id=worker_id, lease_seconds=lease_seconds, body=_body
    )
    await work_execution.assert_effect_boundary_allowed(ctx)
    return await work_items.transition_leased(
        item.work_item_id,
        lease_token=item.lease_token,
        lease_fence=int(item.lease_fence or 0),
        expected_status="running",
        target="succeeded",
    )


async def _handle_routine_turn_safe(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    """Wrap routine turn so thread-busy becomes retry_wait under the lease."""
    try:
        return await _handle_routine_turn(
            item, worker_id=worker_id, lease_seconds=lease_seconds
        )
    except Exception as exc:  # noqa: BLE001
        # Lazy import — avoid scheduler import cycle at module load.
        from app.services.routine_task_scheduler import _TurnBusy

        if isinstance(exc, WorkError) and exc.code == "work.cancelled":
            return await work_items.transition_leased(
                item.work_item_id,
                lease_token=item.lease_token,
                lease_fence=int(item.lease_fence or 0),
                expected_status="running",
                target="cancelled",
                fields={
                    "failure": work_items.normalize_failure(
                        class_="cancelled",
                        code=exc.code,
                        message=exc.message,
                        retryable=False,
                    )
                },
            )
        if isinstance(exc, _TurnBusy):
            return await work_items.schedule_retry(
                item.work_item_id,
                lease_token=item.lease_token,
                lease_fence=int(item.lease_fence or 0),
                failure=WorkFailure(
                    class_="transient",
                    code="work.turn_busy",
                    message=str(getattr(exc, "reason", "") or exc),
                    retryable=True,
                ),
            )
        raise


def _chat_stream_event_key(context, ordinal: int) -> str:
    """Namespace producer-local ordinals by the authoritative lease generation."""
    return f"{context.run_id}:lease-{context.lease_fence}:{ordinal}"


async def _handle_chat_turn(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    """Settle cancellation even when it races with a final public output write."""
    from app.services.chat_turn_worker import terminalize_chat_turn
    from app.services.working_memory import (
        MemoryCapture,
        active_capture,
        remember_committed_message,
    )

    capture = MemoryCapture(
        item.principal_id,
        item.workspace_id,
        item.thread_id,
        str((item.input_payload or {}).get("accepted_message_id") or ""),
    )
    token = active_capture.set(capture)
    try:
        result = await _execute_chat_turn(
            item, worker_id=worker_id, lease_seconds=lease_seconds
        )
    except WorkError as exc:
        if exc.code != "work.cancelled":
            raise
        context = work_execution.build_work_execution_context(
            work_item=item,
            logical_step_key=work_execution.logical_step_key_for(kind="chat_turn"),
        )
        result = await terminalize_chat_turn(
            context,
            status="cancelled",
            failure={"code": exc.code, "message": exc.message},
        )
    finally:
        active_capture.reset(token)
    if result.status == "succeeded":
        from app.services.chat_turn_transcript import _message_id

        if capture.accepted_message:
            await remember_committed_message(
                principal=result.principal_id,
                workspace=result.workspace_id,
                thread_id=result.thread_id,
                message_id=capture.accepted_message,
            )
        await remember_committed_message(
            principal=result.principal_id,
            workspace=result.workspace_id,
            thread_id=result.thread_id,
            message_id=_message_id(result.work_item_id),
            evidence=tuple(capture.evidence.values()),
        )
    return result


async def _execute_chat_turn(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    """Execute one native turn, committing each public event before replay."""
    from datetime import datetime, timezone
    from time import monotonic

    from jvspatial.core.context import get_default_context

    from app.agentive.services.execution_runs import AgentRun, start_run
    from app.agentive.services.work_items import authorized_work_item_effect
    from app.services.chat_providers import ChatTurnContext, get_registry
    from app.services.chat_streaming import classify_turn_exception
    from app.services.chat_turn_events import (
        append_work_item_chat_event,
        replay_work_item_chat_events,
    )
    from app.services.chat_turn_transcript import (
        load_work_item_assistant_result,
        persist_work_item_assistant_result,
    )
    from app.services.chat_turn_worker import (
        ChatTerminalStatus,
        terminalize_chat_turn,
    )
    from app.services.chat_turn_worker_input import (
        load_claimed_chat_turn_input,
    )

    worker_started = monotonic()
    queue_ms = None
    try:
        enqueued = datetime.fromisoformat(item.created_at.replace("Z", "+00:00"))
        if enqueued.tzinfo is not None:
            age = (datetime.now(timezone.utc) - enqueued).total_seconds() * 1000
            if age >= 0:
                queue_ms = age
    except (ValueError, TypeError):
        pass
    await _recheck_principal_workspace(item)
    ctx = work_execution.build_work_execution_context(
        work_item=item,
        logical_step_key=work_execution.logical_step_key_for(kind="chat_turn"),
    )

    async def _committed_events() -> list[dict[str, Any]]:
        """Read the complete committed event sequence for transcript folding."""
        events: list[dict[str, Any]] = []
        cursor = 0
        while True:
            page = await replay_work_item_chat_events(
                principal_id=ctx.principal_id,
                workspace_id=ctx.workspace_id,
                thread_id=ctx.thread_id,
                work_item_id=ctx.work_item_id,
                after_sequence=cursor,
                limit=500,
            )
            if page.gap:
                raise WorkError(
                    "work.event_sequence_gap",
                    "committed chat events contain a sequence gap",
                )
            events.extend(
                {key: value for key, value in event.items() if key != "sequence"}
                for event in page.events
            )
            if not page.has_more:
                return events
            if page.next_after_sequence <= cursor:
                raise WorkError(
                    "work.event_sequence_gap",
                    "committed chat event cursor did not advance",
                )
            cursor = page.next_after_sequence

    async def _terminalize_pre_stream_failure(
        failure: dict[str, str],
        *,
        status: ChatTerminalStatus = "failed",
        parked_run_id: str = "",
    ) -> WorkItem:
        if status == "cancelled":
            return await terminalize_chat_turn(ctx, status="cancelled", failure=failure)
        await append_work_item_chat_event(
            context=ctx,
            event_key=f"{ctx.run_id}:terminal-error",
            event={"type": "error", **failure},
        )
        parts, metadata = _native_chat_transcript(
            await _committed_events(), error=failure
        )
        await persist_work_item_assistant_result(
            context=ctx, parts=parts, provider_metadata=metadata
        )
        return await terminalize_chat_turn(
            ctx,
            status=status,
            failure=failure,
            result_fingerprint=ctx.effect_key,
            parked_run_id=parked_run_id,
        )

    async def _reconcile_committed_result() -> WorkItem | None:
        """Finish from terminal output already committed by an earlier attempt."""
        events = await _committed_events()
        error_event = next(
            (event for event in events if event.get("type") == "error"), None
        )
        has_terminal_event = error_event is not None or any(
            event.get("type") == "message-finish" for event in events
        )
        existing_result = await load_work_item_assistant_result(context=ctx)

        if not has_terminal_event and existing_result is None:
            return None

        if has_terminal_event:
            failure = (
                {
                    "code": str(error_event.get("code") or "internal_error"),
                    "message": str(
                        error_event.get("message") or "The assistant turn failed."
                    ),
                }
                if error_event is not None
                else None
            )
            status: ChatTerminalStatus = (
                "cancelled"
                if failure and failure["code"] == "work.cancelled"
                else "failed" if failure else "succeeded"
            )
        else:
            # A deterministic transcript without a committed terminal event
            # is evidence of an interrupted finalization, but not proof that
            # provider execution ended cleanly. Fail closed instead of issuing
            # another model request or changing the stable assistant message.
            failure = {
                "code": "work.chat_result_unreconciled",
                "message": (
                    "The assistant result was saved without a terminal event; "
                    "the turn needs outcome reconciliation."
                ),
            }
            status = "failed"
            await append_work_item_chat_event(
                context=ctx,
                event_key="work-item:reconciliation-error",
                event={"type": "error", **failure},
            )
            return await terminalize_chat_turn(
                ctx,
                status=status,
                failure=failure,
                result_fingerprint=ctx.effect_key,
                parked_run_id=item.run_id if deferred else "",
            )

        parts, metadata = _native_chat_transcript(events, error=failure)
        await persist_work_item_assistant_result(
            context=ctx, parts=parts, provider_metadata=metadata
        )
        return await terminalize_chat_turn(
            ctx,
            status=status,
            failure=failure,
            result_fingerprint=ctx.effect_key,
            parked_run_id=item.run_id if deferred else "",
        )

    deferred = []
    deferred_resume = None
    if item.run_id and item.run_id != ctx.run_id:
        deferred = await get_default_context().database.find(
            "object",
            {
                "entity": "WorkApproval",
                "context.work_item_id": item.work_item_id,
                "context.run_id": item.run_id,
                "context.status": "approved",
                "context.framework_snapshot_id": {"$exists": True, "$ne": ""},
            },
            limit=1,
        )
    try:
        if deferred:
            from app.agentive.harness.deferred_staging import (
                admit_deferred_chat_resume,
                current_core_deferred_schema,
            )

            reconciled = await _reconcile_committed_result()
            if reconciled is not None:
                return reconciled
            tool = (deferred[0].get("context") or {}).get("framework_tool_name", "")
            deferred_resume = await admit_deferred_chat_resume(
                context=ctx, input_schema=current_core_deferred_schema(tool)
            )
        worker_input = await load_claimed_chat_turn_input(item)
    except WorkError as exc:
        if exc.code in {"work.lease_lost", "work.deadline_exceeded"}:
            raise
        if exc.code == "work.cancelled":
            return await _terminalize_pre_stream_failure(
                {"code": exc.code, "message": exc.message}, status="cancelled"
            )
        return await _terminalize_pre_stream_failure(
            {"code": exc.code, "message": exc.message},
            parked_run_id=item.run_id if deferred else "",
        )
    except Exception as exc:  # noqa: BLE001
        code, message = classify_turn_exception(exc)
        return await _terminalize_pre_stream_failure({"code": code, "message": message})

    reconciled = await _reconcile_committed_result()
    if reconciled is not None:
        return reconciled

    try:
        provider = get_registry().get("integral_native")
        if provider is None or not provider.is_available():
            return await _terminalize_pre_stream_failure(
                {
                    "code": "provider_unavailable",
                    "message": "Integral AI provider is unavailable.",
                }
            )

        # Reuse only an exactly scoped live run. Any terminal prior run needs
        # recovery reconciliation before a new model request may be started.
        existing = await AgentRun.find_one({"run_id": ctx.run_id})
        if existing is not None:
            if (
                existing.work_item_id != item.work_item_id
                or existing.thread_id != ctx.thread_id
                or existing.user_id != ctx.principal_id
                or existing.workspace_id != ctx.workspace_id
                or existing.provider_id != "integral_native"
                or existing.status != "running"
            ):
                raise WorkError(
                    "work.non_replayable_effect",
                    "native chat run requires outcome reconciliation",
                )
        else:
            async with authorized_work_item_effect(ctx):
                await start_run(
                    thread_id=ctx.thread_id,
                    user_id=ctx.principal_id,
                    workspace_id=ctx.workspace_id,
                    provider_id="integral_native",
                    origin="http",
                    run_id=ctx.run_id,
                    work_item_id=ctx.work_item_id,
                    deadline_at=ctx.deadline_at or "",
                    # WP-09 may rebuild an interrupted pre-dispatch turn from
                    # this accepted, scoped message ID. Never store its text.
                    metadata={
                        "work_item_id": ctx.work_item_id,
                        "chat_message_id": worker_input.message.id,
                    },
                )

        execution = worker_input.execution_context
        extra_data = dict(execution.extra_data)
        # Derive the event from authenticated accepted file bindings, never
        # client prose or an arbitrary extra_data claim.
        extra_data["attachment_only_input"] = bool(
            execution.attachment_bindings and not worker_input.text.strip()
        )
        if execution.host_control is not None:
            if execution.host_control.action == "voice_review_observation":
                from app.contracts.confirmation import voice_observation_receipt

                (part,) = worker_input.message.parts
                extra_data["voice_observation_receipt"] = voice_observation_receipt(
                    part["text"]
                )
            else:
                extra_data["staging_outcome_continuation"] = True
        # Durable input intentionally excludes bearer-like staging tokens.
        # Reconstruct the decision tool's scoped authority after claiming work.
        extra_data["pending_approval_tokens"] = (
            {}
            if deferred_resume is not None
            or execution.extra_data.get("voice_delegate") is True
            else await _pending_write_references(
                principal_id=ctx.principal_id,
                workspace_id=ctx.workspace_id,
                session_id=ctx.thread_id,
            )
        )
        extra_data.update(
            {
                "run_id": ctx.run_id,
                "work_execution_context": ctx.model_dump(mode="json"),
                "no_workspace_writes": execution.no_workspace_writes
                or bool(execution.host_control and execution.host_control.read_only),
                "design_only": execution.design_only,
            }
        )
        turn = ChatTurnContext(
            user_id=ctx.principal_id,
            user_email=worker_input.user_email,
            text=worker_input.text,
            thread_id=ctx.thread_id,
            session_id=worker_input.thread.provider_session_id,
            system_context=(
                None if deferred_resume else execution.system_context or None
            ),
            focused_track_id=execution.focused_track_id,
            focused_space_id=execution.focused_space_id,
            focused_view_id=execution.focused_view_id,
            workspace_id=ctx.workspace_id,
            extra_data=extra_data,
            submitted_file_parts=_submitted_file_parts(worker_input, deferred_resume),
            accepts_steering=execution.host_control is None,
            deferred_resume=deferred_resume,
        )
    except WorkError as exc:
        if exc.code in {"work.lease_lost", "work.deadline_exceeded"}:
            raise
        if exc.code == "work.cancelled":
            return await _terminalize_pre_stream_failure(
                {"code": exc.code, "message": exc.message}, status="cancelled"
            )
        return await _terminalize_pre_stream_failure(
            {"code": exc.code, "message": exc.message},
            parked_run_id=item.run_id if deferred else "",
        )
    except Exception as exc:  # noqa: BLE001
        code, message = classify_turn_exception(exc, provider=provider)
        return await _terminalize_pre_stream_failure({"code": code, "message": message})
    event_ordinal = 0
    saw_message_finish = False

    async def _body() -> dict[str, Any] | None:
        nonlocal event_ordinal, saw_message_finish
        await work_execution.assert_effect_boundary_allowed(ctx)
        # Cancellation can arrive while persisting a yielded event, with the
        # provider paused at yield. Close it in this task so Harness resources
        # and ContextVar tokens are released before terminalizing the turn.
        provider_offset = (monotonic() - worker_started) * 1000
        async with aclosing(
            cast(AsyncGenerator[dict[str, Any], None], provider.stream_turn(turn))
        ) as stream:
            async for event in stream:
                if event.get("type") == "_deferred-approval":
                    return event
                if event.get("type") == "message-finish":
                    timing = dict(event.get("timing") or {})
                    if queue_ms is not None:
                        offset = queue_ms + provider_offset
                        timing["queueMs"] = queue_ms
                        for key in (
                            "firstTokenMs",
                            "providerFirstTokenMs",
                            "firstToolRequestedMs",
                            "firstToolStartedMs",
                            "firstOperationalToolMs",
                            "firstDomainResultMs",
                            "heavyStartedMs",
                            "lightResponseMs",
                            "heavyFirstTokenMs",
                            "escalationMs",
                        ):
                            if key in timing:
                                timing[key] += offset
                        timing["totalMs"] = (
                            queue_ms + (monotonic() - worker_started) * 1000
                        )
                    event = {**event, "timing": timing}
                await work_execution.assert_effect_boundary_allowed(ctx)
                # Provider session identifiers are adapter state, not public
                # events. Reasoning is intentionally excluded from chat replay.
                event_type = str(event.get("type") or "")
                if event_type in {"_meta", "reasoning-delta"}:
                    continue
                await append_work_item_chat_event(
                    context=ctx,
                    event_key=_chat_stream_event_key(ctx, event_ordinal),
                    event=event,
                )
                event_ordinal += 1
                if event_type == "message-finish":
                    saw_message_finish = True
        return None

    failure: dict[str, str] | None = None
    status: ChatTerminalStatus = "succeeded"
    try:
        frontier = await asyncio.wait_for(
            _with_supervised_heartbeat(
                item, worker_id=worker_id, lease_seconds=lease_seconds, body=_body
            ),
            timeout=_chat_turn_timeout_seconds(item),
        )
        if frontier is not None:
            from app.agentive.harness.deferred_staging import (
                current_core_deferred_schema,
                park_deferred_staged_work,
            )

            requests = frontier["requests"]
            if saw_message_finish or len(requests.calls) != 1 or requests.approvals:
                raise WorkError(
                    "work.non_replayable_effect",
                    "Deferred calls require reconciliation",
                )
            call = requests.calls[0]
            approval, parked = await park_deferred_staged_work(
                scope=frontier["scope"],
                context=ctx,
                store=frontier["store"],
                requests=requests,
                tool_call_id=call.tool_call_id,
                input_schema=current_core_deferred_schema(call.tool_name),
            )
            if item.input_payload.get("resident_permission_revision"):
                from app.agentive.harness.broker_tools import _tool_work_context
                from app.services.resident_permissions import apply_resident_permission

                tool_context = _tool_work_context(
                    ctx, call.tool_call_id, call.tool_name
                )
                applied = await apply_resident_permission(
                    item, tool_context, approval.staging_token
                )
                if applied is not None and applied.get("consumed"):
                    current = await work_items._current_work_item(item.work_item_id)
                    if current is None:
                        raise WorkError(
                            "work.not_found", "Applied work item disappeared"
                        )
                    return current
            try:
                from app.agentive.staging import _push_created_event, get_token

                staged = await get_token(approval.staging_token)
                if staged is not None and staged.state == "pending":
                    await _push_created_event(staged)
            except Exception:  # noqa: BLE001 — the inbox can reload the committed card
                log.debug("Deferred approval notification unavailable", exc_info=True)
            return parked
    except asyncio.TimeoutError:
        status = "failed"
        failure = {
            "code": "work.chat_stream_timeout",
            "message": (
                "The assistant turn exceeded its execution time limit. "
                "Start a new message to try again."
            ),
        }
    except WorkError as exc:
        if exc.code in {"work.lease_lost", "work.deadline_exceeded"}:
            raise
        if exc.code == "work.cancelled":
            status = "cancelled"
            failure = {"code": exc.code, "message": exc.message}
        else:
            status = "failed"
            failure = {"code": exc.code, "message": exc.message}
    except Exception as exc:  # noqa: BLE001
        code, message = classify_turn_exception(exc, provider=provider)
        status = "failed"
        failure = {"code": code, "message": message}
        log.exception("Native chat worker stream failed work_item=%s", ctx.work_item_id)

    if status == "cancelled":
        return await terminalize_chat_turn(ctx, status="cancelled", failure=failure)

    events = await _committed_events()
    if status == "succeeded" and any(event.get("type") == "error" for event in events):
        status = "failed"
        error = next(event for event in events if event.get("type") == "error")
        failure = {
            "code": str(error.get("code") or "internal_error"),
            "message": str(error.get("message") or "The assistant turn failed."),
        }
    elif status == "succeeded" and not saw_message_finish:
        # A provider stream that ends without its explicit completion event is
        # not proof of a completed turn. Persist a terminal error so a retry
        # reconciles this outcome instead of issuing another paid request.
        status = "failed"
        failure = {
            "code": "work.chat_stream_incomplete",
            "message": (
                "The assistant stream ended before the turn was complete. "
                "Start a new message to try again."
            ),
        }

    if failure:
        error_event = {"type": "error", **failure}
        # Stable failure key lets recovery attach to the existing durable
        # stream without duplicating a public terminal error.
        already_persisted = any(
            event.get("type") == "error"
            and event.get("code") == failure["code"]
            and event.get("message") == failure["message"]
            for event in events
        )
        if not already_persisted:
            persisted = await append_work_item_chat_event(
                context=ctx,
                event_key=f"{ctx.run_id}:terminal-error",
                event=error_event,
            )
            events.append(
                {key: value for key, value in persisted.items() if key != "sequence"}
            )
    try:
        parts, metadata = _native_chat_transcript(events, error=failure)
        await persist_work_item_assistant_result(
            context=ctx, parts=parts, provider_metadata=metadata
        )
        return await terminalize_chat_turn(
            ctx,
            status=status,
            failure=failure,
            result_fingerprint=ctx.effect_key,
            parked_run_id=item.run_id if deferred else "",
        )
    except WorkError as exc:
        if exc.code != "work.cancelled":
            raise
        return await terminalize_chat_turn(
            ctx, status="cancelled", failure={"code": exc.code, "message": exc.message}
        )


async def _handle_approval_resume(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    await _recheck_principal_workspace(item)
    # Approval resume re-enters the original WorkItem after approve → queued.
    # Worker treats it like capability continue when input says so.
    return await _handle_capability(
        item, worker_id=worker_id, lease_seconds=lease_seconds
    )


async def _handle_event_trigger(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    await _recheck_principal_workspace(item)
    return await _handle_capability(
        item, worker_id=worker_id, lease_seconds=lease_seconds
    )


async def _handle_migration(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    """Run a declared schema migration through the durable work authority."""
    await _recheck_principal_workspace(item)
    payload = dict(item.input_payload or {})
    operational_model_id = str(payload.get("operational_model_id") or "").strip()
    manifest_fingerprint = str(payload.get("manifest_fingerprint") or "").strip()
    if not operational_model_id or not manifest_fingerprint:
        raise WorkError(
            "work.permanent",
            "migration work requires operational_model_id and manifest_fingerprint",
        )

    from app.models.nodes import OperationalModel
    from app.services.migrations.runner import (
        execute_migration_work_item,
        resolve_migration_work_scope,
    )

    profile = await OperationalModel.get(operational_model_id)
    if profile is None:
        raise WorkError(
            "work.permanent", "migration operational model no longer exists"
        )
    # Track-attached profiles are graph-scoped and intentionally need not
    # duplicate ``workspace_id`` on the model node.  The enqueuer already
    # derived the durable work scope from that attachment; re-derive it here
    # instead of treating an empty cache field as a cross-workspace mutation.
    profile_workspace_id, _, _ = await resolve_migration_work_scope(profile)
    if profile_workspace_id != item.workspace_id:
        raise WorkError("work.policy_denied", "migration workspace no longer matches")

    logical = work_execution.logical_step_key_for(kind="migration")
    ctx = work_execution.build_work_execution_context(
        work_item=item, logical_step_key=logical
    )

    async def _body() -> Any:
        await work_execution.assert_effect_boundary_allowed(ctx)
        return await execute_migration_work_item(
            published_cp=profile,
            expected_manifest_fingerprint=manifest_fingerprint,
            actor_id=item.principal_id,
        )

    result = await _with_supervised_heartbeat(
        item, worker_id=worker_id, lease_seconds=lease_seconds, body=_body
    )
    await work_execution.assert_effect_boundary_allowed(ctx)
    if str(result.get("status") or "") != "complete":
        return await work_items.transition_leased(
            item.work_item_id,
            lease_token=item.lease_token,
            lease_fence=int(item.lease_fence or 0),
            expected_status="running",
            target="failed",
            fields={
                "result_fingerprint": ctx.effect_key,
                "result_refs": [f"operational_model:{operational_model_id}"],
                "remaining_obligations": [
                    {
                        "kind": "migration_recovery",
                        "operational_model_id": operational_model_id,
                        "explanation": "One or more migration targets failed; inspect and retry the migration.",
                    }
                ],
                "failure": work_items.normalize_failure(
                    class_="permanent",
                    code="work.migration_failed",
                    message="migration did not confirm durable completion",
                    retryable=False,
                ),
            },
        )
    return await work_items.transition_leased(
        item.work_item_id,
        lease_token=item.lease_token,
        lease_fence=int(item.lease_fence or 0),
        expected_status="running",
        target="succeeded",
        fields={
            "result_fingerprint": ctx.effect_key,
            "result_refs": [f"operational_model:{operational_model_id}"],
        },
    )


async def _handle_app_lifecycle(
    item: WorkItem, *, worker_id: str, lease_seconds: float
) -> WorkItem:
    """Execute a queued package lifecycle action under its durable lease."""
    await _recheck_principal_workspace(item)
    payload = dict(item.input_payload or {})
    action = str(payload.get("action") or "").strip()
    from app.services import app_lifecycle

    async def _body() -> Any:
        if action == "install":
            return await app_lifecycle.install_app(
                workspace_id=item.workspace_id,
                library_cp_id=str(payload["library_cp_id"]),
                actor_id=item.principal_id,
                settings=payload.get("settings"),
                include_seed_data=bool(payload.get("include_seed_data", True)),
            )
        if action == "upgrade":
            return await app_lifecycle.update_app_from_library(
                app_id=item.app_id,
                actor_id=item.principal_id,
                version=payload.get("version"),
            )
        if action == "pause":
            return await app_lifecycle.pause_app(
                app_id=item.app_id, actor_id=item.principal_id
            )
        if action == "resume":
            return await app_lifecycle.resume_app(
                app_id=item.app_id, actor_id=item.principal_id
            )
        if action == "uninstall":
            return await app_lifecycle.uninstall_app(
                app_id=item.app_id,
                actor_id=item.principal_id,
                archive=bool(payload.get("archive", True)),
            )
        if action == "finalize_install":
            return await app_lifecycle.finalize_install(
                app_id=item.app_id,
                actor_id=item.principal_id,
                install_token=str(payload["install_token"]),
                settings=dict(payload.get("settings") or {}),
            )
        raise WorkError(
            "work.permanent", f"unsupported app lifecycle action {action!r}"
        )

    result = await _with_supervised_heartbeat(
        item, worker_id=worker_id, lease_seconds=lease_seconds, body=_body
    )
    result_refs = [f"app_lifecycle:{action}"]
    result_app_id = (
        str(result.get("app_id") or "") if isinstance(result, dict) else ""
    ) or item.app_id
    if result_app_id:
        result_refs.append(f"app:{result_app_id}")
    return await work_items.transition_leased(
        item.work_item_id,
        lease_token=item.lease_token,
        lease_fence=int(item.lease_fence or 0),
        expected_status="running",
        target="succeeded",
        fields={"result_refs": result_refs},
    )


_MAX_JOB_OBJECT_REFS = 20


def _job_object_refs(result: Any) -> list:
    """``entry:<id>`` references for the records a job tool says it acted on.

    A tool lists them as ``object_refs: [{"kind": "entry", "id": ...}]`` in its
    result. They are pointers for the job list to link to; anyone following one
    is checked against that record's own access rules.
    """
    refs: list = []
    listed = result.get("object_refs") if isinstance(result, dict) else None
    for ref in listed or []:
        if not isinstance(ref, dict) or str(ref.get("kind") or "") != "entry":
            continue
        rid = str(ref.get("id") or "").strip()
        if rid and len(rid) <= 120 and f"entry:{rid}" not in refs:
            refs.append(f"entry:{rid}")
        if len(refs) >= _MAX_JOB_OBJECT_REFS:
            break
    return refs


async def _handle_app_tool(
    item: WorkItem, *, worker_id: str, lease_seconds: float
) -> WorkItem:
    """Run one of an App's own tools as a durable background job.

    The tool is re-resolved from the workspace registry at run time (the
    registry is per process and rebuilt on boot) and must still belong to
    the App that queued it. It runs as the queuing principal in the queuing
    workspace, under the item's lease, and may report progress through
    ``ToolContext.report_progress``.
    """
    await _recheck_principal_workspace(item)
    payload = dict(item.input_payload or {})
    tool_key = str(payload.get("tool_key") or "").strip()
    bundle_slug = str(payload.get("bundle_slug") or "").strip()
    from app.services.hooks.registry import ToolContext, get_workspace_tools
    from app.services.hooks.tool_dispatch import run_tool

    spec = get_workspace_tools(item.workspace_id).get(tool_key)
    if spec is None:
        # Bundles register after boot; a missing tool is usually temporary.
        raise WorkError(
            "work.transient_tool_unavailable", f"tool {tool_key!r} is not registered"
        )
    if str(spec.get("_bundle_slug") or "") != bundle_slug:
        raise WorkError(
            "work.policy_denied", "the tool no longer belongs to the App that queued it"
        )
    ctx = ToolContext(
        user_id=item.principal_id,
        workspace_id=item.workspace_id,
        scope=f"job:{item.work_item_id}",
        bundle_slug=bundle_slug,
    )
    ctx.job_id = item.work_item_id
    ctx.job_lease = (item.lease_token, int(item.lease_fence or 0))
    execution = work_execution.build_work_execution_context(
        work_item=item,
        logical_step_key=work_execution.logical_step_key_for(kind="app_tool"),
    )

    async def _body() -> Any:
        # Same gate every effectful work kind passes: lease, deadline, cancel
        # and "the App is still the version this job was queued against".
        await work_execution.assert_effect_boundary_allowed(execution)
        from app.api.errors import InsufficientPermissionsError
        from app.services.workspace_tools import require_workspace_tool_access

        try:
            await require_workspace_tool_access(
                user_id=item.principal_id, workspace_id=item.workspace_id, spec=spec
            )
        except InsufficientPermissionsError as exc:
            raise WorkError("work.policy_denied", exc.message) from exc
        from app.middleware.permissions_cache import app_job_fact_scope
        from app.services.app_operations.event_outbox import flush_deferred_job_events

        with app_job_fact_scope():
            try:
                return await run_tool(spec, dict(payload.get("input") or {}), ctx)
            finally:
                await flush_deferred_job_events()

    try:
        result = await _with_supervised_heartbeat(
            item, worker_id=worker_id, lease_seconds=lease_seconds, body=_body
        )
    except (WorkError, BadRequestError):
        raise
    except Exception as exc:  # noqa: BLE001 - an App's bug or a dropped connection
        # Left alone this would leave the job "running" until its lease ran out.
        # Retry with backoff; the attempt limit then dead-letters it.
        log.exception("App job %s (%s) raised", item.work_item_id, tool_key)
        raise WorkError(
            "work.transient_app_tool", f"{type(exc).__name__}: {str(exc)[:300]}"
        ) from exc
    if isinstance(result, dict) and result.get("ok") is False:
        reason = str(
            result.get("reason") or result.get("error") or "the App job failed"
        )
        if result.get("retry"):
            raise WorkError("work.transient_app_tool", reason)
        return await work_items.transition_leased(
            item.work_item_id,
            lease_token=item.lease_token,
            lease_fence=int(item.lease_fence or 0),
            expected_status="running",
            target="failed",
            fields={
                "failure": work_items.normalize_failure(
                    class_="permanent",
                    code="app_tool.failed",
                    message=reason,
                    retryable=False,
                )
            },
        )
    return await work_items.transition_leased(
        item.work_item_id,
        lease_token=item.lease_token,
        lease_fence=int(item.lease_fence or 0),
        expected_status="running",
        target="succeeded",
        fields={"result_refs": [f"app_tool:{tool_key}", *_job_object_refs(result)]},
    )


async def _release_routine_chat_turn(item: WorkItem) -> None:
    """Release only this routine attempt's slot after durable worker settlement."""
    from app.services import chat_turn_registry
    from app.services.chat_thread_events import notify_thread_stream_update

    handle = chat_turn_registry.get_turn(item.thread_id)
    if (
        handle is None
        or handle.work_item_id != item.work_item_id
        or handle.work_lease_fence != int(item.lease_fence or 0)
    ):
        return
    released = await chat_turn_registry.release_turn(
        item.thread_id, expected_turn_id=handle.turn_id
    )
    if released:
        await notify_thread_stream_update(
            item.principal_id,
            item.thread_id,
            status="completed",
            workspace_id=item.workspace_id or None,
            turn_id=handle.turn_id,
            extra={"origin": "routine_task"},
        )


async def execute_claimed_work(
    item: WorkItem,
    *,
    worker_id: str = "work-worker",
    lease_seconds: float = DEFAULT_LEASE_SECONDS,
) -> WorkItem:
    """Execute one item with a fresh, task-local authorization memo."""
    from app.middleware.permissions_cache import isolated_permissions_cache
    from app.services.performance import worker_trace

    with (
        worker_trace(
            (item.input_payload or {}).get("performance_traceparent")
        ) as diagnostics,
        isolated_permissions_cache(),
    ):
        result = await _execute_claimed_work(
            item, worker_id=worker_id, lease_seconds=lease_seconds
        )
        if diagnostics is not None:
            diagnostics["outcome"] = getattr(result, "status", "completed")
            failure = getattr(result, "failure", None)
            if isinstance(failure, dict):
                diagnostics["error_code"] = failure.get("code")
        return result


async def _execute_claimed_work(
    item: WorkItem,
    *,
    worker_id: str,
    lease_seconds: float,
) -> WorkItem:
    """Run one leased WorkItem through the static handler table."""
    _maybe_crash("after_claim")
    kind = (item.kind or "").strip()
    if kind not in HANDLED_KINDS:
        return await work_items.transition_leased(
            item.work_item_id,
            lease_token=item.lease_token,
            lease_fence=int(item.lease_fence or 0),
            expected_status="running",
            target="failed",
            fields={
                "failure": work_items.normalize_failure(
                    class_="permanent",
                    code="work.unknown_kind",
                    message=f"unknown kind {kind!r}",
                    retryable=False,
                )
            },
        )
    # Native chat owns atomic transcript/run/admission terminalization. Do not
    # send its storage or fencing errors through the generic transition path,
    # which would leave its principal permit and thread reservation stranded.
    if kind == "chat_turn":
        finished = await _handle_chat_turn(
            item, worker_id=worker_id, lease_seconds=lease_seconds
        )
        # After the turn transaction commits. A delivery failure stays off
        # the WorkItem and does not send a second WhatsApp message.
        try:
            from app.agentive.services.whatsapp_chat_bridge import (
                deliver_terminal_whatsapp_reply,
            )

            await deliver_terminal_whatsapp_reply(finished)
        except Exception:  # noqa: BLE001 — delivery must not change the WorkItem
            log.exception(
                "whatsapp terminal delivery failed for work item %s",
                getattr(finished, "work_item_id", ""),
            )
        return finished
    try:
        if kind == "capability":
            return await _handle_capability(
                item, worker_id=worker_id, lease_seconds=lease_seconds
            )
        if kind == "routine_turn":
            return await _handle_routine_turn_safe(
                item, worker_id=worker_id, lease_seconds=lease_seconds
            )
        if kind == "approval_resume":
            return await _handle_approval_resume(
                item, worker_id=worker_id, lease_seconds=lease_seconds
            )
        if kind == "event_trigger":
            return await _handle_event_trigger(
                item, worker_id=worker_id, lease_seconds=lease_seconds
            )
        if kind == "migration":
            return await _handle_migration(
                item, worker_id=worker_id, lease_seconds=lease_seconds
            )
        if kind == "app_lifecycle":
            return await _handle_app_lifecycle(
                item, worker_id=worker_id, lease_seconds=lease_seconds
            )
        if kind == "app_tool":
            return await _handle_app_tool(
                item, worker_id=worker_id, lease_seconds=lease_seconds
            )
        if kind == "email_dispatch":
            from app.services.email_delivery import run_email_work

            context = work_execution.build_work_execution_context(
                work_item=item, logical_step_key="email_dispatch:0"
            )
            await _with_supervised_heartbeat(
                item,
                worker_id=worker_id,
                lease_seconds=lease_seconds,
                body=lambda: run_email_work(item, context),
            )
            return await work_items.transition_leased(
                item.work_item_id,
                lease_token=item.lease_token,
                lease_fence=int(item.lease_fence or 0),
                expected_status="running",
                target="succeeded",
            )
        if kind == "chat_title":
            from app.services.chat_titles import run_conversation_title_work

            async def title_body() -> None:
                try:
                    async with asyncio.timeout(20):
                        await run_conversation_title_work(item)
                except TimeoutError as exc:
                    raise WorkError(
                        "work.title_unavailable", "optional title work timed out"
                    ) from exc

            await _with_supervised_heartbeat(
                item, worker_id=worker_id, lease_seconds=lease_seconds, body=title_body
            )
            return await work_items.transition_leased(
                item.work_item_id,
                lease_token=item.lease_token,
                lease_fence=int(item.lease_fence or 0),
                expected_status="running",
                target="succeeded",
            )
        if kind == "entry_revision_check":
            from app.agentive.services.entry_revision_check import (
                execute_entry_revision_check,
            )

            return await execute_entry_revision_check(item)
        if kind == "mandate_entry_read":
            from app.agentive.services.work_mandate_entry_execution import (
                publish_entry_read_mandate,
                run_entry_read_mandate,
                settle_entry_read_mandate_error,
            )

            context = work_execution.build_work_execution_context(
                work_item=item, logical_step_key="mandate_entry_read:0"
            )
            try:
                revision, result = await _with_supervised_heartbeat(
                    item,
                    worker_id=worker_id,
                    lease_seconds=lease_seconds,
                    body=lambda: run_entry_read_mandate(context),
                )
                return await publish_entry_read_mandate(context, revision, result)
            except WorkError as exc:
                return await settle_entry_read_mandate_error(item, exc)
        if kind == "resident_assignment":
            from app.services.resident_assignment_execution import (
                prepare_resident_assignment,
                publish_resident_assignment_preparation,
            )

            context = work_execution.build_work_execution_context(
                work_item=item, logical_step_key="resident_assignment:0"
            )
            revision, result = await _with_supervised_heartbeat(
                item,
                worker_id=worker_id,
                lease_seconds=lease_seconds,
                body=lambda: prepare_resident_assignment(context),
            )
            return await publish_resident_assignment_preparation(
                context, revision, result
            )
        if kind == "attachment_analysis":
            from app.services.attachment_metadata.analysis import (
                run_attachment_analysis,
            )

            context = work_execution.build_work_execution_context(
                work_item=item, logical_step_key="attachment_analysis:0"
            )
            await _with_supervised_heartbeat(
                item,
                worker_id=worker_id,
                lease_seconds=lease_seconds,
                body=lambda: run_attachment_analysis(item, context),
            )
            return await work_items.transition_leased(
                item.work_item_id,
                lease_token=item.lease_token,
                lease_fence=int(item.lease_fence or 0),
                expected_status="running",
                target="succeeded",
            )
    except BadRequestError as exc:
        # Known permanent input/lifecycle failures must terminalize. Leaving
        # status=running would let recovery reclaim the same invalid input.
        # Validation subclasses retain their specific public failure code.
        code = getattr(exc, "error_code", None) or "app_lifecycle_blocked"
        message = getattr(exc, "message", None) or str(exc)
        return await work_items.transition_leased(
            item.work_item_id,
            lease_token=item.lease_token,
            lease_fence=int(item.lease_fence or 0),
            expected_status="running",
            target="failed",
            fields={
                "failure": WorkFailure(
                    class_="permanent",
                    code=str(code),
                    message=str(message),
                    retryable=False,
                ).model_dump(by_alias=True)
            },
        )
    except WorkError as exc:
        if exc.code in {"work.lease_lost", "work.cancelled", "work.deadline_exceeded"}:
            # Leave item for recovery / cancel path — do not complete.
            raise
        retryable = exc.code.startswith("work.") and "transient" in exc.code
        failure = WorkFailure(
            class_="transient" if retryable else "permanent",
            code=exc.code,
            message=exc.message,
            retryable=retryable,
        )
        if retryable:
            updated = await work_items.schedule_retry(
                item.work_item_id,
                lease_token=item.lease_token,
                lease_fence=int(item.lease_fence or 0),
                failure=failure,
                retry_after_seconds=(
                    exc.retry_after if kind == "email_dispatch" else 0.0
                ),
            )
            if kind == "migration" and updated.status == "dead_letter":
                # Once bounded attempts are exhausted, reconcile only this
                # exact obsolete tracker. If storage is still unavailable,
                # startup reconciliation remains the fallback.
                payload = dict(updated.input_payload or {})
                profile_id = str(payload.get("operational_model_id") or "")
                fingerprint = str(payload.get("manifest_fingerprint") or "")
                if profile_id and fingerprint:
                    try:
                        from app.services.migrations.runner import (
                            reconcile_orphaned_migrations,
                        )

                        await reconcile_orphaned_migrations(
                            profile_id=profile_id,
                            expected_manifest_fingerprint=fingerprint,
                        )
                    except Exception:
                        log.exception(
                            "Exhausted migration tracker could not be reconciled"
                        )
            return updated
        return await work_items.transition_leased(
            item.work_item_id,
            lease_token=item.lease_token,
            lease_fence=int(item.lease_fence or 0),
            expected_status="running",
            target="failed",
            fields={"failure": failure.model_dump(by_alias=True)},
        )
    finally:
        if kind == "routine_turn":
            # The stream deliberately leaves leased turns fenced. Unlike a
            # durable interactive turn, a routine previously had no owner of
            # this final cleanup, blocking every later fire as thread_busy.
            try:
                await _release_routine_chat_turn(item)
            except Exception:
                log.exception(
                    "Failed to release routine chat turn %s", item.work_item_id
                )
    raise WorkError("work.unknown_kind", f"unhandled kind {kind}")


async def process_one_due_item(
    *,
    worker_id: str = "work-worker",
    lease_seconds: float = DEFAULT_LEASE_SECONDS,
    work_item_id: Optional[str] = None,
    kinds: Optional[frozenset[str]] = None,
    exclude_kinds: Optional[frozenset[str]] = None,
    claim_cursor: Optional[dict[str, str]] = None,
    follow_up_cursor: Optional[dict[str, str]] = None,
) -> Optional[WorkItem]:
    """Claim one due item (optional id, optionally limited by kind) and execute it."""
    claimed = await work_items.claim_due_candidate(
        worker_id=worker_id,
        lease_seconds=lease_seconds,
        work_item_id=work_item_id,
        kinds=kinds,
        exclude_kinds=exclude_kinds,
        claim_cursor=claim_cursor,
    )
    if claimed is None and work_item_id is None and follow_up_cursor is not None:
        from app.services.chat_followups import promote_next_chat_follow_up

        receipt = await promote_next_chat_follow_up(follow_up_cursor)
        if receipt is not None:
            claimed = await work_items.claim_due_candidate(
                worker_id=worker_id,
                lease_seconds=lease_seconds,
                work_item_id=receipt.work_item_id,
                kinds=kinds,
                exclude_kinds=exclude_kinds,
            )
    if claimed is None:
        return None
    _maybe_crash("after_enqueue")
    return await execute_claimed_work(
        claimed, worker_id=worker_id, lease_seconds=lease_seconds
    )


async def worker_loop(
    *,
    worker_id: str = "work-worker",
    lease_seconds: float = DEFAULT_LEASE_SECONDS,
    idle_sleep: float = 0.5,
    stop_event: Optional[asyncio.Event] = None,
    kinds: Optional[frozenset[str]] = None,
    exclude_kinds: Optional[frozenset[str]] = None,
) -> None:
    """Background poll loop. Stops when ``stop_event`` is set."""
    stop = stop_event or asyncio.Event()
    claim_cursor: dict[str, str] = {}
    follow_up_cursor: dict[str, str] | None = (
        {} if kinds == frozenset({"chat_turn"}) else None
    )
    while not stop.is_set():
        try:
            result = await process_one_due_item(
                worker_id=worker_id,
                lease_seconds=lease_seconds,
                kinds=kinds,
                exclude_kinds=exclude_kinds,
                claim_cursor=claim_cursor,
                follow_up_cursor=follow_up_cursor,
            )
            if result is None and follow_up_cursor is not None:
                from app.services.chat_turn_wake import wait_for_chat_work

                await wait_for_chat_work(stop, idle_sleep)
            elif result is None:
                try:
                    await asyncio.wait_for(stop.wait(), timeout=idle_sleep)
                except asyncio.TimeoutError:
                    pass
        except WorkError as exc:
            log.info("work worker pass ended: %s", exc.code)
        except Exception:  # noqa: BLE001
            log.exception("work worker pass failed")
            await asyncio.sleep(idle_sleep)


__all__ = [
    "HANDLED_KINDS",
    "clear_test_handlers",
    "execute_claimed_work",
    "process_one_due_item",
    "register_test_handler",
    "set_crash_point",
    "worker_loop",
]
