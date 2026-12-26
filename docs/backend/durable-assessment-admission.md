# Durable assessment admission (proposal, not shipped)

## What works today

Integral already has leased WorkItems and fenced receipts. Reviewed
`task_watch` and `assignment_digest` observations hold an owed scheduler
slot while a PostgreSQL transaction admits its WorkItem. The slot key
combines routine identity, due time and current mandate fingerprint.
Workers check live authority before effects. These modes have explicit
typed targets and can deliver private messages. They do not authorize a
general background agent to act.

Ordinary agent routines and reminders use a different handoff: the
scheduler advances or clears the cursor before it creates an in-memory
batch. Failure after the cursor write but before WorkItem enqueue can
lose a recurring fire or strand a one-shot. The legacy crash test
characterizes this gap; it is not the desired contract. Existing
schedule defaults and effect behavior remain unchanged.

## First candidate: Core-owned Entry revision assessment

Use an explicit reviewed opt-in, with the fixed operation
`core.entry_revision_check.v1`. Its typed request includes one to 25 Entry
IDs and the baseline revision for each. On a valid slot, Core reads current
authorized revisions and returns a minimal private change/no-change
receipt. No callback, raw query, arbitrary prompt, connector, model call,
chat message, notification or external delivery. Ordinary App operations
declared `kind: read` are not eligible: their read-only context fences
supported adapters, but Core can still run App Python code in-process.
The reviewed Entry-read mandate is also not eligible: its contract
includes model inference and private chat publication.

### Proposed implementation order

1. **Review and bind.** Add a distinct typed spec and validation at the
   existing reviewed routine boundary. Bind authority, workspace, installed
   App and package identity, operation version, immutable input and expiry
   to a review revision. Reuse Core authorized Entry reads, not app code.
   Do not interpret an existing schedule or review as this opt-in.
2. **Admit one due slot.** Use existing WorkItem admission with a stable key
   deriving from routine, logical due occurrence and review revision.
   Write the pending cursor and the WorkItem in one PostgreSQL transaction.
   For recurrence, coalesce to the latest eligible due occurrence; skip
   expired slots without walking or enqueueing historical ticks. Set
   `due <= now < expiry` with a finite reviewed bound; the proposed ceiling
   is 24 hours. An expired one-shot settles without running.
3. **Read and settle.** Use one bounded Core assessment worker path, not the
   resident model path. Recheck current schedule, package, identity, scope,
   Entry read access and lease in the receipt transaction. Persist an
   idempotent result or terminal reason. Reclaim only under the existing
   lease fence. A stale or unauthorized worker must not reveal an Entry,
   publish a result or advance a replacement mandate.
4. **Expose privately.** Reuse the authorized WorkItem result/status surface
   for receipt or disposition. Reveal only the caller's authorized results;
   expired, revoked or denied work must not disclose source existence. No
   chat/delivery adapter is needed to qualify this first operation.

The proposed product slice first needs review of the exact baseline
revision source, receipt shape and cap. It does not need a policy for
arbitrary action catch-up, which remains outside scope.

## Qualification gates

* Run the same path in two unrelated App contexts. Crash before commit:
  cursor stays due and no WorkItem exists. Kill after admission or after
  receipt but before acknowledgement: restart with exactly one
  authoritative result for the logical slot.
* Race two schedulers and workers; attempt settlement after a package
  replacement, permission loss, routine stop or expired lease. Reject
  stale work without exposing a partial or foreign result.
* Verify one-shot expiry, bounded coalescing and unchanged legacy defaults.
  Prove no callback, model, connector or notification entry point is used.
* Separate existing PostgreSQL crash proof for task watches and assignment
  digests from new implementation evidence. The legacy test in
  `backend/tests/native_harness/wp_09/test_routine_admission_crash_window.py`
  fault-injects the actual scheduler but does not use process kill or
  PostgreSQL for the legacy path.
