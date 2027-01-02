# Review-only schedules for the internal Entry assessment

The Core assessment can now have a reviewed schedule **on file**, not a schedule
that runs. These endpoints require the existing authenticated staging surface:

- `POST /agentive/staging/assessment-schedule` submits one typed proposal in the
  caller's authorized current workspace. The preview shows the exact App,
  installed artifact, active definition, Entry baselines, timing and expiry.
- The standard `POST /agentive/staging/bless-token` accepts that one proposal
  via explicit card review. Voice, text, standing permission, nested batch
  steps and internal staging calls without this card decision do not grant
  authority. At approval, Core checks current App and Entry access again.
- `POST /agentive/staging/assessment-schedule/{review_id}/cancel` permits only
  the original reviewer to cancel. It does not edit the typed revision.

The reviewed record and exact staging receipt commit together. The proposed
first due time must be a future minute. An optional five-field cron expression
must include that local occurrence in the specified IANA time zone. Overall
expiry is bounded to 30 days from approval, and the supplied lateness limit
must be between one minute and 24 hours. Changing the spec requires a new
review; cancellation preserves the old revision.

Records are private and remain `reviewed_not_enabled` until cancelled.
There is no enable route, scheduler scan, cursor, WorkItem enqueue, chat
write, model call, App handler or external delivery. The existing internal
assessment feature flag is a prerequisite, not authority to approve.
A separate change must implement and qualify atomic due-slot admission and
live schedule rechecks before any reviewed record can become runnable.

## Separate activation approval

`POST /agentive/staging/assessment-schedule/{review_id}/activation-proposal`
opens a second explicit card for the original reviewer in the current
workspace. The card shows the complete schedule and states that approval
will not start it. The decision is bound to the exact reviewed revision
digest. Core rechecks the review's current state, package, definition, time
window and Entry access before committing activation evidence together
with the second approval receipt. A pending card invalidated by cancel or
revision drift cannot grant authority. Cancelling a previously approved
activation preserves both receipts for audit while stopping any future
consumption of that approval.

Even after the second review, status is `activation_approved_not_enabled`.
There is still no cursor or runnable WorkItem. Old approvals remain
`reviewed_not_enabled` and do not carry activation consent.

The runtime slice must gate its first arming on this exact activation
receipt, fresh scope and digest, and explicit rollout configuration. It
must pin the resulting schedule identity to one due WorkItem, then recheck
that identity and owner stop state under a consistent lock order before
committing a result. The process-loss tests for that slice must show both
(1) a scheduler finding and atomically admitting a missed eligible slot
and (2) a worker resuming the already-admitted item. Neither is asserted
by activation approval alone.

## Experimental scheduler admission

The clock is disabled unless both the established internal assessment opt-in
and `INTEGRAL_INTERNAL_ASSESSMENT_CLOCK=1` are set deliberately for the
qualified host. Approval itself still writes no cursor or WorkItem. The legacy
routine sweep is unchanged; a separate bounded clock pass handles only this
closed Core assessment kind. An activated review is armable only if both
durable receipts match its exact identity, App, workspace and typed revision.

Each pass reads at most one page of 24 candidate schedules. A later pass
continues from its cursor. It allows one pending WorkItem per schedule.
A missed recurrence coalesces to the latest eligible cron occurrence,
not a replay of the backlog. A one-shot keeps its reviewed due time,
never runs early and expires when it misses its bounded lateness window.
Admission and cursor advancement share one PostgreSQL transaction. The
existing WorkItem recovery kernel runs the admitted work separately.

Before the worker commits a private result, it rechecks the pinned activation
and schedule revision, source, package, current App definition, scope and current
lease. Scheduler and worker acquire identity/workspace and schedule locks before
touching work. An owner stop committed before the worker's effect blocks that
effect even when the worker claimed a lease earlier. No generic prompts,
scheduled App callbacks, model, chat write, external delivery or production
enablement comes with this change. Review and activate only this assessment kind;
automatic recovery of ordinary or action-bearing routines remains separate.
