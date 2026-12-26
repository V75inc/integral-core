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
