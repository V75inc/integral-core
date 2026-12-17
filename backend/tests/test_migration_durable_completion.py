"""Ordinary migration lifecycle failures must not look complete."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api.errors import ServiceUnavailableError
from app.models.edges import CONTAINS
from app.models.nodes import Entry, EntryType, OperationalModel, Track
from app.schemas.agentive.work import WorkError
from app.services.migrations import rollup_cp_status
from app.services.migrations.rollup import MigrationStatePersistenceError
from app.services.migrations.runner import (
    _manifest_fingerprint,
    execute_migration_work_item,
    migration_status_snapshot,
    reconcile_orphaned_migrations,
    run_migration_async,
)

RENAME = {
    "migrations": [
        {
            "ops": [
                {
                    "op": "rename_field",
                    "entry_type": "project",
                    "from": "old_name",
                    "to": "new_name",
                }
            ]
        }
    ]
}


def model():
    cp = MagicMock()
    cp.id = "cp-example"
    cp.scope = "app"
    cp.migration_status = "queued"
    cp.manifest = RENAME
    cp.save = AsyncMock()
    return cp


def entry(entry_id="entry-example"):
    e = MagicMock()
    e.id = entry_id
    e.track_id = "track-example"
    e.migration_status = "complete"
    e.migration_error = None
    e.save = AsyncMock()
    return e


def track(track_id, entries):
    t = MagicMock()
    t.id = track_id
    t.nodes = AsyncMock(return_value=entries)
    return t


@pytest.mark.asyncio
async def test_incomplete_preparation_does_not_execute_other_tracks():
    cp = model()
    e = entry()
    good = track("track-example", [e])
    unavailable = track("track-unavailable", [])
    unavailable.nodes.side_effect = OSError("database temporarily unavailable")
    handler = AsyncMock()
    with (
        patch(
            "app.services.migrations.runner._affected_tracks",
            new=AsyncMock(return_value=[good, unavailable]),
        ),
        patch.dict(
            "app.services.migrations.runner._OP_HANDLERS", {"rename_field": handler}
        ),
        patch(
            "app.services.migrations.runner.emit_change_event", new=AsyncMock()
        ) as audit,
    ):
        result = await run_migration_async(
            published_cp=cp, compiled_manifest=RENAME, await_runner=True
        )
    assert result["status"] == cp.migration_status == "failed"
    assert result["affected_entry_count"] is None
    handler.assert_not_awaited()
    e.save.assert_not_awaited()
    assert audit.await_args.kwargs["details"]["state"] == "failed"


@pytest.mark.asyncio
async def test_progress_read_reports_unavailable_instead_of_partial_counts():
    cp = model()
    unavailable = track("track-unavailable", [])
    unavailable.nodes.side_effect = OSError("database temporarily unavailable")
    with patch(
        "app.services.migrations.runner._affected_tracks",
        new=AsyncMock(return_value=[unavailable]),
    ):
        with pytest.raises(ServiceUnavailableError):
            await migration_status_snapshot(cp)


@pytest.mark.asyncio
@pytest.mark.parametrize("failed_save", ["pending", "running", "complete"])
async def test_entry_status_write_failure_blocks_success(failed_save):
    cp = model()
    e = entry()
    t = track("track-example", [e])
    handler = AsyncMock()

    async def save():
        if e.migration_status == failed_save:
            raise OSError("ordinary storage write failed")

    e.save.side_effect = save
    with (
        patch(
            "app.services.migrations.runner._affected_tracks",
            new=AsyncMock(return_value=[t]),
        ),
        patch.dict(
            "app.services.migrations.runner._OP_HANDLERS", {"rename_field": handler}
        ),
        patch(
            "app.services.migrations.runner.emit_change_event", new=AsyncMock()
        ) as audit,
    ):
        result = await run_migration_async(
            published_cp=cp, compiled_manifest=RENAME, await_runner=True
        )
    assert result["status"] == cp.migration_status == "failed"
    assert audit.await_args.kwargs["details"]["state"] == "failed"
    if failed_save != "complete":
        handler.assert_not_awaited()
    else:
        handler.assert_awaited_once()
        # A failed completion write must not synthesize a completed flag.
        assert e.migration_status != "complete"


@pytest.mark.asyncio
async def test_profile_rollup_cannot_report_unacknowledged_completion():
    cp = model()
    cp.migration_status = "in_progress"
    cp.save.side_effect = OSError("profile storage unavailable")
    with pytest.raises(MigrationStatePersistenceError):
        await rollup_cp_status(published_cp=cp, affected_entries=[entry()])
    assert cp.migration_status == "in_progress"


@pytest.mark.asyncio
async def test_worker_profile_save_failure_requests_bounded_recovery():
    cp = model()
    e = entry()
    t = track("track-example", [e])

    async def profile_save():
        if cp.migration_status == "complete":
            raise OSError("profile storage temporarily unavailable")

    cp.save.side_effect = profile_save
    with (
        patch(
            "app.services.migrations.runner._affected_tracks",
            new=AsyncMock(return_value=[t]),
        ),
        patch.dict(
            "app.services.migrations.runner._OP_HANDLERS", {"rename_field": AsyncMock()}
        ),
        patch(
            "app.services.migrations.runner.emit_change_event", new=AsyncMock()
        ) as audit,
    ):
        with pytest.raises(WorkError) as exc:
            await execute_migration_work_item(
                published_cp=cp,
                expected_manifest_fingerprint=_manifest_fingerprint(RENAME),
            )
    assert exc.value.code == "work.transient_migration_state"
    assert cp.migration_status == "in_progress"
    audit.assert_not_awaited()


@pytest.mark.asyncio
async def test_final_reload_retains_migrated_data_in_fresh_row():
    """Actually run the declarative handler against a persisted project."""
    cp = await OperationalModel.create(name="Project schema", scope="track")
    t = await Track.create(name="Projects", attached_operational_model_id=cp.id)
    et = await EntryType.create(name="Project")
    e = await Entry.create(
        title="Migration fixture",
        track_id=t.id,
        type_id=et.id,
        custom_fields={"old_name": "Original value", "unrelated": "Keep me"},
    )
    await t.connect(e, edge=CONTAINS)

    result = await run_migration_async(
        published_cp=cp, compiled_manifest=RENAME, await_runner=True
    )

    current = await Entry.find_one({"id": e.id})
    persisted_cp = await OperationalModel.find_one({"id": cp.id})
    assert result["status"] == "complete"
    assert current is not None and current.id == e.id
    assert current.custom_fields == {
        "new_name": "Original value",
        "unrelated": "Keep me",
    }
    assert current.migration_status == "complete"
    assert persisted_cp is not None and persisted_cp.migration_status == "complete"


@pytest.mark.asyncio
async def test_manual_review_operation_is_not_reported_complete():
    cp = model()
    t = track("track-example", [])
    manifest = {
        "migrations": [
            {
                "ops": [
                    {
                        "op": "move_field",
                        "from_entry_type": "project",
                        "to_entry_type": "portfolio",
                        "field": "description",
                    }
                ]
            }
        ]
    }
    with (
        patch(
            "app.services.migrations.runner._affected_tracks",
            new=AsyncMock(return_value=[t]),
        ),
        patch(
            "app.services.migrations.runner.emit_change_event", new=AsyncMock()
        ) as audit,
    ):
        result = await run_migration_async(
            published_cp=cp, compiled_manifest=manifest, await_runner=True
        )
    assert result["status"] == cp.migration_status == "failed"
    assert audit.await_args.kwargs["details"]["failed_track_count"] == 1


@pytest.mark.asyncio
async def test_recovery_marks_abandoned_empty_migration_failed():
    cp = model()
    cp.migration_status = "in_progress"
    t = track("track-example", [])
    with (
        patch("app.agentive.work_models.WorkItem.find", new=AsyncMock(return_value=[])),
        patch(
            "app.services.migrations.runner.OperationalModel.find",
            new=AsyncMock(return_value=[cp]),
        ),
        patch(
            "app.services.migrations.runner._affected_tracks",
            new=AsyncMock(return_value=[t]),
        ),
    ):
        result = await reconcile_orphaned_migrations()
    assert result == {"profiles": 1, "entries": 0}
    assert cp.migration_status == "failed"


@pytest.mark.asyncio
async def test_workitem_succeeds_only_on_confirmed_complete_result():
    from app.agentive.services import work_items, work_worker

    item = await work_items.enqueue_work_item(
        kind="migration",
        origin="operational_model",
        principal_id="migration-fixture-user",
        workspace_id="migration-fixture-workspace",
        idempotency_key="unconfirmed-migration-status",
        input_payload={
            "operational_model_id": "n.OperationalModel.fixture",
            "manifest_fingerprint": "manifest-fingerprint",
        },
    )
    cp = model()
    with (
        patch("app.models.nodes.OperationalModel.get", new=AsyncMock(return_value=cp)),
        patch(
            "app.services.migrations.runner.resolve_migration_work_scope",
            new=AsyncMock(return_value=("migration-fixture-workspace", "", "")),
        ),
        patch(
            "app.services.migrations.runner.execute_migration_work_item",
            new=AsyncMock(return_value={"status": "in_progress"}),
        ),
    ):
        result = await work_worker.process_one_due_item(
            worker_id="migration-test-worker",
            work_item_id=item.work_item_id,
            lease_seconds=30,
        )
    assert result is not None and result.status == "failed"
    assert result.failure["code"] == "work.migration_failed"


@pytest.mark.asyncio
async def test_queue_marker_is_persisted_before_worker_can_finish():
    from app.services.migrations.runner import enqueue_migration_work

    cp = model()
    cp.migration_status = "complete"
    work = MagicMock(status="queued", work_item_id="fixture-work")

    async def enqueue(**kwargs):
        assert cp.migration_status == "queued"
        cp.save.assert_awaited_once()
        # A fast worker may finish before the scheduling call returns.
        cp.migration_status = "complete"
        return work

    with (
        patch(
            "app.services.migrations.runner.resolve_migration_work_scope",
            new=AsyncMock(return_value=("fixture-workspace", "", "")),
        ),
        patch("app.agentive.services.work_items.enqueue_work_item", new=enqueue),
    ):
        await enqueue_migration_work(
            published_cp=cp, compiled_manifest=RENAME, actor_id="fixture-user"
        )

    assert cp.migration_status == "complete"
    cp.save.assert_awaited_once()


@pytest.mark.asyncio
async def test_queue_marker_failure_never_creates_claimable_work():
    from app.services.migrations.runner import enqueue_migration_work

    cp = model()
    cp.migration_status = "complete"
    cp.save.side_effect = OSError("status storage unavailable")
    with (
        patch(
            "app.services.migrations.runner.resolve_migration_work_scope",
            new=AsyncMock(return_value=("fixture-workspace", "", "")),
        ),
        patch(
            "app.agentive.services.work_items.enqueue_work_item", new=AsyncMock()
        ) as enqueue,
    ):
        with pytest.raises(MigrationStatePersistenceError):
            await enqueue_migration_work(
                published_cp=cp, compiled_manifest=RENAME, actor_id="fixture-user"
            )
    enqueue.assert_not_awaited()
    assert cp.migration_status == "complete"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prior_status", "work_status", "expected_profile", "expected_result"),
    [
        ("complete", "succeeded", "complete", "succeeded"),
        ("in_progress", "succeeded", "failed", "failed"),
        ("in_progress", "failed", "failed", "failed"),
        ("in_progress", "dead_letter", "failed", "dead_letter"),
    ],
)
async def test_terminal_idempotent_enqueue_retains_truthful_profile_status(
    prior_status, work_status, expected_profile, expected_result
):
    from app.services.migrations.runner import enqueue_migration_work

    cp = model()
    cp.migration_status = prior_status
    work = MagicMock(status=work_status, work_item_id="existing-fixture-work")
    with (
        patch(
            "app.services.migrations.runner.resolve_migration_work_scope",
            new=AsyncMock(return_value=("fixture-workspace", "", "")),
        ),
        patch(
            "app.agentive.services.work_items.enqueue_work_item",
            new=AsyncMock(return_value=work),
        ),
    ):
        result = await enqueue_migration_work(
            published_cp=cp, compiled_manifest=RENAME, actor_id="fixture-user"
        )
    assert cp.migration_status == expected_profile
    assert result["status"] == expected_result


@pytest.mark.asyncio
async def test_exhausted_migration_reconciles_only_its_exact_tracker():
    from app.agentive.services import work_items, work_worker
    from app.schemas.agentive.work import RetryPolicy

    fingerprint = _manifest_fingerprint(RENAME)
    cp = model()
    cp.migration_status = "in_progress"
    t = track("track-example", [])
    item = await work_items.enqueue_work_item(
        kind="migration",
        origin="operational_model",
        principal_id="migration-test-user",
        workspace_id="migration-test-workspace",
        idempotency_key="exhausted-migration-fixture",
        input_payload={
            "operational_model_id": cp.id,
            "manifest_fingerprint": fingerprint,
        },
        retry_policy=RetryPolicy(max_attempts=1),
    )

    with (
        patch("app.models.nodes.OperationalModel.get", new=AsyncMock(return_value=cp)),
        patch(
            "app.models.nodes.OperationalModel.find", new=AsyncMock(return_value=[cp])
        ) as find,
        patch(
            "app.services.migrations.runner.resolve_migration_work_scope",
            new=AsyncMock(return_value=("migration-test-workspace", "", "")),
        ),
        patch(
            "app.services.migrations.runner.execute_migration_work_item",
            new=AsyncMock(
                side_effect=WorkError(
                    "work.transient_migration_state", "storage unavailable"
                )
            ),
        ),
        patch(
            "app.services.migrations.runner._affected_tracks",
            new=AsyncMock(return_value=[t]),
        ),
    ):
        result = await work_worker.process_one_due_item(
            worker_id="migration-test-worker",
            work_item_id=item.work_item_id,
            lease_seconds=30,
        )

    assert result is not None and result.status == "dead_letter"
    assert cp.migration_status == "failed"
    assert find.await_args.args[0]["id"] == cp.id


@pytest.mark.asyncio
async def test_recovery_preserves_newer_profile_revision():
    cp = model()
    cp.migration_status = "in_progress"
    with (
        patch("app.agentive.work_models.WorkItem.find", new=AsyncMock(return_value=[])),
        patch(
            "app.services.migrations.runner.OperationalModel.find",
            new=AsyncMock(return_value=[cp]),
        ),
        patch(
            "app.services.migrations.runner.gather_affected_entries", new=AsyncMock()
        ) as gather,
    ):
        result = await reconcile_orphaned_migrations(
            profile_id=cp.id,
            expected_manifest_fingerprint="different-reviewed-manifest",
        )
    assert result == {"profiles": 0, "entries": 0}
    assert cp.migration_status == "in_progress"
    gather.assert_not_awaited()


@pytest.mark.asyncio
async def test_unavailable_completion_reload_is_an_explicit_failed_result():
    cp = model()
    e = entry()
    t = track("track-example", [e])
    t.nodes.side_effect = [[e], OSError("temporarily unavailable after operation")]
    handler = AsyncMock()
    with (
        patch(
            "app.services.migrations.runner._affected_tracks",
            new=AsyncMock(return_value=[t]),
        ),
        patch.dict(
            "app.services.migrations.runner._OP_HANDLERS", {"rename_field": handler}
        ),
        patch(
            "app.services.migrations.runner.emit_change_event", new=AsyncMock()
        ) as audit,
    ):
        result = await run_migration_async(
            published_cp=cp, compiled_manifest=RENAME, await_runner=True
        )
    handler.assert_awaited_once()
    assert result["status"] == cp.migration_status == "failed"
    assert e.migration_status == "running"
    assert audit.await_args.kwargs["details"]["failed_entry_count"] == 1
