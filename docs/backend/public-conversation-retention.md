# Public conversation retention and garbage collection

**Status: proposed lifecycle and public launch gate; not implemented or
qualified.** This contract is separate from the signed-in native agent
qualification, model context limits, channel admission and App-owned business
records. It does not change a retention setting, add an execution path,
authorize any deletion or require rewriting existing data.

## Current baseline

The current [configuration](../../backend/app/config.py) defaults
`INTEGRAL_HARNESS_SESSION_RETENTION_DAYS` to 90 days for terminal private
Harness checkpoints, plans and receipts. The
[private Harness purge](../../backend/app/services/harness_sessions.py)
selects expired closed/expired/revoked sessions by update time, validates
their thread and scope, and removes their own private payloads and session
root transactionally. Active/suspended sessions are exempt. The associated
ChatThread transcript is retained independently, as are AgentRun/RunStep
audit and commercial accounting records. The
[work lifecycle](../../backend/app/agentive/services/work_lifecycle.py)
schedules that private maintenance and turn-input capsule cleanup separately.
Do not reuse this setting or assume the private sweep removes visitor data.

The public text surfaces maintain different state:

| Surface | Current source and distinction |
|---|---|
| Full-page Web Chat | [Visitor session](../../backend/app/models/web_chat_visitor_session.py) records credential digest, route/conversation binding, expiration and revocation. Credential expiration limits admission; it is not conversation deletion. |
| Web Chat turns and history | [Encrypted turn receipts](../../backend/app/models/web_chat_turn_receipt.py) carry reservation and reply, and [history](../../backend/app/agentive/services/web_chat_history.py) reads completed scoped receipts. The [turn store](../../backend/app/agentive/connectors/web_chat_turn_store.py) expressly leaves durable recovery/retention policy separate. |
| Embeddable Web Chat | The [standalone host contract](web-chat-standalone-host.md) has detached short-lived credential and exact binding requirements; expiry of an embed credential is not a qualified visitor-history sweep. |
| Public WhatsApp text | [Completed visitor exchanges](../../backend/app/models/whatsapp_visitor.py) store a hashed session key, event identity, text and creation time. The current [public profile service](../../backend/app/agentive/services/whatsapp_public_profile.py) bounds the recent exchanges used in inference; it does not implement their storage expiry. |

Both text adapters bound history given to the model (Web Chat's current
[history envelope](../../backend/app/agentive/services/web_chat_profile_inference.py)
is at most eight exchanges and 8,000 history characters; WhatsApp selects
recent exchanges). A bounded context or summarization window is **not**
deletion of conversation rows, payloads, attachments, derived index or
provider copies. Private terminal-run retention, provider logging policy,
content retention, credential expiry and business-record retention are
different lifecycles. Existing source is evidence of those distinctions,
not evidence of a shipped public retention worker.

## Target: durable provenance and owner policy

For **newly admitted public conversations**, the proposed lifecycle resolves
a versioned owner-approved policy at trusted channel admission. A profile’s
Public setting alone does not select a policy, admit a channel or grant access.
See [ADR 022](adr/022-governed-agent-profiles.md) for the current authority boundary. Stamp trusted, immutable public provenance
at ingestion and carry it on each conversation, message/event, derived record,
asset/reference and associated public session or receipt. Bind scope to the
tenant/workspace, App/profile, channel/connector and its authorized deployment/
publication, opaque conversation/record relationship, admission classification,
policy version and trusted created/last-authorized-activity times. This is a
semantic requirement, not new field or route syntax.

Retention follows that historical provenance, not the profile's mutable
current Public flag, a display name or caller-supplied identifier. Disable,
unpublish or revoke a public profile: stop new admissions and continue
retention cleanup of its previously admitted public data. Enable Public on
a formerly internal profile: do not relabel or sweep any existing staff
ChatThread, private work, internal media or other unrelated data. A new
public conversation has separate context, identity binding and policy.
Never broaden the sweep based on a missing or ambiguous scope or policy.
Inventory older records whose provenance or dependencies cannot be
established and leave them for explicitly reviewed operator handling; do not
guess, relabel or bulk-delete them.

Before launching a public channel, its authorized data/policy owner must
approve a versioned policy with finite **inactivity and absolute-age
ceilings** and independent category limits:

- Inactivity is measured from the last genuine authorized visitor activity,
  not model retries, service contact, import, compaction, duplicate provider
  events or maintenance. Expire inactive conversation context after its
  approved period.
- A separate absolute age limits the retained conversation generation from
  admission even for a frequently returning visitor. A later message does
  not renew the age of prior messages, retained clips or derived data.
  A specific item cannot outlive its own approved content/category ceiling
  or the containing conversation expiry, unless independently governed as
  a separate business record or the subject of a valid scoped hold.
- Apply actual policy at read/retrieval and protected persistence boundaries;
  expired history becomes unavailable even before physical cleanup catches
  up. Do not accumulate plaintext in active sessions after cutoff. Bound
  already admitted work through the normal completion/cancellation and
  reconciliation contract so an unresolved effect is neither duplicated nor
  treated as completion; do not let a perpetual active flag defeat expiry.
- Owner chooses inactivity, absolute age, individual content/storage and
  deduplication windows, bounded sweep cadence, backup expiry and maximum
  acceptable cleanup lag after measuring the candidate. No new TTL default,
  environmental key, extension of retention or policy change is established
  here. A broadened or shortened policy and any treatment of existing data
  require separately authorized review.

## Data categories and isolation

The implementation must inventory the exact stores, producers, consumers,
dependent copies and retention scope for each supported connector before
activation; do not assume all these categories exist today.

| Data category / affected store | Desired public-policy outcome |
|---|---|
| Visitor/conversation state, sessions and transport credentials; Web Chat visitor and embed/client session records, WhatsApp verified channel conversation binding | End access at the approved session/credential or conversation limit; expire continuation and remove stale scoped state under its own approved lifecycle. A short token TTL does not bound stored conversation content. |
| Messages, turn request/reply ciphertext, completed exchange rows, any public ChatThread, Harness/provider input caches or history copies | Apply inactivity and absolute/category limits to each public-provenance payload; stop returning or using expired content and remove its persisted copies. Do not sweep native private/office transcripts, run history or shared system resources. |
| Event reservations, acknowledgements, delivery/operation receipts | Separate minimal deduplication/reconciliation state from textual content. Retain only the independently necessary scoped receipt/status for the approved replay/recovery period. Expired/retried events must not reopen an expired conversation or cause a second business effect. Preserve independently governed App effect/audit records; no speculative replay after an uncertain result. |
| Public uploaded files and images, audio, transcriptions, thumbnails, caches and temporary objects; actual media/blob/file-reference stores | Each has its own size/time limit and approved retention obligation; expire conversation-owned copies and links, delete unreferenced public-only bytes safely, and preserve independently authorized shared catalogue assets or canonical business attachments. Proposed default: treat raw voice audio as ephemeral; transcript text follows reviewed content policy. Existing admission/screening and disabled media settings stay intact. |
| Conversation summaries, structured continuity, search/retrieval/vector indexes or extracted annotations | Derived data inherits the provenance and earliest applicable source expiry; invalidate retrieval at expiry and remove affected derived rows, caches and index references. A summary cannot extend raw content life or reconstitute it. If no public index is admitted, do not add one for retention. |
| Back-office records and receipts | An intentionally filed CRM quote, its consent evidence and lawful audit/accounting or business records remain under their separately approved App and Core retention/authorization policy. Retain only needed structured quote continuity for the authorized requester and approved relationship, not arbitrary visitor history. No staff record/report deletion by this sweep. |
| Backups, logs and external processor copies | Review actual databases, object stores, replica/snapshot/backup and model/channel provider terms. Minimize logged and exported content; no raw visitor content in sweep logs. Bound backup life by approved natural expiry and reapply recorded expiry/deletion decisions on restore before serving. Provider retention and deletion capabilities must be established separately; Core cannot guarantee deletion from an unqualified provider. |

For an expired/new conversation, return a truthful new-session or limited
continuity experience. Ask again for necessary unretained fields or show only
an independently permitted structured result of the prior quote. Do not
recreate deleted prose from summaries, attachments, index, caches or
another visitor's context. A phone number, returning browser or prior
conversation identifier does not by itself authorize access to a historical
business record. Ordinary authorized staff access to an independently filed
quote and receipt is unchanged.

A legal/compliance or operational hold is an exceptional independently
authorized policy decision for a named scope, category, reason and reviewed
duration. Hold only the necessary artifacts, record the hold and its release,
and restrict access and disclosure under current authority; no blanket
conversation renewal or suspension of ordinary public admission limits.
When the hold expires or is explicitly released, resume the applicable
cleanup. Any statutory/contractual requirement and actual deletion
obligation needs an authorized owner's documented determination.

## Bounded, auditable maintenance

Use a separately reviewed public-retention lifecycle, rather than a broad
private Harness purge. Build a complete inventory and non-mutating candidate
readback first. The eventual sweep must run with least-scope service
authority for the reviewed public-provenance data only, select due records
in bounded resumable batches, enforce workspace/channel and record ownership,
recheck policy/cutoff, holds, references and current work at the effect
boundary, and stop on ambiguity or inconsistent ownership. Repeated batches
and recovery must be idempotent; no available shared blob, internal history,
or separately governed business record is eligible solely by association
with a public agent.

Bound batch size, transaction duration, backlog, storage/CPU, worker
concurrency and fair tenant scheduling. Keep admission, inference and
unrelated office workloads responsive during maintenance. Prevent new
writes or reindexing from resurrecting expired content, reconcile incomplete
cleanup and direct unresolved conditions to an authorized operator. Define
separate retrieval invalidation and physical completion status; alert on
backlog/lag, missing ownership, dependent-store error or prolonged failure
without claiming that inaccessible means physically removed.

Record only minimal scoped opaque identifiers/aggregate counts, category,
policy version, cutoff or eligibility reason, hold status, disposition,
batch correlation, authorized service actor and operational outcome. Do not
include original plaintext prompts, replies, summaries, transcript snippets,
audio, secrets or unnecessary contact details in sweep diagnostics.
Retain the minimal deletion/expiry decision evidence under its own governed
retention, sufficient for restore reconciliation without restoring content.
Review storage/backup retention and restore behavior: backup expiry occurs
under the approved schedule; a restored candidate must reapply elapsed
expiry/deletion decisions and confirm derived copies stay unavailable before
any visitor history is served. A failed sweep or restore is not authority
to retain or expose stale visitor context.

## Public launch acceptance

These are **required future qualification scenarios**, not tests or deletion
operations performed by this document. First implement and review the
policy/store inventory in an isolated synthetic candidate; run actual
supported public connector journeys only after their channel, hosting,
identity and permission gates are approved.

| Scenario | Required observed evidence |
|---|---|
| Inactivity and absolute expiry | Synthetic inactive visitor and regularly returning visitor each expire on the correct reviewed deadline. Duplicates, retries and maintenance do not renew old history. Actual read/retrieval gates reject expired content; storage inventory verifies cleanup completion. |
| Flag change and scope | Previously public conversations continue cleanup after Public is disabled. Turning Public on does not reclassify or mutate pre-existing signed-in/internal history. Separate profiles, tenants, visitors and connector generations remain isolated. Ambiguous provenance is reported, not deleted. |
| Returning and new contact | Resume only authorized unexpired context; after expiry/new conversation, request needed details and never reveal old raw content. A prior filed synthetic quote is accessible only by its independently authorized business workflow; separate contact receives no disclosure. |
| Category, assets and derived data | Verify due message/summary/attachment/audio/transcript/index copies and associated references across actual admitted stores; shared approved assets and back-office records/audit receipts remain intact. No plaintext in sweep logs. |
| Authorized hold and revocation | Approved specific hold prevents its scoped physical deletion without exposing retained data or renewing other public content. Release resumes eligibility. Channel/profile revocation stops access while continuing ordinary cleanup. |
| Normal retry and recovery | Interrupted or partially failed sweep resumes without repeat side effects, leaks or undeclared deletion. Uncertain accepted turn never yields speculative duplicate filing. Expiry/dedupe and operation receipt lifecycles stay distinct. |
| Restore and backup | Verify natural backup expiry policy and synthetic restored store reapplication of deletion/expired-state decisions before publication; expired content and derived copies remain unavailable, authorized staff/other records are intact. |
| Scale and bursts | Seed at least 10,000 synthetic histories with varied age, volume, activity, held and nonpublic records, several scopes and representative normal traffic bursts. Measure backlog, due/completed counts including copy reconciliation, lag, disk/CPU, batch/transaction times and p50/p95 chat/read latency during sweep and recovery vs baseline. Record burst mix, model/provider, store, concurrency and scope; establish owner-approved limits and show actual isolation and completion. No automatic capacity claim. |

Operator/owner approval of exact TTLs, store inventory, expiry and restore
semantics, hold policy, backup/provider terms and measurable resource
thresholds is required **before enabling a public channel**. This is an
independent public-only launch gate, not a new prerequisite for an isolated
authorized signed-in synthetic Tris quote/receipt proof. Existing publication, channel admission and per-profile permissions remain
unchanged. This plan authorizes no production cleanup, legacy data migration,
live operation or permission grant.
