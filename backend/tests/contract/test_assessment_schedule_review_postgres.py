"""Actual staged review persists a private, non-runnable schedule revision."""

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from starlette.requests import Request

from app.agentive.api.staging import (
    bless_token_endpoint,
    cancel_assessment_schedule_endpoint,
    propose_assessment_schedule_endpoint,
)
from app.agentive.services.approval_decisions import decide_staged_write
from app.agentive.services.assessment_schedule_review import AssessmentScheduleReview
from app.agentive.staging import StagingError
from app.agentive.work_models import WorkItem
from app.api.errors import BadRequestError, ResourceNotFoundError
from tests.contract.test_entry_revision_check_postgres import _fixture_app

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable the internal assessment for disposable fixture data only."""
    monkeypatch.setenv("INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK", "1")
    monkeypatch.setenv("INTEGRAL_CREDENTIAL_ENC_KEY", "22" * 32)


def _authenticated_request(auth: Any, workspace: Any, body: dict) -> Request:
    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": json.dumps(body).encode()}

    request = Request(
        {
            "type": "http",
            "headers": [(b"x-integral-scope", f"ws:{workspace.id}".encode())],
        },
        receive,
    )
    request.state.user = auth
    return request


def _input(
    app: Any,
    entry: Any,
    *,
    recurring: bool = False,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    due = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return {
        "app_id": app.id,
        "definition_id": app.active_definition_id,
        "assessment": {
            "artifact": app.installed_artifact_fingerprint,
            "entries": [
                {"entry_id": entry.id, "record_revision": entry.record_revision}
            ],
        },
        "first_due_at": due.isoformat(),
        "expires_at": (due + timedelta(days=1)).isoformat(),
        "cron": "0 * * * *" if recurring else "",
        "timezone": "UTC",
        "slot_ttl_seconds": 3600,
    }


@pytest.mark.parametrize(
    ("domain", "recurring"), [("inventory", True), ("education", False)]
)
async def test_explicit_card_reviews_one_exact_non_runnable_record(
    postgres_raw_db: Any, domain: str, recurring: bool
) -> None:
    """Persist the reviewed revision and let only its reviewer stop it."""
    auth, workspace, app, entry = await _fixture_app(domain)
    outsider, _, _, _ = await _fixture_app("unrelated")
    data = _input(app, entry, recurring=recurring)
    pending = await propose_assessment_schedule_endpoint(
        _authenticated_request(auth, workspace, data)
    )
    token = pending["staged_change"]["token"]
    assert await AssessmentScheduleReview.find() == []

    with pytest.raises(StagingError, match="exact assessment"):
        await decide_staged_write(
            principal_id=auth.id, proposal_id=token, decision="approve", source="voice"
        )
    wrong = await bless_token_endpoint(
        _authenticated_request(outsider, workspace, {}), token=token
    )
    assert not wrong["ok"]
    assert await AssessmentScheduleReview.find() == []

    outcome = await bless_token_endpoint(
        _authenticated_request(auth, workspace, {}), token=token
    )
    assert outcome["consumed"] is True, outcome
    result = outcome["execute_result"]
    record_id = result["schedule_review_id"]
    row = await postgres_raw_db.get("object", record_id)
    saved = row["context"]
    assert saved["principal_id"] == auth.id
    assert saved["workspace_id"] == workspace.id
    assert saved["app_id"] == app.id
    assert saved["status"] == "reviewed_not_enabled"
    assert saved["approval_receipt_id"]
    assert saved["revision"]["cron"] == data["cron"]
    assert saved["revision"]["assessment"] == data["assessment"]
    assert (
        saved["revision"]["first_due_at"].replace("Z", "+00:00") == data["first_due_at"]
    )
    assert not ({"next_run_at", "work_item_id"} & saved.keys())
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []

    with pytest.raises(ResourceNotFoundError):
        await cancel_assessment_schedule_endpoint(
            _authenticated_request(outsider, workspace, {}), review_id=record_id
        )
    assert (await postgres_raw_db.get("object", record_id))["context"][
        "status"
    ] == saved["status"]
    cancelled = await cancel_assessment_schedule_endpoint(
        _authenticated_request(auth, workspace, {}), review_id=record_id
    )
    assert cancelled["status"] == "cancelled"
    after = (await postgres_raw_db.get("object", record_id))["context"]
    assert after["status"] == "cancelled"
    assert after["revision"] == saved["revision"]


async def test_rejects_foreign_inputs_and_package_change_before_approval(
    postgres_raw_db: Any,
) -> None:
    """Failed review leaves no record and no worker input."""
    auth, workspace, app, entry = await _fixture_app("inventory")
    _, _, _, foreign_entry = await _fixture_app("education")
    with pytest.raises(BadRequestError, match="unavailable"):
        await propose_assessment_schedule_endpoint(
            _authenticated_request(auth, workspace, _input(app, foreign_entry))
        )
    with pytest.raises(BadRequestError, match="Invalid assessment"):
        await propose_assessment_schedule_endpoint(
            _authenticated_request(
                auth, workspace, {**_input(app, entry), "handler": "unsafe"}
            )
        )
    pending = await propose_assessment_schedule_endpoint(
        _authenticated_request(auth, workspace, _input(app, entry))
    )
    app.installed_artifact_fingerprint = "changed-before-approval"
    await app.save()
    rejected = await bless_token_endpoint(
        _authenticated_request(auth, workspace, {}),
        token=pending["staged_change"]["token"],
    )
    assert not rejected["consumed"], rejected
    assert await AssessmentScheduleReview.find() == []
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []


async def test_rejects_elapsed_schedule_without_creating_review(
    postgres_raw_db: Any,
) -> None:
    """An elapsed first due time cannot become a new approved mandate."""
    auth, workspace, app, entry = await _fixture_app("inventory")
    data = _input(app, entry)
    data["first_due_at"] = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    with pytest.raises(BadRequestError, match="Invalid bounded assessment"):
        await propose_assessment_schedule_endpoint(
            _authenticated_request(auth, workspace, data)
        )
    assert await AssessmentScheduleReview.find() == []
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []


async def test_internal_apply_without_card_cannot_persist_a_record(
    postgres_raw_db: Any,
) -> None:
    """The effect itself requires the durable card source, not only the HTTP route."""
    from app.agentive.services.staging_apply import bless_and_execute

    auth, workspace, app, entry = await _fixture_app("inventory")
    pending = await propose_assessment_schedule_endpoint(
        _authenticated_request(auth, workspace, _input(app, entry))
    )
    result = await bless_and_execute(
        user_id=auth.id, token=pending["staged_change"]["token"]
    )
    assert result["consumed"] is False
    assert await AssessmentScheduleReview.find() == []
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []


async def test_lost_review_receipt_rolls_back_the_record(
    postgres_raw_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review state and its durable approval receipt are one commit."""
    from app.agentive.services import staging_execution

    auth, workspace, app, entry = await _fixture_app("education")
    pending = await propose_assessment_schedule_endpoint(
        _authenticated_request(auth, workspace, _input(app, entry))
    )

    async def receipt_unavailable(**kwargs: Any) -> None:
        raise StagingError("receipt_unavailable", "Synthetic receipt interruption")

    monkeypatch.setattr(
        staging_execution, "record_staging_execution_result", receipt_unavailable
    )
    result = await bless_token_endpoint(
        _authenticated_request(auth, workspace, {}),
        token=pending["staged_change"]["token"],
    )
    assert result["consumed"] is False
    assert await AssessmentScheduleReview.find() == []
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []


async def _review_one_schedule(
    domain: str, recurring: bool = False
) -> tuple[Any, Any, str]:
    auth, workspace, app, entry = await _fixture_app(domain)
    posted = await propose_assessment_schedule_endpoint(
        _authenticated_request(auth, workspace, _input(app, entry, recurring=recurring))
    )
    outcome = await bless_token_endpoint(
        _authenticated_request(auth, workspace, {}),
        token=posted["staged_change"]["token"],
    )
    assert outcome["consumed"] is True, outcome
    return auth, workspace, outcome["execute_result"]["schedule_review_id"]


@pytest.mark.parametrize(
    ("domain", "recurring"), [("inventory", True), ("education", False)]
)
async def test_separate_card_can_approve_activation_without_enabling(
    postgres_raw_db: Any, domain: str, recurring: bool
) -> None:
    """Only a fresh exact card records bounded activation intent."""
    from app.agentive.api.staging import propose_assessment_activation_endpoint

    auth, workspace, review_id = await _review_one_schedule(domain, recurring)
    stranger, _, _, _ = await _fixture_app(f"stranger-{domain}")
    original = (await postgres_raw_db.get("object", review_id))["context"]
    assert original["status"] == "reviewed_not_enabled"
    pending = await propose_assessment_activation_endpoint(
        _authenticated_request(auth, workspace, {}), review_id=review_id
    )
    token = pending["staged_change"]["token"]
    assert "will not start" in pending["staged_change"]["diff_human"]
    with pytest.raises(StagingError, match="exact assessment"):
        await decide_staged_write(
            principal_id=auth.id, proposal_id=token, decision="approve", source="voice"
        )
    denied = await bless_token_endpoint(
        _authenticated_request(stranger, workspace, {}), token=token
    )
    assert not denied["ok"]
    assert not (await postgres_raw_db.get("object", review_id))["context"][
        "activation_receipt_id"
    ]
    approved = await bless_token_endpoint(
        _authenticated_request(auth, workspace, {}), token=token
    )
    assert approved["consumed"] is True, approved
    recorded = (await postgres_raw_db.get("object", review_id))["context"]
    assert recorded["status"] == "activation_approved_not_enabled"
    assert recorded["activation_receipt_id"] != original["approval_receipt_id"]
    assert recorded["activation_revision_digest"]
    assert recorded["revision"] == original["revision"]
    assert not ({"next_run_at", "work_item_id"} & recorded.keys())
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []
    with pytest.raises(ResourceNotFoundError):
        await propose_assessment_activation_endpoint(
            _authenticated_request(auth, workspace, {}), review_id=review_id
        )
    cancelled = await cancel_assessment_schedule_endpoint(
        _authenticated_request(auth, workspace, {}), review_id=review_id
    )
    assert cancelled["status"] == "cancelled"


@pytest.mark.parametrize("invalidate", ["cancel", "revise", "receipt_failure"])
async def test_stale_or_failed_activation_cannot_grant_authority(
    postgres_raw_db: Any, monkeypatch: pytest.MonkeyPatch, invalidate: str
) -> None:
    """Failed or stale activation leaves no new authority and queues nothing."""
    from app.agentive.api.staging import propose_assessment_activation_endpoint
    from app.agentive.services import staging_execution

    auth, workspace, review_id = await _review_one_schedule("inventory")
    pending = await propose_assessment_activation_endpoint(
        _authenticated_request(auth, workspace, {}), review_id=review_id
    )
    if invalidate == "cancel":
        await cancel_assessment_schedule_endpoint(
            _authenticated_request(auth, workspace, {}), review_id=review_id
        )
    elif invalidate == "revise":
        # No product edit route exists. Inject drift in the disposable store
        # to prove the second card cannot authorize a different revision.
        await postgres_raw_db.find_one_and_update(
            "object",
            {"id": review_id},
            {"$set": {"context.revision.slot_ttl_seconds": 7200}},
        )
    else:

        async def fail_receipt(**kwargs: Any) -> None:
            raise StagingError("receipt_unavailable", "Synthetic receipt loss")

        monkeypatch.setattr(
            staging_execution, "record_staging_execution_result", fail_receipt
        )
    result = await bless_token_endpoint(
        _authenticated_request(auth, workspace, {}),
        token=pending["staged_change"]["token"],
    )
    assert result["consumed"] is False, result
    row = (await postgres_raw_db.get("object", review_id))["context"]
    assert row["status"] == (
        "cancelled" if invalidate == "cancel" else "reviewed_not_enabled"
    )
    assert not row["activation_receipt_id"]
    assert await WorkItem.find({"kind": "entry_revision_check"}) == []
