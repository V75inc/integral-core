"""Exercise opt-in assessment admission, restart and package/scope rechecks."""

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any

from jvspatial.api.auth.models import User as AuthUser

import pytest

from app.agentive.services import entry_revision_check as assessment
from app.agentive.services import staging_apply, work_worker
from app.agentive.services.work_visibility import get_visible_work_item
from app.agentive.work_models import WorkItem
from app.models.nodes import App, ApplicationDefinition, Entry, Workspace
from app.schemas.agentive.entry_revision_check import AssessmentInput, EntryBaseline
from app.schemas.agentive.work import WorkError
from tests.contract.test_staging_command_apply_postgres import proposal

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def staging_credential_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use a disposable synthetic staging key, never installation credentials."""
    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", "22" * 32)


async def _fixture_app(name: str) -> tuple[AuthUser, Workspace, App, Entry]:
    auth, workspace, track, staged = await proposal(
        source_operational_model_slug=f"fictional-{name}"
    )
    result = await staging_apply.bless_and_execute(user_id=auth.id, token=staged.token)
    assert result["consumed"] is True, result
    (entry,) = await Entry.find({"track_id": track.id})
    (app,) = await App.find({"workspace_id": workspace.id})
    app.installed_artifact_fingerprint = f"artifact-{name}"
    definition = await ApplicationDefinition.create(
        app_id=app.id, workspace_id=workspace.id, status="active"
    )
    app.active_definition_id = definition.id
    await app.save()
    return auth, workspace, app, entry


def _admission_args(
    auth: AuthUser, ws: Workspace, app: App, entry: Entry
) -> dict[str, Any]:
    return {
        "principal_id": auth.id,
        "workspace_id": ws.id,
        "app_id": app.id,
        "request_id": f"reviewed-check:{app.id}",
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "spec": AssessmentInput(
            artifact=app.installed_artifact_fingerprint,
            entries=[
                EntryBaseline(entry_id=entry.id, record_revision=entry.record_revision)
            ],
        ),
    }


async def _child_worker(
    work_id: str, mode: str, *, clock_now: datetime | None = None
) -> None:
    script = """
import asyncio, sys
from jvspatial.core.context import GraphContext, set_default_context
from jvspatial.db.factory import create_database
from app.agentive.services import work_recovery, work_worker

async def main():
    db = create_database(db_type="postgres")
    set_default_context(GraphContext(database=db))
    work_id, mode, clock_now = sys.argv[1:]
    if clock_now:
        from datetime import datetime
        from app.agentive.services import assessment_schedule_clock
        assessment_schedule_clock._utc_now = lambda: datetime.fromisoformat(clock_now)
    try:
        if mode in {"crash", "crash_before_commit"}:
            if mode == "crash":
                work_worker._CRASH_POINT = "after_claim"
            else:
                from app.agentive.services import work_items
                original = work_items.transition_leased
                async def crash_after_receipt(*args, **kwargs):
                    result = await original(*args, **kwargs)
                    if kwargs.get("fields", {}).get("assessment_changed") is not None:
                        import os
                        os._exit(77)
                    return result
                work_items.transition_leased = crash_after_receipt
            await work_worker.process_one_due_item(
                worker_id="interrupted-check", work_item_id=work_id, lease_seconds=3
            )
            raise AssertionError("Worker did not reach persisted claim")
        report = await work_recovery.run_recovery_pass(reclaim_worker_id="new-check")
        assert report.reclaimed == 1, report
        row = await db.get('object', 'o.WorkItem.' + work_id)
        assert row['context']['status'] == 'succeeded', {
            k: row['context'].get(k)
            for k in ('status', 'failure', 'attempt', 'lease_fence')
        }
    finally:
        await db.close()

asyncio.run(main())
"""
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        script,
        work_id,
        mode,
        clock_now.isoformat() if clock_now else "",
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
    assert child.returncode == (
        77 if mode in {"crash", "crash_before_commit"} else 0
    ), (out, err)


@pytest.mark.parametrize(
    ("domain", "crash"), [("inventory", "crash"), ("education", "crash_before_commit")]
)
async def test_core_assessment_restart(
    postgres_raw_db: Any, monkeypatch: pytest.MonkeyPatch, domain: str, crash: str
) -> None:
    """Recover after claim or after transaction writes without applying twice."""
    monkeypatch.setenv("INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK", "1")
    auth, ws, app, entry = await _fixture_app(domain)
    args = _admission_args(auth, ws, app, entry)
    work = await assessment.enqueue_entry_revision_check(**args)
    assert (await assessment.enqueue_entry_revision_check(**args)).id == work.id
    changed = domain == "education"
    if changed:
        await postgres_raw_db.find_one_and_update(
            "node",
            {"id": entry.id},
            {"$set": {"context.record_revision": entry.record_revision + 1}},
        )
    await _child_worker(work.work_item_id, crash)
    running = await WorkItem.get(work.id)
    assert running.status == "running"
    assert running.assessment_changed is None
    assert running.lease_fence == 1
    # Advance test storage's observed lease expiry without a real-time sleep.
    expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    await postgres_raw_db.find_one_and_update(
        "object", {"id": work.id}, {"$set": {"context.lease_expires_at": expired}}
    )
    await _child_worker(work.work_item_id, "restart")
    receipt = (await postgres_raw_db.get("object", work.id))["context"]
    assert receipt["status"] == "succeeded"
    assert receipt["assessment_changed"] is changed
    assert receipt["lease_fence"] > running.lease_fence
    public_status = await get_visible_work_item(
        work_item_id=work.work_item_id, principal_id=auth.id
    )
    assert entry.id not in public_status.model_dump_json()
    assert "assessment_changed" not in public_status.model_dump()
    assert (await assessment.enqueue_entry_revision_check(**args)).id == work.id
    with pytest.raises(WorkError, match="idempotency"):
        await assessment.enqueue_entry_revision_check(
            **{**args, "expires_at": args["expires_at"] + timedelta(seconds=1)}
        )
    assert (
        await work_worker.process_one_due_item(
            worker_id="duplicate-check", work_item_id=work.work_item_id
        )
        is None
    )


async def test_core_assessment_rejects_cross_scope_and_package_change(
    postgres_raw_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Block a foreign subject or a replaced package without a result."""
    a = await _fixture_app("inventory")
    b = await _fixture_app("education")
    args = _admission_args(*a)
    monkeypatch.delenv("INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK", raising=False)
    with pytest.raises(WorkError, match="disabled"):
        await assessment.enqueue_entry_revision_check(**args)
    monkeypatch.setenv("INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK", "1")
    foreign = _admission_args(*a[:3], b[-1])
    with pytest.raises(WorkError, match="source unavailable"):
        await assessment.enqueue_entry_revision_check(**foreign)
    work = await assessment.enqueue_entry_revision_check(**args)
    a[2].installed_artifact_fingerprint = "replacement"
    await a[2].save()
    failed = await work_worker.process_one_due_item(
        worker_id="package-check", work_item_id=work.work_item_id
    )
    assert failed.status == "failed"
    assert failed.assessment_changed is None
    assert failed.failure["code"] == "work.assessment_denied"


async def test_core_assessment_rechecks_membership(
    postgres_raw_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deny a queued assessment when its actor loses workspace membership."""
    from tests.contract.test_release_admission_postgres import remove_membership

    monkeypatch.setenv("INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK", "1")
    fixtures = await _fixture_app("publications")
    args = _admission_args(*fixtures)
    work = await assessment.enqueue_entry_revision_check(**args)
    await remove_membership(*fixtures[:2])
    failed = await work_worker.process_one_due_item(
        worker_id="revocation-check", work_item_id=work.work_item_id
    )
    assert failed.status == "failed"
    assert failed.assessment_changed is None
    assert failed.failure["code"] == "work.assessment_denied"
