"""Background loop executing due ``RoutineTask`` rows (user-issued recurring
chat instructions — Routine Tasks feature).

Fourth instance of the ``sync_loop`` / ``approval_ttl_loop`` /
``app_install_reaper`` ``asyncio.create_task`` background-loop pattern (see
``app_install_reaper.py``'s module docstring for the precedent). jvspatial
ships its own ``SchedulerService`` (``jvspatial/api/integrations/scheduler``)
but it was deliberately NOT used here:

1. Its own ``ScheduledTask`` model is explicitly documented as "not a graph
   Node — scheduler tasks are runtime constructs" (in-memory only, wiped on
   restart) — adopting it would not remove the need for this module's own
   persisted-Node + re-query-every-tick approach.
2. It executes on a background OS thread (the ``schedule`` package +
   ``ThreadPoolExecutor``), not Integral's asyncio loop — a thread-affinity
   risk for async DB drivers on a feature whose entire job is triggering
   user writes.
3. Its timezone is one global setting on the whole service, not per-task —
   doesn't fit "9am in THIS user's timezone."

This loop is fully async-native and reuses the EXISTING agent-turn
machinery via in-process ``invoke_route_in_process(agent_turn, …)`` —
no HTTP loopback / service-auth dependency. See ``_run_one`` below.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional, Set, Tuple

from app.agentive.nodes import RoutineTask
from app.schemas.agentive.routines import DURABLE_OBSERVATION_MODES
from app.utils.time import utc_now, utc_now_iso

logger = logging.getLogger(__name__)

_DEFAULT_INTERVAL_SECONDS = 60
_MAX_CONSECUTIVE_FAILURES = 5
# Upper bound on routines executing at once across ALL users (each run holds
# an LLM stream). Per-user dispatch is additionally serialized — see
# ``run_scheduler_pass`` — so one user's N due routines never trip their own
# ``MAX_CONCURRENT_TURNS_PER_USER`` cap.
_DEFAULT_MAX_PARALLEL_RUNS = 4
# A run refused because the bound thread is busy (or the user is at their
# turn cap) is NOT a failure — retry shortly instead of waiting for the next
# cron slot, and never count it toward auto-pause.
_SKIP_RETRY_SECONDS = 120

# Fixed marker prepended to every replayed instruction so the model can tell
# a scheduled replay from a fresh live ask (integral-scheduling/SKILL.md
# documents the duplicate-routine failure mode when this signal is absent).
SCHEDULED_REPLAY_MARKER = (
    "[Scheduled routine replay — perform the task; do not create or modify routines]"
)


class _TurnBusy(Exception):
    """Raised by ``_run_agent_turn`` when ``acquire_turn`` refused admission."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _interval_seconds() -> int:
    env_val = os.environ.get("ROUTINE_TASK_SCHEDULER_INTERVAL_SECONDS")
    if env_val is not None:
        try:
            return int(env_val)
        except ValueError:
            pass
    return _DEFAULT_INTERVAL_SECONDS


def _max_parallel_runs() -> int:
    env_val = os.environ.get("ROUTINE_TASK_SCHEDULER_MAX_PARALLEL_RUNS")
    if env_val is not None:
        try:
            return max(int(env_val), 1)
        except ValueError:
            pass
    return _DEFAULT_MAX_PARALLEL_RUNS


def replay_prompt(task: RoutineTask) -> str:
    """The exact prompt a scheduled run hands the agent (marker + instruction)."""
    return f"{SCHEDULED_REPLAY_MARKER}\n{task.instruction}"


async def _permission_gate(
    task: RoutineTask, *, allow_pending_app_thread: bool = False
) -> Optional[str]:
    """Return a failure reason string if the run must NOT proceed, else None.

    Fail-closed re-check of the CREATING user's LIVE access — never trusts a
    cached value from creation time. A revoked workspace membership or
    write-scope resource must stop the routine immediately, not on some
    future audit pass.
    """
    from app.services.workspace_permissions import can_access_workspace

    if task.workspace_id:
        workspace_role = await can_access_workspace(task.user_id, task.workspace_id)
        if workspace_role == "none":
            return f"user no longer has access to workspace {task.workspace_id}"

    if task.write_scope:
        from app.services.permissions import resolve_role

        for grant in task.write_scope:
            resource_type = grant.get("resource_type")
            resource_id = grant.get("resource_id")
            if not resource_type or not resource_id:
                # Fail closed. This gate's contract is to stop the routine on
                # anything it cannot positively verify; skipping a malformed
                # grant silently treated it as passing. ``write_scope`` is
                # model-authored via integral_create_routine and stored
                # verbatim, so a typeless entry is exactly the case that must
                # not slip through.
                return f"write_scope grant is malformed ({grant!r})"
            resource_role = await resolve_role(task.user_id, resource_type, resource_id)
            if resource_role is None:
                return (
                    f"user no longer has access to {resource_type} {resource_id} "
                    "(write_scope grant)"
                )

    from app.models.nodes import App, ChatThread

    source_app_id = str(getattr(task, "source_app_id", "") or "").strip()
    app = await App.get(source_app_id) if source_app_id else None
    if source_app_id:
        if app is None or str(getattr(app, "lifecycle_state", "") or "") != "active":
            state = getattr(app, "lifecycle_state", "missing") if app else "missing"
            return f"source app {source_app_id} is not active (state={state})"

    if not task.thread_id:
        if allow_pending_app_thread and task.awaits_app_schedule_thread:
            if app is None or app.workspace_id != task.workspace_id:
                return "source app is not in the routine workspace"
            return None
        return "bound chat thread was deleted or archived"
    thread = await ChatThread.get(task.thread_id)
    if thread is None or getattr(thread, "archived", False):
        return "bound chat thread was deleted or archived"

    return None


async def _notify_auto_paused(task: RoutineTask, *, reason: str) -> None:
    try:
        from app.services.notification_router import dispatch as notify_dispatch

        await notify_dispatch(
            user_id=task.user_id,
            kind="system",
            payload={
                "summary": "A routine was paused",
                "content": (
                    f"Your routine “{task.instruction[:60]}” was "
                    f"automatically paused: {reason}. Resume it from chat "
                    "once you've resolved the issue."
                ),
            },
            actor_id="system",
            actor_kind="system",
        )
    except Exception:  # noqa: BLE001
        logger.warning(
            "routine_task_scheduler: notify_auto_paused failed for %s",
            task.id,
            exc_info=True,
        )


async def _emit_run_event(
    task: RoutineTask,
    *,
    action: Literal[
        "routine_task.run_completed",
        "routine_task.auto_paused",
        "routine_task.completed",
    ],
    details: Dict[str, Any],
) -> None:
    try:
        from app.services.change_event import emit_change_event

        await emit_change_event(
            actor_kind="agent",
            actor_id=task.user_id,
            action=action,
            resource_type="RoutineTask",
            resource_id=task.id,
            before=None,
            after={
                "id": task.id,
                "status": task.status,
                "last_run_status": task.last_run_status,
            },
            scope=f"workspace:{task.workspace_id}",
            details={"routine_task_id": task.id, **details},
        )
    except Exception:  # noqa: BLE001
        logger.warning(
            "routine_task_scheduler: emit_change_event failed for %s",
            task.id,
            exc_info=True,
        )


async def _auto_pause(task: RoutineTask, *, reason: str) -> None:
    from app.agentive.services.routine_state import locked_routine

    async with locked_routine(task.id) as current:
        if current is None or current.status != "active":
            return
        task = current
        task.status = "paused"
        task.last_run_status = "error"
        task.last_run_error = reason
        task.updated_at = utc_now_iso()
        await task.save()
    await _emit_run_event(
        task, action="routine_task.auto_paused", details={"reason": reason}
    )
    await _notify_auto_paused(task, reason=reason)
    logger.warning("routine_task_scheduler: auto-paused %s: %s", task.id, reason)


async def _run_agent_turn(task: RoutineTask) -> Tuple[bool, Optional[str]]:
    """Run one routine as an in-process agent-turn (no HTTP loopback).

    Uses ``invoke_route_in_process`` under the task owner's principal so we
    do not depend on ``INTEGRAL_SERVICE_KEY`` / JWT handoff for
    ``POST /chat/threads/{id}/agent-turn`` — that HTTP path 401'd in
    deployments where ServiceAuth middleware is missing or mis-ordered
    relative to jvspatial auth (error_code ``authentication_required``).

    Drains the SSE stream to completion; message persistence is a side
    effect inside ``generate_chat_turn_sse``.
    """
    from app.agentive.tooling.invoke import invoke_route_in_process
    from app.api.ai_chat import agent_turn
    from app.api.errors import JVSpatialAPIException, ResourceConflictError

    prompt = replay_prompt(task)
    try:
        result = await invoke_route_in_process(
            agent_turn,
            principal_id=task.user_id,
            scope=task.workspace_id or None,
            thread_id=task.thread_id,
            prompt=prompt,
            origin="routine_task",
            json_body={
                "prompt": prompt,
                "origin": "routine_task",
            },
        )
    except ResourceConflictError as exc:
        # ``acquire_turn`` admission refusals (thread already answering / user
        # at the concurrent-turn cap) are transient — not a failed run.
        reason = str((getattr(exc, "details", None) or {}).get("reason") or "")
        if reason in ("thread_busy", "user_turn_limit"):
            logger.info(
                "routine_task_scheduler: agent-turn deferred for %s (%s)",
                task.id,
                reason,
            )
            raise _TurnBusy(reason) from exc
        logger.warning(
            "routine_task_scheduler: agent-turn rejected for %s: %s",
            task.id,
            exc,
        )
        return False, f"Agent turn rejected: {getattr(exc, 'message', str(exc))}"
    except JVSpatialAPIException as exc:
        logger.warning(
            "routine_task_scheduler: agent-turn rejected for %s: %s",
            task.id,
            exc,
        )
        return False, f"Agent turn rejected: {getattr(exc, 'message', str(exc))}"
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "routine_task_scheduler: agent-turn failed for %s: %s",
            task.id,
            exc,
            exc_info=True,
        )
        return False, f"Agent turn failed: {exc}"

    if isinstance(result, dict) and result.get("error"):
        msg = result.get("message") or result.get("error_code") or "Agent turn failed"
        return False, str(msg)

    # StreamingResponse — drain so persistence side-effects complete.
    body_iterator = getattr(result, "body_iterator", None)
    if body_iterator is not None:
        from app.services.chat_sse import settled_chat_turn_outcome

        try:
            return await settled_chat_turn_outcome(body_iterator)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "routine_task_scheduler: agent-turn stream failed for %s: %s",
                task.id,
                exc,
                exc_info=True,
            )
            return False, f"Agent turn stream failed: {exc}"
        finally:
            close = getattr(body_iterator, "aclose", None)
            if callable(close):
                try:
                    await close()
                except Exception:  # cleanup must not hide the actual outcome
                    logger.warning(
                        "routine_task_scheduler: failed to close agent stream for %s",
                        task.id,
                        exc_info=True,
                    )
    return False, "Agent turn did not return a completion stream"


async def _snapshot_pending_tokens(task: RoutineTask) -> Optional[Set[str]]:
    """Tokens already pending on the routine's session BEFORE its turn runs.

    Anything in this set was staged by someone else (typically the user, in
    the same chat thread) and has not been reviewed — the routine's
    pre-approved ``write_scope`` must never bless it.

    Fail-CLOSED: returns ``None`` when the snapshot could not be taken. An
    empty set means "observed, nothing was pending"; ``None`` means "unknown",
    and the caller MUST skip reconciliation entirely rather than treat every
    card in the session as the routine's to bless.
    """
    if not task.write_scope:
        return set()
    try:
        from app.agentive.staging import list_pending_tokens
        from app.models.nodes import ChatThread

        thread = await ChatThread.get(task.thread_id)
        if thread is None:
            return set()
        pending = await list_pending_tokens(task.user_id, thread.provider_session_id)
        return {sc.token for sc in pending}
    except Exception:  # noqa: BLE001
        logger.warning(
            "routine_task_scheduler: pending-token snapshot failed for %s — "
            "write-scope reconciliation will be skipped for this run",
            task.id,
            exc_info=True,
        )
        return None


def _minted_during_turn(created_at: Any, turn_started_at: datetime) -> bool:
    """True only when ``created_at`` is provably at/after the turn start.

    Fail-closed: an absent or unparseable ``created_at`` returns False, so an
    undatable card is left pending for manual review rather than blessed.
    """
    if not isinstance(created_at, datetime):
        return False
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    if turn_started_at.tzinfo is None:
        turn_started_at = turn_started_at.replace(tzinfo=timezone.utc)
    return created_at >= turn_started_at


async def _reconcile_write_scope(
    task: RoutineTask,
    *,
    preexisting_tokens: Optional[Set[str]] = None,
    turn_started_at: Optional[datetime] = None,
) -> None:
    """Legacy scan cannot authorize cards; the broker owns exact-origin execution."""
    return None


async def _record_failed_run(task: RoutineTask, *, reason: str) -> None:
    """Patch fresh progress without replacing owner edits or reviving a stop."""
    from app.agentive.services.routine_state import locked_routine

    async with locked_routine(task.id) as current:
        if current is None or current.status != "active":
            return
        task = current
        task.last_run_at = utc_now_iso()
        task.last_run_status = "error"
        task.last_run_error = reason
        task.consecutive_failures += 1
        if not (task.cron or "").strip():
            task.next_run_at = (
                utc_now() + timedelta(seconds=_SKIP_RETRY_SECONDS)
            ).isoformat()
        paused = task.consecutive_failures >= _MAX_CONSECUTIVE_FAILURES
        if paused:
            task.status = "paused"
            task.last_run_error = f"{task.consecutive_failures} consecutive failed runs"
        task.updated_at = utc_now_iso()
        await task.save()
    if paused:
        await _emit_run_event(
            task,
            action="routine_task.auto_paused",
            details={"reason": task.last_run_error},
        )
        await _notify_auto_paused(task, reason=task.last_run_error)
    else:
        await _emit_run_event(
            task,
            action="routine_task.run_completed",
            details={"status": "error", "reason": task.last_run_error},
        )


async def _record_skipped_run(task: RoutineTask, *, reason: str) -> None:
    """Defer from fresh state; a skipped run cannot overwrite a later stop/edit."""
    from app.agentive.services.routine_state import locked_routine

    async with locked_routine(task.id) as current:
        if current is None or current.status != "active":
            return
        task = current
        task.last_run_at = utc_now_iso()
        task.last_run_status = "skipped"
        task.last_run_error = None
        retry_iso = (utc_now() + timedelta(seconds=_SKIP_RETRY_SECONDS)).isoformat()
        if not task.next_run_at or retry_iso < task.next_run_at:
            task.next_run_at = retry_iso
        task.updated_at = utc_now_iso()
        await task.save()
    logger.info(
        "routine_task_scheduler: run skipped for %s (%s) — retry at %s",
        task.id,
        reason,
        task.next_run_at,
    )
    await _emit_run_event(
        task,
        action="routine_task.run_completed",
        details={"status": "skipped", "reason": reason},
    )


async def _run_one(task_id: str) -> None:
    """Execute one due routine. Isolated per-task so one failure never
    affects sibling tasks dispatched in the same tick.

    Nothing awaits the dispatched task (see ``run_scheduler_pass``), so an
    exception escaping here would otherwise vanish after ``next_run_at`` was
    already advanced — the run silently lost. Top-level guard records it on
    the row like any other failed attempt.
    """
    task = await RoutineTask.get(task_id)
    if task is None or task.status != "active":
        return
    try:
        await _execute_run(task)
    except Exception as exc:  # noqa: BLE001 — never lose a run silently
        logger.warning(
            "routine_task_scheduler: run crashed for %s: %s",
            task_id,
            exc,
            exc_info=True,
        )
        try:
            fresh = await RoutineTask.get(task_id) or task
            if fresh.status != "active":
                return
            fresh.last_run_at = utc_now_iso()
            await _record_failed_run(fresh, reason=f"Run crashed: {exc}")
        except Exception:  # noqa: BLE001
            logger.warning(
                "routine_task_scheduler: failed to record crash for %s",
                task_id,
                exc_info=True,
            )


def _same_condition_snapshot(current: RoutineTask, snapshot: RoutineTask) -> bool:
    from app.agentive.services.routine_mandate import routine_mandate_fingerprint

    return (
        current.updated_at,
        current.source_staging_token,
        routine_mandate_fingerprint(current),
    ) == (
        snapshot.updated_at,
        snapshot.source_staging_token,
        routine_mandate_fingerprint(snapshot),
    )


def _is_current_condition(current: RoutineTask | None, task: RoutineTask) -> bool:
    return (
        current is not None
        and current.status == "active"
        and current.user_id == task.user_id
        and current.workspace_id == task.workspace_id
        and _same_condition_snapshot(current, task)
    )


async def _authorized_condition(
    task: RoutineTask,
) -> tuple[RoutineTask | None, str | None]:
    """Recheck current routine authority before any condition is dispatched."""
    from app.agentive.services.routine_state import locked_routine

    async with locked_routine(task.id, principal_id=task.user_id) as current:
        if current is None or not _is_current_condition(current, task):
            return None, None
        if (
            current.delivery_mode != "agent"
            or current.source_staging_token
            or not current.source_app_id
            or not current.source_schedule_key
            or not current.run_if_tool
        ):
            return current, "condition requires an App-bundled agent schedule"
        return current, await _permission_gate(
            current, allow_pending_app_thread=current.awaits_app_schedule_thread
        )


async def _prepare_scheduled_run(
    task: RoutineTask, *, condition_checked: bool = False
) -> tuple[RoutineTask | None, str | None]:
    """Bind an App schedule's first chat under the same fence as owner edits."""
    if not task.awaits_app_schedule_thread and not task.run_if_tool:
        return task, await _permission_gate(task)

    from app.agentive.services.routine_state import locked_routine
    from app.agentive.services.routine_tasks import APP_SCHEDULE_THREAD_PROVIDER
    from app.services.chat_threads import create_thread

    async with locked_routine(task.id, principal_id=task.user_id) as current:
        if (
            current is None
            or current.status != "active"
            or current.user_id != task.user_id
            or current.workspace_id != task.workspace_id
        ):
            return None, None
        if (task.run_if_tool or current.run_if_tool) and (
            not condition_checked or not _same_condition_snapshot(current, task)
        ):
            # A condition edit during the read is for the next slot, not this one.
            return None, None
        reason = await _permission_gate(current, allow_pending_app_thread=True)
        if reason is not None:
            return current, reason
        if current.awaits_app_schedule_thread:
            thread = await create_thread(
                user_id=current.user_id,
                workspace_id=current.workspace_id,
                provider_id=APP_SCHEDULE_THREAD_PROVIDER,
                agent_id=current.agent_id,
                title=current.pending_thread_title,
            )
            current.thread_id = thread.id
            current.pending_thread_title = ""
            current.updated_at = utc_now_iso()
            await current.save()
        return current, None


async def _nothing_to_do(task: RoutineTask) -> bool:
    """Read the authorized App condition without creating a chat or agent turn."""
    from app.agentive.services.routine_state import locked_routine
    from app.services.workspace_tools import invoke_scheduled_app_read

    async def admit_dispatch() -> bool:
        # A pause, stop or edit before this fence wins. After it, this is
        # the current read; don't hold the lock while the handler runs.
        async with locked_routine(task.id, principal_id=task.user_id) as current:
            return _is_current_condition(current, task)

    try:
        result = await asyncio.wait_for(
            invoke_scheduled_app_read(
                user_id=task.user_id,
                workspace_id=task.workspace_id,
                app_id=task.source_app_id,
                tool_key=task.run_if_tool,
                admit_dispatch=admit_dispatch,
            ),
            timeout=15,
        )
        if result is None:
            return True
        count = result["count"]
    except Exception as exc:  # noqa: BLE001 — defer this slot when uncertain
        logger.warning(
            "routine_task_scheduler: condition unavailable for %s (%s)",
            task.id,
            type(exc).__name__,
        )
        return True
    return type(count) is not int or count <= 0


async def _execute_run(task: RoutineTask) -> None:
    if task.run_if_tool:
        admitted, reason = await _authorized_condition(task)
        if admitted is None:
            return
        if reason is not None:
            await _auto_pause(admitted, reason=reason)
            return
        task = admitted
        if await _nothing_to_do(task):
            return
        prepared, reason = await _prepare_scheduled_run(task, condition_checked=True)
    else:
        prepared, reason = await _prepare_scheduled_run(task)
    if prepared is None:
        return
    task = prepared
    if reason is not None:
        await _auto_pause(task, reason=reason)
        return

    # Slot identity includes run bookkeeping so a failed fire does not block
    # the next attempt that still shares ``next_run_at`` (tests / busy skip).
    # Mid-flight crash recovery still sees the same key because
    # consecutive_failures / run_count / last_run_at are unchanged until
    # bookkeeping completes.
    scheduled_for = (
        f"{task.next_run_at or utc_now_iso()}"
        f"#{int(task.consecutive_failures or 0)}"
        f":{int(task.run_count or 0)}"
        f":{task.last_run_at or ''}"
    )

    from app.agentive.services import routine_tasks as routine_svc
    from app.agentive.services import work_worker
    from app.agentive.services.routine_mandate import routine_mandate_fingerprint
    from app.schemas.agentive.work import WorkError

    try:
        work = await routine_svc.enqueue_routine_turn_work(
            routine_id=task.id,
            principal_id=task.user_id,
            workspace_id=task.workspace_id or "",
            scheduled_for=scheduled_for,
            thread_id=task.thread_id or "",
            app_id=getattr(task, "app_id", "") or "",
            expected_condition_mandate=(
                routine_mandate_fingerprint(task) if task.run_if_tool else None
            ),
        )
        done = await work_worker.process_one_due_item(
            worker_id=f"routine-scheduler:{task.id}",
            work_item_id=work.work_item_id,
            lease_seconds=120,
        )
    except _TurnBusy as busy:
        await _record_skipped_run(task, reason=busy.reason)
        return
    except WorkError as exc:
        if exc.code == "work.lease_lost":
            await _record_skipped_run(task, reason="work_lease_lost")
            return
        success, error_reason = False, exc.message
        done = None
    else:
        if done is None:
            success, error_reason = False, "work item not claimed"
        elif done.status == "succeeded":
            success, error_reason = True, None
        elif done.status == "retry_wait":
            fail_code = (done.failure or {}).get("code") or ""
            if fail_code in {"work.turn_busy", "work.lease_lost"}:
                await _record_skipped_run(
                    task,
                    reason=(done.failure or {}).get("message") or fail_code,
                )
                return
            success = False
            error_reason = (done.failure or {}).get("message") or "retry_wait"
        else:
            success = False
            error_reason = (done.failure or {}).get("message") or done.status

    from app.agentive.services.routine_state import locked_routine

    if not success:
        await _record_failed_run(task, reason=error_reason or "Agent turn failed")
        return
    async with locked_routine(task.id) as current:
        if current is None or current.status != "active":
            return
        task = current
        task.last_run_at = utc_now_iso()
        task.last_run_status = "success"
        task.last_run_error = None
        task.consecutive_failures = 0
        # Run-count dimension: only a SUCCESSFUL run consumes the budget —
        # a failed attempt didn't do the work the user asked for N of.
        just_completed = False
        if task.max_runs is not None:
            task.run_count += 1
            if task.run_count >= task.max_runs:
                task.status = "completed"
                just_completed = True
        await task.save()
    logger.info(
        "routine_task_scheduler: run succeeded for %s (run_count=%s/%s)",
        task.id,
        task.run_count,
        task.max_runs if task.max_runs is not None else "∞",
    )
    await _emit_run_event(
        task, action="routine_task.run_completed", details={"status": "success"}
    )
    if just_completed:
        await _emit_run_event(
            task,
            action="routine_task.completed",
            details={"run_count": task.run_count, "max_runs": task.max_runs},
        )
        logger.info(
            "routine_task_scheduler: %s reached max_runs=%s — marked completed",
            task.id,
            task.max_runs,
        )


# ---------------------------------------------------------------------------
# Dispatch bookkeeping — in-flight set + global slot bound + per-user serial
# ---------------------------------------------------------------------------

_in_flight: Set[asyncio.Task] = set()
_run_slots: Optional[asyncio.Semaphore] = None
_run_slots_loop: Optional[asyncio.AbstractEventLoop] = None


def _get_run_slots() -> asyncio.Semaphore:
    """Lazily build the parallel-run semaphore, rebinding if the loop changed."""
    global _run_slots, _run_slots_loop
    loop = asyncio.get_running_loop()
    if _run_slots is None or _run_slots_loop is not loop:
        _run_slots = asyncio.Semaphore(_max_parallel_runs())
        _run_slots_loop = loop
    return _run_slots


def in_flight_count() -> int:
    """Number of dispatched run batches still executing (tests / diagnostics)."""
    return len(_in_flight)


async def _run_user_batch(user_id: str, task_ids: List[str]) -> None:
    """Run one user's due routines one after another, each under a global slot.

    Serializing per user keeps N due routines from racing each other into
    ``acquire_turn``'s per-user concurrent-turn cap; the semaphore bounds
    total parallel LLM streams across users.
    """
    for task_id in task_ids:
        async with _get_run_slots():
            await _run_one(task_id)


def _dispatch_batch(user_id: str, task_ids: List[str]) -> asyncio.Task:
    """Fire-and-forget with a held reference so the Task is never GC'd
    mid-run and its outcome is always observed (see ``_run_one``)."""
    task = asyncio.create_task(
        _run_user_batch(user_id, task_ids),
        name=f"routine_task_batch_{user_id}",
    )
    _in_flight.add(task)
    task.add_done_callback(_in_flight.discard)
    return task


async def _reconcile_observation(
    task: RoutineTask, *, now_iso: str
) -> tuple[bool, str]:
    """Keep a due slot discoverable until its durable work reaches a terminal state."""
    from app.agentive.services.routine_mandate import routine_mandate_fingerprint
    from app.agentive.services.routine_tasks import (
        compute_next_run_at,
        enqueue_routine_turn_work,
    )
    from app.agentive.services.work_items import _current_work_item
    from app.schemas.agentive.work import TERMINAL_WORK_STATUSES, WorkError

    assert task.next_run_at is not None
    work = None
    if task.watch_pending_work_id:
        work = await _current_work_item(task.watch_pending_work_id)
        if (
            work is None
            or work.kind != "routine_turn"
            or work.origin != "scheduler"
            or work.principal_id != task.user_id
            or work.workspace_id != task.workspace_id
            or work.thread_id != task.thread_id
            or work.input_payload.get("routine_id") != task.id
            or work.input_payload.get("task_watch_slot") != "v1"
        ):
            raise WorkError(
                "work.policy_denied", "Task watch work binding is unavailable"
            )
        scheduled_for = work.input_payload.get("scheduled_for")
        mandate = work.input_payload.get("routine_mandate_fingerprint")
        if scheduled_for != task.next_run_at or mandate != routine_mandate_fingerprint(
            task
        ):
            work = None  # The edited schedule supersedes the old fire.

    async def enqueue_current_slot() -> None:
        assert task.next_run_at is not None
        work = await enqueue_routine_turn_work(
            routine_id=task.id,
            principal_id=task.user_id,
            workspace_id=task.workspace_id,
            thread_id=task.thread_id,
            scheduled_for=task.next_run_at,
            task_watch_slot=True,
        )
        task.watch_pending_work_id = work.id
        await task.save()

    if work is None:
        await enqueue_current_slot()
        return True, ""
    if work.status not in TERMINAL_WORK_STATUSES:
        return False, ""

    # Use completion time so a later sweep can admit an already-due slot.
    # At most one missed observation is admitted; it reads current evidence.
    completed_at = max(task.next_run_at, min(work.updated_at or now_iso, now_iso))
    task.watch_pending_work_id = ""
    task.snoozed_until = None
    task.last_run_at = completed_at
    task.updated_at = now_iso
    deferred = work.status == "succeeded" and bool(task.watch_delivery_after)
    task.last_run_status = (
        "skipped"
        if deferred
        else ("success" if work.status == "succeeded" else "error")
    )
    task.last_run_error = None
    if work.status == "succeeded":
        task.consecutive_failures = 0
        if not deferred and task.max_runs is not None:
            task.run_count += 1
            if task.run_count >= task.max_runs:
                task.status = "completed"
    else:
        task.consecutive_failures += 1
        task.last_run_error = (work.failure or {}).get("message") or work.status
        if task.consecutive_failures >= _MAX_CONSECUTIVE_FAILURES:
            task.status = "paused"

    if task.status != "active":
        task.next_run_at = None
    elif task.cron.strip():
        task.next_run_at = compute_next_run_at(
            task.cron, task.timezone, base_iso=completed_at
        )
    elif work.status != "succeeded":
        task.next_run_at = (
            utc_now() + timedelta(seconds=_SKIP_RETRY_SECONDS)
        ).isoformat()
    else:
        task.next_run_at = None
    if deferred and task.status == "active" and task.watch_delivery_after:
        if not task.next_run_at or task.watch_delivery_after < task.next_run_at:
            task.next_run_at = task.watch_delivery_after
    await task.save()
    if task.status == "active" and task.next_run_at and task.next_run_at <= now_iso:
        await enqueue_current_slot()
        return True, task.status
    return False, task.status


async def run_scheduler_pass() -> int:
    """One sweep over due, active ``RoutineTask`` rows. Returns count dispatched.

    Task watches hand off through the durable work queue and advance only
    after settlement. Other routines dispatch in per-owner serial batches.
    """
    now_iso = utc_now_iso()
    try:
        candidates = await RoutineTask.find(
            {"status": "active", "next_run_at": {"$lte": now_iso}}
        )
    except Exception:  # noqa: BLE001
        logger.warning(
            "run_scheduler_pass: failed to query due routines", exc_info=True
        )
        return 0

    dispatched = 0
    by_user: Dict[str, List[str]] = {}
    for task in candidates:
        watch_status = ""
        try:
            from app.agentive.services.routine_state import locked_routine
            from app.agentive.services.routine_tasks import compute_next_run_at

            async with locked_routine(
                task.id,
                principal_id=(
                    task.user_id
                    if task.delivery_mode in DURABLE_OBSERVATION_MODES
                    else None
                ),
            ) as current:
                if (
                    current is None
                    or current.status != "active"
                    or not current.next_run_at
                    or current.next_run_at > now_iso
                ):
                    continue
                task = current
                if task.delivery_mode in DURABLE_OBSERVATION_MODES:
                    queued, watch_status = await _reconcile_observation(
                        task, now_iso=now_iso
                    )
                    dispatched += int(queued)
                elif (task.cron or "").strip():
                    # Recurring: advance next_run_at BEFORE dispatch so a slow
                    # run cannot be double-picked on the next tick.
                    task.next_run_at = compute_next_run_at(
                        task.cron, task.timezone, base_iso=now_iso
                    )
                else:
                    # One-shot (empty cron): clear next_run_at so this pass cannot
                    # re-pick mid-flight. Failure / skip paths may re-arm a retry.
                    task.next_run_at = None
                if task.delivery_mode not in DURABLE_OBSERVATION_MODES:
                    await task.save()
        except Exception:  # noqa: BLE001
            logger.warning(
                "run_scheduler_pass: failed to recompute next_run_at for %s",
                task.id,
                exc_info=True,
            )
            continue
        if task.delivery_mode in DURABLE_OBSERVATION_MODES:
            if watch_status:
                action = (
                    "routine_task.auto_paused"
                    if watch_status == "paused"
                    else "routine_task.run_completed"
                )
                await _emit_run_event(
                    task, action=action, details={"status": task.last_run_status}
                )
                if watch_status == "paused":
                    await _notify_auto_paused(
                        task, reason=task.last_run_error or "Task watch failed"
                    )
                elif watch_status == "completed":
                    await _emit_run_event(
                        task,
                        action="routine_task.completed",
                        details={
                            "run_count": task.run_count,
                            "max_runs": task.max_runs,
                        },
                    )
            continue
        by_user.setdefault(task.user_id or "", []).append(task.id)
        dispatched += 1
    for user_id, task_ids in by_user.items():
        _dispatch_batch(user_id, task_ids)
    return dispatched


async def _scheduler_loop() -> None:
    interval = _interval_seconds()
    assessment_cursor = None
    logger.info("routine_task_scheduler: starting with interval=%ds", interval)
    try:
        while True:
            try:
                n = await run_scheduler_pass()
                if n > 0:
                    logger.info(
                        "routine_task_scheduler: pass dispatched %d routine(s)", n
                    )
            except Exception:  # noqa: BLE001 — never let the loop die
                logger.warning("routine_task_scheduler: pass raised", exc_info=True)
            try:
                from app.agentive.services.assessment_schedule_clock import (
                    run_assessment_clock_pass,
                )

                _, assessment_cursor = await run_assessment_clock_pass(
                    after=assessment_cursor
                )
            except Exception:
                logger.warning("Core assessment clock pass unavailable", exc_info=True)
                assessment_cursor = None
            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        logger.info("routine_task_scheduler: cancelled — shutting down")
        raise


_scheduler_task: Optional[asyncio.Task] = None


def start_scheduler() -> Optional[asyncio.Task]:
    """Start the scheduler background task. Idempotent — second call is no-op.

    Wired from ``app.main`` startup. Returns the Task handle so the lifespan
    can cancel it on shutdown.
    """
    global _scheduler_task
    if _scheduler_task is not None and not _scheduler_task.done():
        return _scheduler_task
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        return None
    if not loop.is_running():
        return None
    _scheduler_task = loop.create_task(_scheduler_loop(), name="routine_task_scheduler")
    return _scheduler_task


async def stop_scheduler() -> None:
    """Cancel + await the scheduler task. Idempotent."""
    global _scheduler_task
    if _scheduler_task is None:
        return
    if _scheduler_task.done():
        _scheduler_task = None
        return
    _scheduler_task.cancel()
    try:
        await _scheduler_task
    except (asyncio.CancelledError, Exception):
        pass
    _scheduler_task = None


def is_running() -> bool:
    """Backs ``app.services.scheduler.scheduler_available()``."""
    return _scheduler_task is not None and not _scheduler_task.done()
