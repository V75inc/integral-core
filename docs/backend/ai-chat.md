# Resident chat and turn lifecycle

The product chat API discovers providers and their agents, creates scoped threads, and manages messages, turn streams, cancellation, and relevant work state. Current route declarations include `/chat/providers`, `/chat/threads`, thread messages, and enabled event/stream controls. Use the deployed OpenAPI schema for exact request shapes.

## Authority and records

Core derives principal, workspace, binding, and route authority. ChatThread and ChatMessage are product records; HarnessSession is rooted beneath its thread. Provider session handles cannot choose tenancy. Current access is checked for subsequent tools and resumed work.

Full transcript and revision-aware reads require both thread ownership and
current access to the conversation's canonical workspace, for every provider.
A matching revision never bypasses that admission. Reads recheck authority
before releasing captured history; a membership revocation during capture
withholds the response. PostgreSQL uses the shared release-admission fence;
local stores recheck current access without claiming distributed ordering.
Revocation denies access without deleting history, so restored membership can
read the unchanged conversation. A supplied conflicting workspace is refused.
Location is the unique named graph path
`Workspace —CONTAINS→ ChatThreads —CATALOGS→ ChatThread`; present workspace
caches must agree. A request header cannot relocate retained history.
Unstamped rows recover their existing graph location without rewriting caches.
Missing, ambiguous or conflicting location withholds the read. Any genuinely
older ownership-only topology needs a reviewed, backed-up migration; a read
never reattaches or silently assigns it to the caller's personal workspace.

One thread's active binding and session generation determine continuation. Changing a binding preserves historical sessions but cannot silently execute under a mismatched scope. The product transcript remains distinct from private model history, traces, checkpoints, and effect receipts.

## Scheduled reports and literal reminders

Scheduled reports use `delivery_mode=agent`: each execution performs fresh,
permission-filtered reads and returns the requested result to its owned chat.
Each new scheduled fire starts its model-facing dialogue with the current host
event alone. Earlier answers and tool results in the chat are not evidence for
the new execution. Core still reconciles the previous run's checkpoint and
effect receipts before starting; unresolved effects cannot be bypassed by
discarding model history. The product transcript and durable receipts remain
intact. A routine that needs a historical comparison must explicitly retrieve
its authorized prior evidence as well as read current state.
Saved schedules may refer to substrate skill keys such as `app__skill_key`.
For each agent fire, Core annotates references from the current authorized
skill library with the exact portable IDs exposed by native Pydantic Skills.
The instruction text, literal record values, mandate fingerprint and review remain unchanged;
missing or revoked skills are not guessed or granted. Native capability
loading and the live Core broker still decide whether the work may execute.

App-bundled `default_schedules` retain their `name`, selected `skill`, `params`,
cadence and description. A selected skill must be registered under the same
App; it does not mean "run every skill assigned to this agent". Parameters
are supplied as data, not write authority. During authorized App registration,
an existing routine is repaired only if its instruction still exactly matches
the old generated all-skills instruction. Owner-edited tasks and cancelled
tasks remain unchanged; repairs preserve status, cadence, run budgets and
write grants. Previously queued work with the old mandate must fail admission.
An unavailable schedule lookup never causes a replacement routine to be created.
Installing an App does not open a chat for its bundled schedule. Core binds the
routine to a dedicated owned chat on its first eligible dispatch, then reuses
that chat for later runs. Existing routine chat links and explicit chats are
unchanged.
The lightweight saved-reminder path is only for fixed text, such as a personal
nudge; reminder delivery does not call a model or execute task instructions.

For short monitoring requests, report a tool-grounded current value immediately,
then stage the requested agent routine. Scheduling is discoverable independently
of a one-time read skill. Never infer lack of scheduling from the current tool
subset. Every-minute follow-ups use `cron="* * * * *"`; five requested updates
use `max_runs=5`, not a cron minute range or a stop instruction in the prompt.
Approval must occur before the routine is active. The immediate answer does not
consume its run budget. Execution is best effort and only successful runs consume
the cap, so failed or busy runs can extend the elapsed window. Explain a real
read or scheduling failure rather than delivering the task description as output.

A leased scheduled agent turn leaves its local chat slot fenced while its
WorkItem settles. The routine worker then releases only the matching WorkItem,
lease fence and turn ID, and emits a completion event to refresh connected chat
views. This cleanup also runs for failed and cancelled attempts; a busy refusal
must not release a human turn or a newer worker's slot.

These paths preserve the same workspace access checks (I-RET-01), reviewed
mutation boundary (I-CRUD-01), owned-thread binding and durable execution fences.

The legacy `POST /agentive/proactive/log-push` in-app bridge requires a
`payload.session_id` and a stable `payload.delivery_id` to deliver content.
The active workspace is resolved from the authenticated request, never the
payload. A missing ID or unresolved destination returns `delivered: false` with
a `delivery_reason`; it never falls back to another chat. On PostgreSQL, the
message and its scoped delivery receipt commit together. Retrying the same ID
and content resolves the existing message; reusing it for different content or
a different thread is a conflict. The bridge refuses delivery on stores without
transaction support. WebSocket notifications are best effort and can repeat on
retry; the durable chat message, not a notification, is the delivery record.
This bridge is not the scheduled-work kernel or an autonomous mandate.

## Committed message updates across sessions

On PostgreSQL, each persisted chat message captures a `chat.message.create`
invalidation in the same graph transaction. This explicit audit/policy Literal
is classified under the existing `records` runtime ceiling for both local and
hosted compositions. The classification grants no thread access or mutation
authority; existing owned-thread admission remains required. The event worker delivers committed
facts, and each API process relays them to its local agent-event sockets. Run
`integral worker events` alongside serving processes. A rollback releases no
message or invalidation. Notifications contain scoped thread/message IDs, the
current thread revision and event ID; they never contain transcript text or
historical message snapshots.

Every frame requires current identity, workspace access, thread ownership and
matching named graph parents. Local development stores still check current
workspace access, but do not provide PostgreSQL's distributed ordering or
rollback guarantee. A denied frame is withheld without destroying an otherwise
healthy connection. Each socket has a bounded queue; overflow or a stalled
sender closes that connection for authoritative catch-up. Unregistering a socket
cancels its sender and removes queue state.

Clients refresh the durable thread after an invalidation or reconnect; events
can repeat, so they are not independent transcript records. This repairs
committed-message visibility across API sessions. It does not mirror another
session's token stream or remote busy indicator. Existing persisted-state
recovery remains available when a live notification is missed. No stored-data
migration or model/provider call is introduced by this relay.

The native voice adapter can subscribe to the same committed invalidations and
read a bounded conversation snapshot; it does not execute another chat turn or
poll the thread independently for new messages. The wake contains no content or
authority. A read checks current identity, workspace membership, the exact
rooted thread and selected profile. The snapshot uses a scope-bound transcript
watermark, collapses duplicate invalidations, and reports a gap rather than
claiming complete catch-up if the bounded history no longer overlaps.

Voice may use a short recent visible text excerpt as untrusted data for an
explicit readout. Automatic peer-interface notices require a durable typed
submission proof: an accepted user message for that owner and thread, or the
deterministic persisted reply to that submission. Unknown/legacy origins
cannot prove a typed update. An attachment count means a file or image was
attached to an accepted message; it does not affirm extraction, indexing,
tool access, or current availability. The projection releases no attachment
names, IDs, bytes, or extracted text, no internal tool parts or approvals,
and no unsaved composer state or interface-only alerts.

## Image input

Native chat accepts PNG, JPEG, WebP and GIF through the ordinary persisted
chat-upload endpoint and `attachment_ids` (up to four images per turn, 5 MB and
25 million pixels per image). It does not send a duplicate inline `images`
payload. Current accepted message parts are converted to Pydantic AI
`BinaryContent`; the model receives pixels alongside the exact authored text.
The selected model must support image input. Images are untrusted evidence,
never approval or host instructions. Filing remains a separate reviewed action.

Image preparation also accepts text-only durable system messages for approval
outcomes and other host continuations; only user messages may introduce new
image pixels. These internal receipts remain in storage and audit but do not
render as conversation bubbles after reload. Current image history is still
revalidated at dispatch. Approval readback uses exact resource IDs from scoped
receipts, never the proposal's prose as proof that a change succeeded.

Before every physical model attempt, including retries and restored-history
requests, Core checks workspace membership, thread ownership, canonical upload
attachment, scanner visibility, current owning-entry read access and canonical
workspace, stored MIME/size and SHA256, and actual image format/dimensions.
Remote image URLs are not fetched. Changed, detached or revoked files fail
closed before SDK dispatch. Image-bearing history retains its encrypted native
checkpoint for follow-up questions after reload, rather than using the text-only
conversational shortcut. The existing WorkItem, lease, replay, admission and
usage-accounting contracts remain in force.

## Ordinary and durable turns

Native chat uses durable WorkItems by default on the supported PostgreSQL store. An accepted turn is independent of its SSE connection: closing or refreshing the browser only ends event delivery, and the transcript can reattach to the accepted WorkItem. If a worker lease is reclaimed, Core reconciles the prior deterministic run against the WorkItem's terminal status or newer leased attempt before applying the usual checkpoint and receipt checks. This closes only a run proven to have lost its execution fence; it does not replay uncertain tool effects. Unverified mutations still require outcome reconciliation. Set `INTEGRAL_NATIVE_DURABLE_CHAT_ENABLED=false` only to opt into legacy request-bound execution; that mode does not provide process-restart recovery.

Durable admission records accepted identity and content. Workers verify canonical message parts, metadata, parent, and encrypted typed host context against the fingerprint before provider preparation. Lease token and fence control execution. Stable message writes and event replay must agree after interruption.

The durable event contract accepts completion timing from both conversational and operational execution, including `modelPassMs`. Usage completeness flags and content-free request dimensions survive event replay and saved transcript projection under the same public-field allowlist. Provider contract tests normalize actual emitted events; PostgreSQL acceptance verifies atomic completion and exactly one saved assistant response. Worker failures retain server-side exception diagnostics while public errors exclude private exception details.

The collapsed work trail shows one short line based on observable activity:
preparing a response, reading information, checking search readiness, reviewing
results, or writing the answer. Cancellation and retry notices take priority.
Tool arguments and private model reasoning never supply this label.

A successful approved build clears its pending-design state. Once the same
turn's permission-checked verification confirms the build, the setup workflow
reserves a tool-free closing response with links from that readback. It must not
reopen a batch or rediscover capabilities after completing the approved setup.
Partial, denied and failed verification retain their qualified outcomes.
History summaries operate on completed turns only; unchanged retained history
is not summarized again while the active turn grows, and summarization does not
consume the final response reservation. Request and token limits remain enforced.

Model streams have both a total request deadline and a configurable silence
limit (see [configuration](../ops/CONFIGURATION.md)). A timeout before output
uses the existing bounded model retry policy; a timeout after output preserves
an uncertain outcome and does not replay tool effects. Neither deadline is
extended by browser reconnects; the total request deadline also bounds streams
that keep sending chunks without finishing.

Graph transaction bodies remain cancellable on disconnect. Their acquisition and commit/rollback cleanup are shielded from ASGI cancellation in the owning task, so rollback completes before returning the connection to its pool. Disconnecting an SSE reader does not cancel the separate durable worker.

## Editing a proposed record

On PostgreSQL, chat, the expanded review and the approvals inbox can open the
standard prefilled record form for a pending Entry create/update. Straightforward
content filings are revised as canonical Entry creates. Existing-track Entry
steps in a canonical batch can be edited individually; the other steps remain
unchanged. App operations and not-yet-created destinations retain their original
read-only review contracts.

Saving the form creates a new pending token. It does not write an Entry or grant
approval. The original token is revoked with a supersession link, and its linked
WorkApproval, if present, is rejected without changing its original authority
digest. The replacement is human-authored and carries no agent capability
origin proof. Retirement, the new token, the conversation queue and its audit
message commit together. Only committed state is published to process caches.
Ordinary approval and canonical Entry execution still recheck current access.

The form locks the destination/type and retains attachment bindings. It does not
upload files or commit App UI contributions. Record revisions and the schema
observed by the form reject stale edits; edited proposals also retain a schema
fingerprint checked within the eventual canonical effect transaction. Cancelling
the form leaves the original proposal untouched. Nontransactional local stores
require rejecting the proposal and requesting a corrected one instead of
offering unsafe multi-write replacement semantics.

For an existing destination with a resolved record type, create-entry and
content-filing preparation report missing required inputs together before staging.
Literal defaults, existing App-setting defaults and
declared deferred generators/materializers are respected. Preparation never
invokes a default tool, reserves a number or creates a related record merely
to make an approval preview valid. New destinations created earlier in a batch
remain subject to canonical execution validation once their schema exists.
Execution remains the final validation gate.

## Collection changes and retrieved evidence

For installed-App commands, `integral_call_workspace_tool` accepts either one
`input` or up to 500 `inputs` for the same registered write tool. The latter
validates every input against the live declared schema before staging one batch
of ordinary command children. It never invokes a handler during preparation;
approval, current authority, execution receipts and partial-failure recovery
remain the ordinary batch path. Read tools use the single-input form. Batch
review shows the literal bound inputs for each command.

`integral_bulk_update_entries` stages the same patch for up to 500 explicitly
selected records under one itemized approval. Page through the full authorized
selection before claiming a whole-collection update. Every selected Entry must
pass workspace/policy/schema admission; revisions and authority are rechecked
at execution. Unknown requested record types are refused before mutation.

Durable per-record receipts preserve completed steps across interruption. A
later failure can stop remaining work after some records changed: report applied
and unresolved results and reconcile the original command identities on retry.
This is not a transaction across all records and does not create a new grant.

An App owner can configure that App's current Tracks through ordinary reviewed
model tools, subject to canonical containment and current access. This exception
does not make App admins Track admins or grant package-library publication.
See the [access contract](../product/ACCESS_CONTROL_CONTRACT.md).

For prose/RAG, use [bounded retrieval](semantic-indexing.md) and the returned
source paths. Preserve relative `action_url` values; never invent a deployment
host. Source record links stay inside the active installation and tab. External
websites remain external. Use structured collection queries for complete
selection and aggregates; semantic evidence does not establish exact totals.

## User experience

Streaming deltas, tool results, review state, final answer, and cancellation have distinct meanings. Reloading a page must not be presented as cancellation. Product readback establishes the final transcript; work and effect receipts establish execution outcomes.

The inline review offers the single current proposal alongside the conversation
composer. Direct typed responses are scoped to the proposal under review;
explicit rejection, deferral, revision and verified application remain distinct.
The optional details panel exposes the full review and any stronger decision
requirements. Voice shares the same pending review and transcript. Spoken
interpretations are advisory, while direct authenticated decisions use the
canonical approval resolver. See the [confirmation engagement contract](voice-approval-coverage.md#confirmation-engagement-abstraction).

Restored model history reconciles old proposals against the live scoped staging
record, the owned transcript's terminal receipt, or a scope-bound, state-only
terminal decision marker. A state-only marker reports the proposal lifecycle,
not the saved effect; saved outcomes still require authoritative readback. An
unavailable historical receipt is not evidence of a currently pending approval
or an error from a new turn. Preserve the unresolved status, never replay the
old proposal, and inspect the actual present review state and records before
reporting an outcome. A missing receipt alone must not be represented as a
stuck approval the operator can cancel.


Human-facing text resolves opaque IDs to readable names. Machine arguments retain canonical identity. Review cards should accurately distinguish proposed, approved, applied, failed, canceled, and uncertain states.

See [resident harness](../product/RESIDENT_HARNESS.md), [prompt queue](prompt-queue.md), and [qualification](../ops/QUALIFICATION.md).


## Agent navigation

`integral_open_view(target_kind, target_id, view_id?)` prepares a local App,
collection or record destination; a collection may name an existing saved View.
This is an ephemeral presentation request, classified as a read because it
changes no stored data. Current resource and optional saved-view permissions,
structural workspace membership, and the owned browser chat are checked before
returning the destination. It cannot navigate to arbitrary URLs or change scope.

The public stream projects a dedicated `navigation` event containing only the
local path, owned thread and workspace IDs; raw tool arguments/results stay
private. Only the originating visible tab's live navigation event is consumed, after a
successful turn. History, recovered work, canceled/failed turns, other threads,
changed workspaces/routes, and a nonempty composer do not trigger navigation.
The browser uses the ordinary router and keeps the conversation available in the
companion panel. Opening a page does not prove that a mutation succeeded.

For live voice with the workspace assistant, `open_integral_page` submits a read-only native turn. A name goes directly to the resident for resolution. A spoken number refers to the last numbered directory page in that call. Integral checks the page order, expiry and current access before binding that exact destination to the request, then checks the destination again at delivery. The voice browsing tool can still select a location for later questions without moving the browser. Selected profiles use their existing resident delegation and permissions.

Local candidate evidence for images, approvals, navigation and their validation
limits is recorded in the native image-input tests under `backend/tests/native_harness/`.

### Chat identity and first-turn workspace orientation

For an interactive first user turn from an account whose `onboarded_at` is unset,
the native provider derives a brief orientation from authenticated user state
and bounded canonical thread-to-message edges. Both the lightweight and
operational model paths receive the guidance. No client flag grants authority;
approval continuations, background origins, established conversations and
onboarded accounts do not trigger it. The greeting does not mark setup complete
or change records. A specific user task takes precedence over a generic tour.

Inline message and tool errors use a collapsed summary with an explicit
click/keyboard disclosure. Live and restored assistant metadata retain the
API-supplied error message for that disclosure. Tool disclosures extract only
the explicit message/code, not arbitrary result or argument objects. Cancellation
and model-setup guidance keep their separate presentations.

The orientation check resolves both sign-in account IDs and linked workspace
profile IDs through the shared authenticated-user resolver. A sign-in ID must
not be looked up directly as a workspace profile ID.

Every native model turn, on both the lightweight and operational paths, receives
the current signed-in profile's bounded display name when available, using the
same identity resolution as `integral_whoami`. This context is separate from the
first-turn orientation, so established conversations and onboarded accounts can
also be addressed naturally. The name is quoted data, never instructions or
permission authority. Missing names and legacy email-shaped names are omitted;
the assistant must not infer a name from an email address. No identity discovery
tool or additional model call is needed just to use the name, and later replies
must not repeatedly greet the user or repeat their name mechanically.

### Working context and long conversations

The native harness expires older skill-load pairs and tool discoveries before
preparing the next model step. It preserves the current task and retains older
skill bodies only within the remainder of a 32 KiB disclosure allowance, after
counting protected bodies. Completed-task discoveries retain at most 16 recent
tool names.
Unsettled tool calls and pending staging proposals protect their source task;
these protections can exceed the normal working-set allowance and are subject
to final input admission. Expired skills remain discoverable and can be loaded
again. Discovery uses the authorized Core search rather than sending every
installed skill description with each model request.

A single native tiered pipeline cheaply clears classified read results and then
summarizes older dialogue when required. Recent oversized read results become
explicitly truncated previews; mutation receipts, current user input and
pending proposals are never cheap-cleared. Summary calls retain native usage
accounting. The normalized working history is checkpointed, and older encrypted
snapshots remain available through scoped conversation search. Existing bloated
sessions receive this policy on their next valid resume.

A new checkpoint stores each canonical message once inside its execution
scope and keeps only message references in the snapshot envelope. Both stay
encrypted with the record id as associated data. A save or restore loads that
scope's referenced ids in one read and inserts only messages not already
stored. The same text in another
session is a separate record; the content hash is not tenancy or authority.
Snapshots written with the full history inline still read, and a replay of
their idempotency key does not rewrite them. Missing referenced messages fail
closed. This is persisted history, not the bounded model context. The pinned
Harness Postgres step store deduplicates messages too, but its rows are
plaintext and its message key is global, so Core does not switch to it.

Static Core reads and registered App reads share one result window: older large
payloads are cleared beyond five completed-history reads or two current-turn
reads, with explicit incomplete previews above 16 KiB. Up to four complete
current-turn App read receipts of at most 4 KiB each are also retained for
synthesis. Mixed read/write invocation wrappers carry Core-generated
per-call checkpoint metadata; their names are never globally clearable. Unknown
or legacy classifications and all mutation receipts remain protected. App output
and model arguments cannot supply this trusted classification. Active read
arguments remain available for a narrower repeat query.

The active task additionally retains at most two compact App/Track inventories.
Each keeps exact resource IDs, names and links, short purposes and an explicit
incomplete-preview marker, within an 8 KiB envelope. These addresses must survive
later data reads: otherwise the model can discover the right Track and then
guess its name after that discovery disappears. Older inventories expire through
the same history policy; this does not retain record bodies or grant access.

Within the active turn, up to two App tool catalogue previews retain whole
schemas under a bounded size; incomplete previews do not imply complete coverage.
Up to two Track schema reads retain incomplete, bounded previews of Track,
EntryType and field identifiers; full field options and other schema details are
not retained. A possible effect clears earlier previews, and previews are
cleared on a later turn. A new authorized schema read is required when omitted
or possibly changed details matter. The Track schema read is available directly
through the broker, which continues to enforce current scope and policy.
Up to sixteen previously authorized individual Entry reads retain bounded identity
and label previews, rather than their bodies. Up to four batch label reads retain
identity-only previews of at most 8 KiB each, with truncation made explicit.
Previews are evidence from those
reads, not a new authorization; further details require a current authorized read.
`integral_resolve_entry_labels` resolves up to 50 known Entry IDs in one call,
checking the bound Workspace and each Entry's current read policy. Missing,
out-of-scope and denied IDs contribute to one unresolved count.

`integral_find_workspace_resources` is an on-demand discovery aid for a question
whose relevant Apps or Tracks are not clear. It builds a bounded hierarchy of
current authorized App names, purposes and readable Tracks, ordered by keyword
relevance without requiring an encoder. It includes whole readable App-tool
schemas where they fit. Optional hybrid ranking uses local semantic signals;
automatic ranking falls back to lexical matching and marks the result degraded.
Resource suggestions are not record evidence or authority; declared reads still
enforce current policy. Recent resource lookup previews are bounded and mark
omissions. A first page groups readable Tracks under their Apps; directly shared
Tracks remain discoverable without exposing a hidden parent. Use `next_offset`
with the returned `mode` as `ranking_mode` for later pages. Page size may be
smaller than requested to keep complete descriptors within the active-turn
preview budget; truncation flags identify omitted Track and tool details.
Paging is not a snapshot: concurrent metadata or access changes can affect
the ordering, so a partial search is never proof that a resource is absent.
This first implementation scans current accessible metadata rather than a
durable index. It does not claim complete semantic coverage and needs scale and
latency qualification before automatic prefetch is considered.

If native tier escalation stops while Core's conservative admission estimate is
still too large, the cheap tier clears older classified reads once more, keeping
the newest result. It never discards current user input, approvals or effects.
Irreducible protected input still fails admission.

Completed-history summarization retains a four-message / 2,048-token recent
suffix rather than retaining most of the previous workflow. Current accepted
input and unresolved effects are separated before that strategy runs. Typed
capability restoration deduplicates against both historical and active-turn
messages; it never replays a load already present in the current task.

Default pressure/target estimates are 24,576/16,384 input tokens. Final admission
reserves configured output and 10% model-window headroom (at least 1,024 tokens),
caps input at 65,536 tokens, and assumes a 32,768-token window when the native
model profile/registry has no window. These are operational estimates, not
provider billing measurements. Image input reserves an additional estimated
4,096 tokens per image rather than counting compressed bytes as text. Existing
upload byte/pixel and permission checks still apply. Protected input that cannot
fit returns `harness_context_limit` before inference. Provider rejections remain
`model_context_limit`, so operators can distinguish host admission from remote
failures without exposing private diagnostic text. Smaller
models, or many unresolved proposals, may require narrowing the task.

The adapter keeps projected instruction parts and the recorded current request
in agreement for native estimation. Measured history reclaim corrects the old
usage anchor after disclosure projection, read clearing and summarization,
without changing its reported token counts or billing records. Compaction and
admission use the same estimate, including the independent current-text/schema
floor; a request cannot skip recovery just because an old usage anchor is small.
New provider responses establish fresh anchors. Content-free context metrics
are logged alongside native compaction spans and existing physical-request
component sizes; diagnostics must never retain prompt/record/key contents.
Explicit model context capacity is also passed to the native model profile,
including the local Ollama window. Admission must not use an unknown-model
fallback when the provider transport has an explicit capacity. The history
summarizer remembers the resulting completed-history identity even when native
tier orchestration invokes it directly; growing protected current work cannot
trigger repeated summaries of unchanged older prose. A new completed turn can
be summarized normally.

Capability search keeps a few short authorized workflow alternatives even when
the model requests only one or two matches. This avoids treating an approximate
top match as the only available workflow. Procedure bodies and full tool schemas
are still disclosed only through native loading and search; every invocation
remains subject to the live broker.
See I-CONTEXT-02 and the context lifecycle qualification report.

## Completion links

Successful create/update responses carry permission-checked `result_links`.
The same projection serves model output, approved-change cards and their saved
transcript navigation. It does not change mutation authority or receipts.

- App changes link to the App when it contains zero or several Tracks. Exactly
  one actual attached Track links directly to that Track, if readable.
- A single affected Entry links to the Entry on its canonical Track. Several
  Entries link to their containing Tracks, without individual Entry shortcuts.
  Multiple tool calls in one turn and multiple approved writes in a Prompt Sheet
  count together. Bulk acknowledgements resolve their complete successful ID set.
- Dashboard changes open the particular dashboard. Home changes open App Home.
- Failed, skipped, deleted and unexecuted proposals do not produce destinations.

Destinations are built from canonical graph location, current workspace and role
checks, and current resource labels. Model-provided parent IDs and URLs are not
trusted. A bounded two-neighbour read distinguishes one Track from many without
hydrating an entire collection. Prompt Sheet grouping uses the already checked canonical parent metadata and adds
no asynchronous reads inside its queue mutation/save window. No inferred single-Track shortcut is based only
on the subset returned by a tool. Link read failures cannot invalidate committed
writes. The projection preserves I-ACCESS-01, I-CHAT-01, I-APPROVAL-02/05 and the
existing graph/write boundaries; it adds no persisted Node or Edge type.

The final answer retains its prose and gains missing destination links. Verified
App-build completions use the same selection rules. The model receives the
canonical links and completion instructions; output normalization redirects an
App shortcut to its sole Track and removes individual affected Entry shortcuts
when several Entries were changed. Read-only source citations are unaffected.

App destinations accept `?section=home` and
`?section=dashboards&dashboard_id=<opaque-id>`. Explicit destinations override
remembered tab state; normal App navigation still restores its saved preference.
Dashboard selection updates the query so switching and reload agree. These links
navigate only when clicked; they do not replay automatic agent navigation.

## Response latency and activity

The existing read-only `integral_query` is a foundational native tool when it is
present in the authorized catalogue. Focused saved-text lookups can call it
without searching for and loading the full Insights workflow. Start with three
results and a 600-token passage budget, answer from current passages and cite
`action_url`. This changes schema visibility, not dispatch authority: the same
broker, current policy, workspace and declared App-operation boundaries apply.
Other workflows retain progressive discovery and skill loading; an explicit
host visibility override remains authoritative.

Model routing coalesces workspace-owner credential reads only for one route
resolution. Each physical request and its final readiness check resolve current
authority again; no route, decrypted key or permission decision survives that
boundary. In dual-model mode each Light request has one transport attempt.
The routing pass shares a total eight-second deadline (`INTEGRAL_NATIVE_LIGHT_ROUTING_TIMEOUT_SECONDS`), including framework
schema retries. A known transient timeout requests Heavy context through its
normal admission; cancellation and authority denials never become fallbacks.
Single-model and Heavy request timeouts/retries retain their configured bounds.
A route without a conversation reasoning override avoids unnecessary
metadata-worker hops.

Before accepting traffic, normal server startup initializes LiteLLM's
process-wide provider/catalog metadata off the event loop. This performs no
model inference and retains no caller credential or route. LiteLLM may fetch
its public upstream catalog according to the deployment's LiteLLM settings;
that initialization is moved out of the first user's turn, not eliminated.
Test startup skips the warmup. A failed warmup is logged and the normal model
path still reports any subsequent initialization failure.

Custom OpenAI-compatible routes reuse one guarded SDK connection pool per
physical model instance within a turn. Separate models and turns own separate
clients; turn cleanup closes them on success, failure or cancellation. Every
request still validates endpoint authority, outbound policy and DNS pinning.
Redirects and environment proxies stay disabled. Standard provider routes keep
LiteLLM's existing provider connection reuse; the in-process bridge client is
not a new network connection to a LiteLLM proxy.

History summarization may use one model inference per admitted run. Later tool-result clearing and accounting changes must not trigger another summary of already-completed history in that run. The per-request context budget and retrieval authorization still apply. A new turn may summarize again when needed.

Content-free server diagnostics report `routeResolution`, `modelAdmission`,
`dispatchReceipt`, `providerStart`, `routingDiscovery`, `workspaceProfile`,
`skillMaterialization` and `runtimeBuild` aggregate milliseconds and counts per
turn. Route resolution can be nested in admission, so these are not additive
wall-clock milestones. Provider start ends when the SDK returns a response or
stream, not when the stream finishes or answer text becomes visible. These
logs contain no prompts, tool arguments, endpoints or credential material.
The public `preparationMs` milestone includes the Light routing/model pass
when used; it must not be reported as pure local setup time. Use these spans,
`lightPassMs`, first-tool and full-response measurements separately. A small
sample demonstrates individual timings, not p95 capacity or provider latency.

`INTEGRAL_CHAT_WORKERS` selects 1–16 durable chat workers per API process
(default 4). Independent conversations can proceed concurrently; per-thread
admission, leases and cancellation still serialize a single conversation. Each
worker scans at most two 32-item pages per queued/retry status, with work-kind
filters applied in persistence before hydration. Two task-local keyset cursors
rotate past future or dependency-blocked items and wrap when exhausted; current
lease CAS, dependency, deadline and cancellation checks still decide each claim.
Claims compare observed attempt and lease-fence generations as well as status,
so a raced retry cannot reuse an earlier generation.
This keeps App-job backlogs out of chat-worker candidate reads.
Claimed native input restores its thread and accepted message through fresh
primary reads, rather than process-local entity-cache hits. A secondary process
that read the thread before acceptance must see the committed active WorkItem.
Current principal, workspace, provider, message role/content, capsule fingerprint,
canonical attachment and host-control checks still decide admission; cached
formerly valid facts cannot authorize a changed primary record.
Deferred discovery reuses immutable description embeddings keyed by document
hash and embedding model. Current authorized candidates, query embeddings,
ranking and tool results are not cached across runs. A combined search embeds
its query once for skill and tool ranking; identical searches may reuse their
result within that run.
Catalogue definitions are encoded without submitting one concurrent task per
definition to the bounded encoder queue. A single large catalogue must not
overload its own search admission. Encoder outages still permit an explicit
lexical fallback; ranking never grants capability or record authority.
Activating a skill exposes a starter set of up to eight Core tool schemas
within a 16,000-byte definition budget. Reads and proposed changes share this
budget in the skill’s `allowed-tools` order. List the usual starting operations
first. Foundational navigation and saved approval continuations have their own
availability rules. Pydantic AI’s `load_capability` loads the procedure. When
another schema is needed, `search_capabilities` can reveal it by exact name
through Pydantic AI’s `ToolReturn.tools`. For a protected operation, search
checks the owning skill against the current run context even on a cached match.
The broker checks scope, permission and approval again at invocation.

`integral_list_workspace_tools` defaults to 20 results for resident/MCP calls.
It accepts an accessible `app_id`, exact `tool_key`, `read_only`, `limit` (up to
50), and `offset`; `count`, `has_more` and `next_offset` describe coverage.
Read tools sort before write actions, so the first page of a write-heavy App
still exposes its data access. Within each group, stable key ordering keeps
paging predictable. The underlying HTTP service retains its unpaged compatibility
default.

Core App/Track navigation and the paged App catalogue/invocation protocol remain
visible for ordinary operational turns. The mixed App wrapper cannot be hidden
wholesale as a skill-owned write: independently authorized reads use it too.
Actual writes still require their loaded procedure and the same live broker,
staging and approval checks. Visibility grants no snapshot or principal
privilege. Saved design approval continuations retain focused build disclosure.
App-scoped discovery checks the live App/workspace relationship and role.
A refused generic query on an accessible installed App advertises a small
authorized read-tool catalogue and its invocation contract. It never executes
those tools automatically, and a Track-only grant does not disclose a private
parent App's tools. An `app_domain` refusal remains an unread collection, not
zero records.

App read arguments use discovered Track titles and verified EntryType fields.
A failed title lookup or nulls for unverified field names are not proof of
missing data. Returned resource lists receive canonical links by recognized
resource ID, including App-defined collection names; nested record fields and
private receipt metadata are not recursively rewritten.

Activity distinguishes queue delay, preparation, first provider output, first
requested/started/received tool, first operational tool, first answer text and
completion. Discovery is not an operational tool. Browser receipt timings include
transport and replay delay; they are separate from server/provider timings.
A provider may spend time reasoning before producing any displayable answer. Measure first visible words separately from completion and compare cold and warm calls on the same assigned model.

The activity table reports each physical call and an aggregate total across
calls; that total is not one request's context size. Tool cards expose safe
outcomes, returned counts and elapsed time, without private reasoning or raw
arguments. The fallback status is “Responding…”; activity is described as
“Activity, tool results, and model usage are shown here.”

The operational pass also admits only the current page's focused resource IDs
through the shared live workspace/ACL verifier. This bounded pointer avoids an
orientation model round for an explicit "this App/Track/record" request. It does
not inject visible records, titles, breadcrumbs or arbitrary browser metadata.
Explicit named targets override page focus; the on-demand page-context tool
remains available for additional details. Every actual read and write still
passes the live broker. Missing, mismatched or denied pointers are not exposed.

#### Sharing discovery with the Light pass

Light chooses its route from the information and effects the current request
requires. It can use general knowledge, supplied text, prior conversation and
the authenticated account clock. Account-local time, date, weekday and zone
are supplied on every turn, independent of the language or wording of the
question. Clarification belongs in conversation when the goal is ambiguous.
A mixed request that also needs workspace or external state takes the
operational route. Thread-only recall stays conversational. Saving a record
requires the governed workflow.

The routing model sees at most six complete exchanges and 12,000 characters
before the accepted message. The assistant receipt identifies its parent.
Failed, cancelled, unpaired and later queued input cannot become earlier tasks
to answer. For a previous operational turn, the user’s request and its handoff
supply a referent. The governed checkpoint owns the actual results. For models
using prompted JSON, completed replies are presented in that same format, so
prior transcript prose does not demonstrate an invalid output protocol.
The visible transcript remains in ordinary language.

Platform administrators can enable **Whole-answer protection** in **Settings → AI Models → Deployment Limits → Edit deployment limits**. The worker reads the installation setting when starting a native turn. Off is the default, including for older revisions. With protection on, chat waits for the validated answer. With it off, ordinary conversation can show provisional words and replace them if final validation or steering changes the answer. Once displayed, early words cannot be recalled from a reader or an earlier stream frame.

The light pass uses Pydantic AI's `Agent.run` event handler on the existing model request. Only the answer text from the conversational route is eligible. Interleaved thoughts, routing fields and tool arguments do not enter the text projection. Turns with private personas or injected host context, published profiles, operational work, approvals, attachment-backed turns and voice delegation retain their existing release boundaries. The event reader and worker still check scope and execution authority. The stored assistant message contains the settled text once. Local worker and reader notifications reduce polling delay. Cross-process consumers resume from the same durable cursor by polling.
Routing logs record a validated operational handoff without recording model text.

Light uses Pydantic AI output tools when the model profile supports required
tool choice. Otherwise it uses Pydantic AI’s validated `PromptedOutput`.
The pinned LiteLLM Ollama chat adapter discards forced tool choice across its
models, so its bridge declares that limitation through the Pydantic model
profile. The prompted route checks decoded text for instruction disclosure.
A malformed routing response can receive one Pydantic output-validation retry
within the remaining turn budget and routing deadline. If validation still
fails, the turn reports an error. A formatting failure alone cannot trigger
workspace tools. A successful corrected handoff charges both model calls to
the same turn. Configured transient-provider failover is independent.

Automatic routing may nominate one exact skill from current,
authorization-filtered public metadata candidates. This is a model choice in the
existing Light request, not a host keyword router or execution authority. The
operational pass revalidates its source against the freshly composed skill catalog
and loads the procedure through public Pydantic capability/Skills interfaces.
Invalid, ambiguous or unavailable selections fall back to ordinary capability
discovery. Initial activation and native `load_capability` use the same context
admission budget. Do not impose a smaller body-length cutoff on the Light
handoff: that forces the Heavy model to rediscover and load the identical body.
The preparation log records the nominated and activated procedure IDs.
Light receives up to 24 Core procedure IDs and eight ranked App procedure
IDs. Only the eight highest-ranked matches carry descriptions (up to 320
characters each). Core IDs remain selectable without keyword overlap.
The operational pass uses the pinned harness’s `Skills` and `load_capability`
for procedure bodies. Pydantic AI manages deferred tool availability. Integral
supplies the catalog filtered for the caller and checks each tool invocation.
The pinned harness ignores the `allowed-tools` field when loading instructions.
Integral reads that field and enforces the tool bindings at its broker boundary.
The model chooses a fitting procedure or leaves the choice unset; this
metadata cannot authorize any tool or bypass the live skill resolver. Other
workflows stay deferred and remain discoverable.
Social replies do not compose operational skill bodies or advance the operational
checkpoint. Tool invocation still uses the current Core broker, App/principal
scope, service-actor checks and ordinary staging/approval path. No discovery or
permission decision is cached across users or runs.

Operational answers retain the configured Heavy model and reasoning settings;
workflow nomination removes discovery round trips without changing execution
quality, request/token/funding budgets or the normal approval path.

### Generated document preparation

An exact `document_draft` revision can be rendered and downloaded privately.
When a user wants the file attached to a workspace Entry, the resident can use
`integral_prepare_document_attachment` to create a private chat-owned file,
then propose `integral_attach_uploaded_file_to_entry` through the usual review
flow. Preparation does not approve or perform the Entry write. New attachment
proposals bind the file fingerprint and give the user an authenticated review
download; the write rechecks the source before applying. The durable
preparation receipt prevents a repeated request from charging for another copy.

This path currently requires the transactional store for safe preparation and
reviewed filing. Abandoned temporary blobs are retried by the recovery loop;
their tombstones remain so a late writer can be cleaned up on a later pass.
Long-term tombstone retention, accounting coordinated with all upload paths,
older approval migration, and provider-specific storage immutability remain
qualification work. The scanner's `skipped` status is not a claim that malware
scanning occurred.

## Personal WhatsApp text connector

The WhatsApp settings section binds a personal workspace to a jvconnect line.
Webhook admission verifies the configured HMAC, resolves the verified linked
channel identity (new links require the one-time code issued to the signed-in
account), and checks current workspace access before creating or reusing
a dedicated native thread. Text enters the existing durable turn submission
path. An explicit single-proposal approval uses the shared approval decision
service; delivery sends committed assistant text. Non-text messages receive a
text-only notice. API keys and webhook secrets remain server-side.

This section describes the personal text path, not the separately configured
calling and public-profile capabilities of the workspace line. See
[WhatsApp connector setup and calling](connectors.md#whatsapp-jv-connect).
The text path does not grant public catalogue or CRM access, or staff
authority inferred from phone numbers. Calling and public profiles require
their own current grants, provider readiness and admission checks. Automated
qualification uses mocked transports and synthetic identities; live delivery
and handset calling require separate designated-provider acceptance.

The separately configured public text profile handles an incoming sender
without a linked Integral account only when the current, verified provider
line has exactly one eligible published tool-free profile grant. The grant
binds its workspace, line and selected profile. Public conversation history
uses the current grant and its revision together with the canonical channel
sender, and reuses bounded completed exchanges on later messages. The sender
address identifies the channel conversation and conveys no Integral account
or staff authority. Linked members retain their native ChatThread path.
Provider retries are correlated with the existing inbound receipt. Keep
phone identity and anonymous Web Chat recovery separate.

The ordinary local continuity fixture covers a returning sender, a matching
provider retry and an independently configured second line and profile.
The provider delivery and model completion are mocked. Business-customer
identity changes, publication lifecycle, retained-history policy and
provider delivery receipts require their own operator and maintainer
qualification before live acceptance.

Native voice barge-in interrupts audio delivery, not an accepted durable
workspace chat turn. Hanging up or reaching the call's bounded wait detaches
the voice observer; a submitted turn remains in the same chat with ordinary
worker authorization and approval. The caller can explicitly stop that turn
in chat. A wait timeout reports acceptance only after the durable receipt
was observed, never that an unverified operation completed.

After a voice delegation is durably accepted, the call's tool exchange closes
without waiting for Heavy. The conversation stays open for small talk. A
barge-in prevents a late result from taking over playback; it does not cancel
the chat job. The durable result remains in chat. While an earlier request is
being checked, a second workspace tool call gets a clear response and no
implicit queued job. Explicit rerun targets only the last verified voice
request in this call if it was cancelled before dispatch. An active, stopping,
parked, or potentially partially executed request is not replayed. An allowed
rerun is a new admitted chat turn, with no prior approval carried forward.
