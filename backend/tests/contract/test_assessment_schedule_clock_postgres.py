"""Qualify one durably admitted occurrence, separately from worker recovery."""

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.agentive.api.staging import (
    bless_token_endpoint,
    cancel_assessment_schedule_endpoint,
    propose_assessment_activation_endpoint,
)
from app.agentive.services import assessment_schedule_clock as clock
from app.agentive.services import work_items, work_worker
from app.agentive.work_models import WorkItem
from tests.contract.test_assessment_schedule_review_postgres import (
    _authenticated_request,
    _review_one_schedule,
)
from tests.contract.test_entry_revision_check_postgres import _child_worker

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate opt-in and synthetic staging key to the test system."""
    monkeypatch.setenv("INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK", "1")
    monkeypatch.setenv("INTEGRAL_INTERNAL_ASSESSMENT_CLOCK", "1")
    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", "22" * 32)


async def _approve_clock(auth: Any, ws: Any, review_id: str) -> None:
    pending = await propose_assessment_activation_endpoint(
        _authenticated_request(auth, ws, {}), review_id=review_id
    )
    result = await bless_token_endpoint(
        _authenticated_request(auth, ws, {}), token=pending["staged_change"]["token"]
    )
    assert result["consumed"] is True, result


async def _clock_process(now: datetime, *, interrupted: bool) -> int:
    script = """
import asyncio, os, sys
from datetime import datetime
from jvspatial.core.context import GraphContext, set_default_context
from jvspatial.db.factory import create_database
from app.agentive.services import assessment_schedule_clock as clock

async def main():
    db = create_database(db_type="postgres")
    set_default_context(GraphContext(database=db))
    now = datetime.fromisoformat(sys.argv[1])
    interrupted = sys.argv[2] == "true"
    try:
        if interrupted:
            prior = clock._set_clock
            async def interrupt_before_commit(*args, **kwargs):
                await prior(*args, **kwargs)
                if kwargs.get("clock_pending_work_id"):
                    os._exit(78)
            clock._set_clock = interrupt_before_commit
        count, _ = await clock.run_assessment_clock_pass(now=now)
        print(f'__COUNT__{count}')
        assert not interrupted, "Should have interrupted before transaction commit"
    finally:
        await db.close()

asyncio.run(main())
"""
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        script,
        now.isoformat(),
        "true" if interrupted else "false",
        env={**os.environ, "EMBEDDING_STORE_DRIVER": "null"},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(child.communicate(), timeout=45)
    except BaseException:
        if child.returncode is None:
            child.kill()
        await child.wait()
        raise
    assert child.returncode == (78 if interrupted else 0), (out, err)
    if interrupted:
        return 0
    return int(
        next(
            line.removeprefix("__COUNT__")
            for line in out.decode().splitlines()
            if line.startswith("__COUNT__")
        )
    )


@pytest.mark.parametrize(
    ("domain", "recurring"), [("inventory", True), ("education", False)]
)
async def test_process_loss_restarts_admission_then_worker(
    postgres_raw_db: Any, domain: str, recurring: bool
) -> None:
    """A missed recurrence coalesces; a due one-shot retains its exact slot."""
    auth, ws, review_id = await _review_one_schedule(domain, recurring)
    original = (await postgres_raw_db.get("object", review_id))["context"]
    first_due = datetime.fromisoformat(original["revision"]["first_due_at"])
    tick = first_due + timedelta(hours=3, minutes=12) if recurring else first_due
    assert await clock.run_assessment_clock_pass(now=tick) == (0, None)
    await _approve_clock(auth, ws, review_id)
    await _clock_process(tick, interrupted=True)
    after_crash = (await postgres_raw_db.get("object", review_id))["context"]
    assert not after_crash.get("clock_pending_work_id")
    assert not after_crash.get("clock_next_due_at")
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []

    concurrent = await asyncio.gather(
        _clock_process(tick, interrupted=False), _clock_process(tick, interrupted=False)
    )
    assert sorted(concurrent) == [0, 1]
    record = (await postgres_raw_db.get("object", review_id))["context"]
    work_id = record["clock_pending_work_id"]
    (queued,) = await WorkItem.find({"kind": "entry_revision_check"})
    assert queued.work_item_id == work_id
    expected_due = first_due + timedelta(hours=3) if recurring else first_due
    assert datetime.fromisoformat(queued.input_payload["clock"]["due"]) == expected_due
    expected_next = (first_due + timedelta(hours=4)).isoformat() if recurring else ""
    assert record["clock_next_due_at"] == expected_next
    assert await clock.run_assessment_clock_pass(now=tick) == (0, None)
    if recurring:
        # The next occurrence becomes due while the first WorkItem is queued.
        # Do not create a second running or pending occurrence.
        assert await clock.run_assessment_clock_pass(now=tick + timedelta(hours=1)) == (
            0,
            None,
        )

    await _child_worker(work_id, "crash")
    await postgres_raw_db.find_one_and_update(
        "object",
        {"id": queued.id},
        {
            "$set": {
                "context.lease_expires_at": (
                    datetime.now(timezone.utc) - timedelta(seconds=1)
                ).isoformat()
            }
        },
    )
    await _child_worker(work_id, "restart", clock_now=tick)
    result = (await postgres_raw_db.get("object", queued.id))["context"]
    assert result["status"] == "succeeded"
    assert result["assessment_changed"] is False
    assert result["lease_fence"] == 2
    assert await clock.run_assessment_clock_pass(now=tick) == (0, None)
    assert len(await WorkItem.find({"kind": "entry_revision_check"})) == 1


@pytest.mark.parametrize("change", ["cancel", "revision", "membership", "package"])
async def test_pending_lease_cannot_commit_after_authority_changes(
    postgres_raw_db: Any, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    """The worker rechecks the exact review after leasing, before settlement."""
    auth, ws, review_id = await _review_one_schedule("inventory")
    await _approve_clock(auth, ws, review_id)
    row = await postgres_raw_db.get("object", review_id)
    due = datetime.fromisoformat(row["context"]["revision"]["first_due_at"])
    assert await clock.run_assessment_clock_pass(now=due) == (1, None)
    (queued,) = await WorkItem.find({"kind": "entry_revision_check"})
    claimed = await work_items.claim_due_candidate(
        worker_id="pending", work_item_id=queued.work_item_id
    )
    assert claimed is not None
    if change == "cancel":
        await cancel_assessment_schedule_endpoint(
            _authenticated_request(auth, ws, {}), review_id=review_id
        )
    elif change == "revision":
        await postgres_raw_db.find_one_and_update(
            "object",
            {"id": review_id},
            {"$set": {"context.revision.slot_ttl_seconds": 7200}},
        )
    elif change == "package":
        await postgres_raw_db.find_one_and_update(
            "node",
            {"id": queued.app_id},
            {"$set": {"context.installed_artifact_fingerprint": "new-package"}},
        )
        monkeypatch.setattr(clock, "_utc_now", lambda: due)
    else:
        from tests.contract.test_release_admission_postgres import remove_membership

        await remove_membership(auth, ws)
    denied = await work_worker.execute_claimed_work(
        claimed, worker_id="pending", lease_seconds=120
    )
    assert denied.status == "failed"
    assert denied.failure["code"] == "work.assessment_denied"
    assert denied.assessment_changed is None


async def test_unarmed_future_and_expired_slot_do_not_run(
    postgres_raw_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The deployment flag is separate and lateness cannot revive a one-shot."""
    auth, ws, review_id = await _review_one_schedule("education")
    await _approve_clock(auth, ws, review_id)
    row = await postgres_raw_db.get("object", review_id)
    due = datetime.fromisoformat(row["context"]["revision"]["first_due_at"])
    with monkeypatch.context() as ctx:
        ctx.delenv("INTEGRAL_INTERNAL_ASSESSMENT_CLOCK", raising=False)
        assert await clock.run_assessment_clock_pass(now=due) == (0, None)
    assert await clock.run_assessment_clock_pass(now=due - timedelta(minutes=1)) == (
        0,
        None,
    )
    assert await clock.run_assessment_clock_pass(now=due + timedelta(hours=1)) == (
        0,
        None,
    )
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []
    row = await postgres_raw_db.get("object", review_id)
    assert row["context"]["clock_terminal"] == "expired"


async def test_new_clock_and_ordinary_routine_sweep_are_isolated(
    postgres_raw_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The actual legacy scheduler keeps its established dispatch contract."""
    from app.services import routine_task_scheduler as legacy_scheduler
    from tests.contract.test_staging_routine_commands_postgres import routine_proposal

    auth, ws, review_id = await _review_one_schedule("education")
    await _approve_clock(auth, ws, review_id)
    snapshot = (await postgres_raw_db.get("object", review_id))["context"]
    tick = datetime.fromisoformat(snapshot["revision"]["first_due_at"])
    _, _, ordinary, _ = await routine_proposal("routine_task_update")
    await postgres_raw_db.find_one_and_update(
        "node", {"id": ordinary.id}, {"$set": {"context.next_run_at": tick.isoformat()}}
    )
    assert await clock.run_assessment_clock_pass(now=tick) == (1, None)
    same_cursor = (await postgres_raw_db.get("node", ordinary.id))["context"]
    assert same_cursor["next_run_at"] == tick.isoformat()

    dispatches: list[tuple[str, list[str]]] = []

    def capture_dispatch(owner: str, ids: list[str]) -> None:
        dispatches.append((owner, ids))

    monkeypatch.setattr(legacy_scheduler, "_dispatch_batch", capture_dispatch)
    monkeypatch.setattr(legacy_scheduler, "utc_now_iso", lambda: tick.isoformat())
    assert await legacy_scheduler.run_scheduler_pass() == 1
    assert dispatches == [(ordinary.user_id, [ordinary.id])]
    assert len(await WorkItem.find({"kind": "entry_revision_check"})) == 1
    row = await postgres_raw_db.get("node", ordinary.id)
    assert row["context"]["next_run_at"] > tick.isoformat()


async def test_receipt_binding_must_match_current_activation(
    postgres_raw_db: Any,
) -> None:
    """A status or copied receipt ID alone never proves activation."""
    auth, ws, review_id = await _review_one_schedule("education")
    _, _, foreign_review_id = await _review_one_schedule("inventory")
    await _approve_clock(auth, ws, review_id)
    row = (await postgres_raw_db.get("object", review_id))["context"]
    foreign_row = (await postgres_raw_db.get("object", foreign_review_id))["context"]
    await postgres_raw_db.find_one_and_update(
        "object",
        {"id": review_id},
        {"$set": {"context.activation_receipt_id": foreign_row["approval_receipt_id"]}},
    )
    due = datetime.fromisoformat(row["revision"]["first_due_at"])
    assert await clock.run_assessment_clock_pass(now=due) == (0, None)
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []
