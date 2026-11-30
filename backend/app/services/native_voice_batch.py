"""Compose independently projected effects into one exact spoken review.

The canonical batch remains the approval and execution unit. Only leaf effects
with an existing reviewed projection participate; this is not a generic grant.
"""

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace

from app.agentive.staging import StagingError
from app.services.native_voice_creation import read_creation_review
from app.services.native_voice_reminder import reminder_review
from app.services.native_voice_review import VoiceReviewReadout

_confirmed = ContextVar("confirmed_voice_batch", default=None)
_MAX_REVIEW_CHILDREN = 8


def _fingerprint(item):
    return hashlib.sha256(
        json.dumps(
            [
                item.token,
                item.user_id,
                item.workspace_id,
                item.session_id,
                item.origin_proof,
                item.payload,
            ],
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
        ).encode()
    ).hexdigest()


async def read_batch_review(item, work_id, run_id):
    """Project the ordered literal actions as one spoken question."""
    if set(item.payload) - {"operations", "label", "idempotency_key"}:
        return None
    ops = item.payload.get("operations")
    if (
        not isinstance(ops, list)
        or not 2 <= len(ops) <= _MAX_REVIEW_CHILDREN
        or any(
            not isinstance(op, dict)
            or set(op) - {"kind", "payload", "summary", "diff_human", "diff_machine"}
            or not isinstance(op.get("payload"), dict)
            or not isinstance(op.get("kind"), str)
            for op in ops
        )
    ):
        return None
    # Compose only already-qualified leaf projection adapters. The old pair
    # stays supported; multiple creations require the canonical per-child
    # execution receipts and the corresponding transactional schema fences.
    kinds = [op["kind"] for op in ops]
    if (
        not all(kind in {"create_entry", "routine_task_create"} for kind in kinds)
        or "create_entry" not in kinds
        or kinds.count("routine_task_create") > 1
    ):
        return None
    if kinds.count("create_entry") > 1:
        from app.agentive.services.staging_command_batch import supports_canonical_batch
        from app.services.app_operations.transaction_scope import (
            graph_transaction_available,
        )

        if not (supports_canonical_batch(item) and graph_transaction_available()):
            return None
    children = []
    for index, op in enumerate(ops):
        # Execution can substitute positional and named references. Only
        # literal, independently reviewable child payloads qualify.
        serialized = json.dumps(op["payload"])
        if "{{" in serialized or "$batch." in serialized:
            return None
        child = replace(
            item,
            kind=op["kind"],
            payload=op["payload"],
            token=f"{item.token}:step:{index}",
        )
        if child.kind == "create_entry":
            try:
                readout = await read_creation_review(child, work_id, run_id)
            except StagingError:
                return None
        else:
            readout = reminder_review(child, work_id, run_id)
        if readout is None:
            return None
        children.append(readout)
    text = ", and also ".join(child.action for child in children)
    if len(text) > 1850:
        return None
    return VoiceReviewReadout(
        text,
        work_id,
        run_id,
        item.token,
        item.session_id,
        _fingerprint(item),
        children=tuple(children),
        speech_action=", and also ".join(
            child.speech_action or child.action for child in children
        ),
    )


@contextmanager
def confirmed_batch(review):
    """Bind only this exact reviewed composition during effect execution."""
    token = _confirmed.set(review if review.children else None)
    try:
        yield
    finally:
        _confirmed.reset(token)


def permits_batch(item):
    """Match the current batch against the reviewed operation fingerprint."""
    review = _confirmed.get()
    return (
        item.kind == "batch"
        and review is not None
        and _fingerprint(item) == review.fingerprint
    )


@contextmanager
def confirmed_batch_child(parent_token, index, kind, payload):
    """Select the exact reviewed child at its canonical executor position.

    Ordinary card-approved batches have no voice context and are unchanged.
    A voice-confirmed batch never borrows another child's projection fence.
    """
    review = _confirmed.get()
    if review is None:
        yield
        return
    if review.proposal_id != parent_token or not 0 <= index < len(review.children):
        raise StagingError("proposal_changed", "The reviewed batch changed.")
    child = review.children[index]
    if child.proposal_id != f"{parent_token}:step:{index}":
        raise StagingError("proposal_changed", "The reviewed batch step changed.")
    if (
        kind == "create_entry"
        and child.creation is not None
        and child.creation.get("payload") == payload
    ):
        from app.services.native_voice_creation import confirmed_creation

        with confirmed_creation(child):
            yield
    elif (
        kind == "routine_task_create"
        and child.reminder is not None
        and child.reminder == payload
    ):
        from app.services.native_voice_reminder import confirmed_reminder

        with confirmed_reminder(child):
            yield
    else:
        raise StagingError("proposal_changed", "The reviewed batch step changed.")
