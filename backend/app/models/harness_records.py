"""Encrypted, append-only records for native Harness persistence.

These are I-GRAPH-02 Objects: execution logs and checkpoints are queried by
stable scalar keys and do not participate in graph traversal or permissions.
"""

from __future__ import annotations

from jvspatial.core import Object

from app.models.indexing import attribute


class HarnessRunRecord(Object):
    """Durable run registration metadata."""

    scope_key: str = attribute(default="", indexed=True)
    run_key: str = attribute(default="", indexed=True)
    conversation_key: str = attribute(default="", indexed=True)
    parent_run_key: str = attribute(default="", indexed=True)
    payload_ciphertext: str = ""


class HarnessEventRecord(Object):
    """Append-only execution boundary event."""

    scope_key: str = attribute(default="", indexed=True)
    run_key: str = attribute(default="", indexed=True)
    record_key: str = attribute(default="", indexed=True)
    occurred_at: str = attribute(default="", indexed=True)
    step_index: int = 0
    payload_ciphertext: str = ""


class HarnessSnapshotRecord(Object):
    """Encrypted Pydantic AI message history checkpoint."""

    scope_key: str = attribute(default="", indexed=True)
    run_key: str = attribute(default="", indexed=True)
    record_key: str = attribute(default="", indexed=True)
    occurred_at: str = attribute(default="", indexed=True)
    step_index: int = 0
    # -1 marks legacy or non-native keys whose ordering needs reconciliation.
    save_sequence: int = -1
    state: str = attribute(default="complete", indexed=True)
    payload_ciphertext: str = ""


class HarnessMessageRecord(Object):
    """One checkpoint message, encrypted once per execution scope.

    The content hash selects a row only together with that scope. The same
    plaintext in another session is a different record. ``content_hash`` is not
    indexed: lookup uses the scope-bound record id, avoiding another expression
    index on the shared Object table.
    """

    scope_key: str = attribute(default="", indexed=True)
    content_hash: str = ""
    payload_ciphertext: str = ""


class HarnessCheckpointManifestRecord(Object):
    """Encrypted Core recovery manifest for one framework snapshot."""

    scope_key: str = attribute(default="", indexed=True)
    run_key: str = attribute(default="", indexed=True)
    checkpoint_key: str = attribute(default="", indexed=True)
    created_at: str = attribute(default="", indexed=True)
    schema_version: int = attribute(default=1, indexed=True)
    payload_ciphertext: str = ""


class HarnessToolEffectRecord(Object):
    """Append-only tool-effect lifecycle transition."""

    scope_key: str = attribute(default="", indexed=True)
    run_key: str = attribute(default="", indexed=True)
    tool_call_key: str = attribute(default="", indexed=True)
    occurred_at: str = attribute(default="", indexed=True)
    status: str = attribute(default="started", indexed=True)
    payload_ciphertext: str = ""


class HarnessDraftPreparationRecord(Object):
    """Scalar-keyed receipt for a private, revision-bound generated file."""

    principal_id: str = ""
    workspace_id: str = ""
    thread_id: str = ""
    source_digest: str = ""
    binary_digest: str = ""
    binary_size: int = 0
    state: str = "pending"
    attachment_id: str = ""


class HarnessDraftBlobAttempt(Object):
    """Private storage attempt recorded before external blob I/O."""

    preparation_id: str = attribute(default="", indexed=True)
    workspace_id: str = ""
    thread_id: str = ""
    claim_digest: str = ""
    storage_key: str = ""
    created_at: str = ""
    state: str = "reserved"
    attachment_id: str = ""
    next_cleanup_at: float = 0.0


class HarnessPlanState(Object):
    """Encrypted PlanStore state scoped to one Integral Harness session."""

    scope_key: str = attribute(default="", indexed=True)
    revision: int = 0
    payload_ciphertext: str = ""


class HarnessModelRequestRecord(Object):
    """Append-only intent/outcome observation for one physical model call."""

    scope_key: str = attribute(default="", indexed=True)
    # Bounded replay scans select one workspace/profile without decrypting
    # unrelated observations. The encrypted scope remains authoritative.
    web_chat_metering_key: str = attribute(default="", indexed=True)
    run_key: str = attribute(default="", indexed=True)
    request_key: str = attribute(default="", indexed=True)
    transition_key: str = attribute(default="", indexed=True)
    occurred_at: str = attribute(default="", indexed=True)
    outcome: str = attribute(default="dispatched", indexed=True)
    payload_ciphertext: str = ""


class HarnessTurnInputRecord(Object):
    """Encrypted server-authorized context for one durable native chat turn."""

    scope_key: str = attribute(default="", indexed=True)
    principal_id: str = attribute(default="", indexed=True)
    workspace_id: str = attribute(default="", indexed=True)
    thread_id: str = attribute(default="", indexed=True)
    work_item_id: str = attribute(default="", indexed=True)
    accepted_message_id: str = attribute(default="", indexed=True)
    client_request_id: str = attribute(default="", indexed=True)
    created_at: str = attribute(default="", indexed=True)
    expires_at: str = attribute(default="", indexed=True)
    schema_version: int = attribute(default=1, indexed=True)
    payload_digest: str = ""
    payload_ciphertext: str = ""


class HarnessTurnAdmissionSlot(Object):
    """Shared per-principal permit reserved for one interactive native turn."""

    principal_id: str = attribute(default="", indexed=True)
    slot_index: int = 0
    workspace_id: str = attribute(default="", indexed=True)
    thread_id: str = attribute(default="", indexed=True)
    work_item_id: str = attribute(default="", indexed=True)
    acquired_at: str = ""
    updated_at: str = ""


class HarnessChatEventCursor(Object):
    """Per-turn sequence head; updated in the same fenced transaction as append."""

    scope_key: str = attribute(default="", indexed=True)
    work_item_id: str = attribute(default="", indexed=True)
    thread_id: str = attribute(default="", indexed=True)
    last_sequence: int = 0


class HarnessChatEventRecord(Object):
    """Encrypted normalized event committed before it becomes replayable."""

    scope_key: str = attribute(default="", indexed=True)
    work_item_id: str = attribute(default="", indexed=True)
    thread_id: str = attribute(default="", indexed=True)
    event_key: str = attribute(default="", indexed=True)
    sequence: int = attribute(default=0, indexed=True)
    created_at: str = attribute(default="", indexed=True)
    payload_ciphertext: str = ""


class HarnessSteeringInbox(Object):
    """Bounded encrypted corrections for one durable interactive turn."""

    scope_key: str = attribute(default="", indexed=True)
    work_item_id: str = ""
    expires_at: str = attribute(default="", indexed=True)

    payload_ciphertext: str = ""


class HarnessSteeringResumeBaseline(Object):
    """Encrypted pre-dispatch correction baseline for one approved work slot."""

    scope_key: str = attribute(default="", indexed=True)
    work_item_id: str = attribute(default="", indexed=True)
    approval_id: str = ""
    expires_at: str = attribute(default="", indexed=True)
    payload_ciphertext: str = ""


class HarnessFollowUpInbox(Object):
    """Encrypted pending follow-ups and disposition receipts for a chat thread."""

    disposition: str = ""
    thread_id: str = ""
    has_pending: bool = attribute(default=False, indexed=True)
    paused: bool = False
    resumed_after_interruption: bool = False
    scope_key: str = attribute(default="", indexed=True)
    expires_at: str = attribute(default="", indexed=True)
    payload_ciphertext: str = ""


class HarnessProactiveDeliveryRecord(Object):
    """Scoped idempotency receipt committed with one proactive ChatMessage."""

    scope_key: str = attribute(default="", indexed=True)
    principal_id: str = ""
    workspace_id: str = ""
    thread_id: str = ""
    message_id: str = ""
    intent_digest: str = ""
    created_at: str = ""


class WorkingMemoryIndex(Object):
    """Disposable encrypted source locators, queried only by primary key.

    No indexed attributes: the governed shared Object primary key is the
    complete access path. Transcript and resource nodes remain authoritative.
    """

    scope_key: str = ""
    revision: int = 0
    payload_ciphertext: str = ""
