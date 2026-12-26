# Internal Entry revision assessment (experimental)

`INTEGRAL_INTERNAL_ENTRY_REVISION_CHECK=1` opts the host into the
Core-owned `entry_revision_check` WorkItem. It is off by default. Coordinated
hosts must use identical settings in the admitting and worker processes.
There is no API, App callback, CLI or scheduler registration for the service.
The flag is not permission and is not intended for production use here.

A trusted Core caller may admit one explicit request with an authenticated
principal, a workspace and an installed App. The request supplies the App's
artifact fingerprint, one to 25 Entry IDs with baseline revisions, a stable
request ID and a future UTC deadline no more than 24 hours away. Core checks
scope and Entry read policy before enqueue and again in the worker's leased
receipt transaction. Replacements of the App artifact or active definition
invalidate pending work. Repeating the same request returns the same WorkItem;
reusing its key for different inputs is denied.

The worker executes a fixed revision comparison. Its private result is one
boolean in the WorkItem, omitted from the generic status view and transition
notifications. It retains no source text in the result and cannot start a
model, mutate Entries, submit a connector request, call App code or write chat.
The result and terminal transition commit together. Recovery of an already
admitted WorkItem uses the existing lease kernel.

This does not capture missed cron fires, expose a result UI, grant review
authority to a caller, or make agent turns resumable. A separate reviewed
admission step is required before a scheduler may persist one coalesced due
slot for this operation. Existing routine and agent defaults stay unchanged.
