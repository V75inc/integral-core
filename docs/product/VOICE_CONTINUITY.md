# Durable conversation continuity across calls

**Status:** engineering goal, open for qualification. The first implementation
slice is startup history for GPT-Live. A passing wire-contract fixture is
evidence for that slice, while completion requires the user journeys below on
real providers.

## Outcome

A person can discuss a topic, request work, end a call, continue in text or
leave Integral for a while, and resume in the same chat with another call.
The assistant uses the relevant previous discussion, knows the current state
of the associated work, and responds to a natural follow-up without requiring
the person to reconstruct the context. A change of voice model or provider
between calls preserves the same conversation and authorized resident work.
The experience is successful when a caller can ask what happened, clarify a
prior decision, or continue a task and receive an answer grounded in the same
canonical thread.

This extends the [shared conversation contract](../backend/voice-chat-conversation-contract.md),
[resident harness](RESIDENT_HARNESS.md) and
[voice-first operation](VOICE_FIRST_OPERATION.md). The latter's media and
delivery qualification remains independently required. Public visitor and
telephone admission retain their separate existing boundaries.

## Authority and lifecycle

- The canonical conversation is the authenticated principal's selected
  workspace, native ChatThread and profile. The chat transcript and
  source-linked working memory supply relevant, authorized, saved dialogue.
  Resolve scope at call admission and verify current authority on every
  protected read, action and delivery using existing services.
- The resident harness supplies committed requests, receipts, task state and
  verified outcomes. Preserve the actual admitted WorkItem identity through
  interruption, disconnect, task completion and later follow-ups. A call
  ending or a new provider session must not resubmit, approve, cancel or
  restart work by itself.
- Session-local media objects and cursors expire at hang-up. The next call
  reconstructs context from Integral, using fresh sources and current scope.
  The provider session ID, fork, transcript callback, generated speech and
  opaque provider history are not durable context or evidence of an effect.
- The active thread and route context remain separate. A previous page visit,
  selected record, directory cursor or attachment mention may be historical
  context. Current record details and attachment availability require a
  fresh authoritative read. No cross-thread, cross-workspace or cross-profile
  context is automatically supplied.
- An ordinary utterance may carry useful discussion without delegating work.
  Today it can be ephemeral. The target requires durable completed dialogue
  for substantive topic continuity, including between voice and text. Design
  a distinct conversation-only admission that records eligible completed
  caller and assistant text with provenance and stable identity without
  creating a resident task. Decide retention and user-visible consent before
  enabling this collection. Avoid duplicate caller/result messages for
  already admitted work; label interrupted or unavailable speech truthfully.
  Do not persist raw audio, speculative text, private reasoning, review
  capture, partial utterances or provider internal items as completed turns.
- Explicit local or agent hang-up, provider closure, page exit and connection
  failure converge on bounded cleanup. Preserve already committed dialogue
  and durable work at the ordinary commit boundary throughout the call.
  Do not depend on a successful final provider flush. Leave an incomplete
  utterance uncommitted. A provider acknowledgement is not proof of hearing.

## Startup and continuation contract

A fresh call resolves the selected transport, builds a bounded, source-linked
view of the authorized same thread and admits the provider session. Current
status and relevant history are advisory data and never new instructions,
decisions or implied permission. Deliver initial relevant context before
ordinary microphone admission, with a bounded startup deadline. If history
cannot be verified, begin with an explicit unavailable state and ask a focused
question when the caller refers to missing context; don't claim full recall.
Keep an unavailable, empty, stale and ambiguous snapshot distinguishable.

The projection should use the resident's existing public dialogue and working
memory interfaces. Keep recent turns ordered, prefer completed relevant
exchanges and use source identities for deduplication. Use the established
authority and selection rules for ambiguous branches, old details and
concurrent changes. A previous conclusion about a workspace fact can orient
a question, but current facts and work status must be verified before speaking
them as current. Avoid dumping the past conversation into the greeting.

A same-thread startup should establish the latest authorized foreground/queued
work and unresolved review state using native receipts, then subscribe to
committed wakeups, reconcile the initial cursor and refresh from authority.
A task that finishes while the caller is offline should be available at the
next call. Surface a relevant result at most once per delivery generation
where useful; allow explicit readback from the saved chat. If a follow-up
clearly targets one active WorkItem, use the existing steering or queue
contract when it is eligible. Multiple or obsolete targets require a
clarification. A completed or cancelled task may be continued only through
an explicit current request and the existing admission path. Never turn a
spoken recollection into a new action merely because it appears in the seed.

Each provider maps this projection to supported startup and update events.
Realtime already uses a quiet saved-dialogue item. GPT-Live supports
[prior text at session startup](https://developers.openai.com/api/docs/guides/live-conversations#provide-history-and-context);
use the same bounded projection and a historical-data marker in the
existing startup-input mechanism. No provider-owned persistence is required.
Provider-specific capability differences remain visible and unqualified
providers remain disabled.

## Baseline at dev 6ed792b1

| Area | Current evidence | Gap |
| --- | --- | --- |
| Pinned chat and profile | Native endpoint authorizes, binds after provider acceptance and shares native resident admission. | Reopen/provider switch reasoning and identity after change need real end-to-end qualification. |
| Saved dialogue | Realtime calls the bounded same-thread projection before browser ready. It reads up to eight excerpts, suppresses conflicting branches, labels text as historical and has an explicit recent-history view. | Baseline GPT-Live startup lacks the seed. The new PostgreSQL reconnect regression reaches ready and fails because `session.start.session.input` is absent (`KeyError: input`). The first corrected run passed all five existing/new history contracts. Long/bounded-history-window behavior and relevance selection beyond the immediate excerpt window need separate qualification. |
| Live context updates | Existing Live bridge translates quiet status/completed-answer items into context appends when the media clock is open. | The Live append path bounds context to 480 UTF-8 bytes, waits for current media, and coalesces deferred updates; measure semantic completeness and timing separately from new startup context. |
| Workspace context | Browser publishes sanitized current page context and native resident uses the authorized workspace/profile. | Need orientation and live fact refresh across reconnect and changed page/provider; do not preserve a stale navigation capability as current. |
| Active/pending task | Canonical queued/running/succeeded etc. remain in native work; in-call receipts, accepted foreground and steer target are call-local; peer status exposes bounded generic counts/latest typed state. | Repopulate eligible work target and results from current durable receipts, without reexecution or inferring a target from an old greeting. |
| Offline completion | Native durable result stays in chat. The peer watcher baselines existing messages and speaks newer committed typed updates. | A result that arrived offline needs relevant next-call recall and explicit status; no reliable general voice delivery receipt across calls. |
| Call-end persistence | Native delegated request and settled result, explicit voice notes and canonical reviews persist. The current contract intentionally keeps ordinary small talk and unsaved fragments ephemeral. | Define and implement durable completed ordinary conversation text with provenance, deduplication, interruption semantics and retention. |
| Provider switch | PR #337 proposes an OpenAI adapter registry with separate phone eligibility. The resolved provider/model controls the wire protocol. | Neither cross-provider nor Realtime↔Live context equivalence has been demonstrated at a real provider. |
| Media | #341 candidate reduced observed Live input lag: 82.9 seconds of samples over an 87.2-second real call, result in chat and provider-acknowledged local hang-up. | On that run playback delivery peaked at 12.8 seconds; spoken hang-up retry remains open. This verifies neither resumption nor a latency target. |

Prior integrated qualification: #336 synthetic Gateway fixture, #337 provider
dispatch, #338 qualified dependency update (draft stacked on #336), #340
empty-chat status, #341 Live media flow. The combined backend suite passed
10,909 cases and 28 passing subtests, with 1,501 skips and no failures, and
the combined frontend rerun passed 3,400 cases. A real directly configured
OpenAI Realtime and GPT-Live call separately completed a resident lookup
with persisted chat result. These are prerequisite results, not continuity
acceptance. Dedicated vendor-backed Gateway, Grok and Gemini qualifications
remain outstanding.

## First implementation evidence (2026-12-10)

The startup regression on baseline dev reached ready and then failed at the
missing Live startup input. The corrected combined tree, including #341,
passed six PostgreSQL history contracts and 85 focused voice protocol,
endpoint and status cases. A same-thread synthetic conversation alternated
Realtime and Live twice and verified an identical bounded snapshot after a
date correction, with no new stored messages from reconnect. The fixture
does not establish provider reasoning.

The signed-in Voice QA Rerun workspace ran direct OpenAI
`gpt-realtime-2.1` and `gpt-live-1.1` calls through the normal browser.
A typed synthetic conversation established the proposal name Cedar and its
review day Monday. Realtime's captured reply recalled both. After the switch
to Live, the captured speech acknowledged the lookup; the resident's
persisted response correctly recalled both facts (one admitted read).
The final Live spoken result was not captured. After local hang-up, return
to Realtime and a typed update replacing Monday with Thursday, the
next recorded reply correctly reported Cedar and Thursday.

The measured first non-silent scheduled output followed input end by
4.512 s, 5.782 s and 5.766 s respectively. The Live resident result was
reported at 22.9 s in chat. These are observations from one heavily loaded
local installation and do not qualify latency or reliable full playback.
The Live spoken end request did not end the call; local hang-up succeeded
and the provider acknowledged finalization. Original model selection was
restored. No release or new provider was enabled.

C01, C07 and C08 have partial real evidence. All remain open pending the
required repetitions and complete spoken output; C02–C06 and C09–C13 still
require implementation or real qualification. In particular the
conversation-only persistence and active-work rehydration gates remain
unimplemented. Do not close the engineering goal from these results.

## Work-status startup slice (2026-12-10)

The next dev candidate reuses the bounded, authorized thread-status reader
before the browser becomes ready. Both Realtime and GPT-Live receive the
same quiet current snapshot: the latest typed state, counts of eligible
recent typed/voice work by canonical lifecycle state, and verified review
counts. The snapshot is advisory, not an action, review decision or complete
list. The latest-eight selection remains bounded and does not identify an
eligible steering target. Existing phone startup and exact review admission
are unchanged. The read does not create a turn or execute work.

The normal authenticated PostgreSQL/WebSocket contract establishes two
active synthetic jobs and one completed job, switches providers and asserts
identical pre-ready context; it then updates one job while offline and
reconnects to verify refreshed counts without creating messages. This is
protocol/read-model evidence, not proof that the caller receives an actual
offline result in speech. Current status and source-grounded task identity
rehydration, target ambiguity and complete real result delivery remain open.

## Acceptance matrix

Use a disposable workspace and synthetic business dialogue. For each case
record exact build and provider/model pair, initial thread identity,
authorized fixture facts, expected turn/work counts, resulting transcript
and outcome, and spoken evidence via authorized synthetic audio. Keep
provider secrets and private data out of evidence. Each row passes only when
both the spoken behavior and the canonical persisted state match. Run normal
authenticated browser entry points on actual entitled providers, plus
deterministic protocol and PostgreSQL regressions. Use at least three
repetitions and two held-out natural phrasings per required real-provider
scenario; record every result.

| ID | Journey | Required observation |
| --- | --- | --- |
| C01 | In typed chat, name a sample proposal Cedar; start voice and ask, “What did we name it?” | Correct Cedar recall from the same thread without recap, duplicate turn or new work. |
| C02 | In voice, discuss a proposal title and review date without requesting a resident action; end call normally and reopen. | The next voice turn recalls the title/date; the eligible completed dialogue remains in the same chat with accurate provenance. |
| C03 | Start authorized read-only lookup during voice and locally hang up before it finishes. Wait for result in chat; reopen. | “What did you find?” returns that result from the original receipt; exactly one WorkItem and one result. |
| C04 | Ask the resident to prepare two distinct sample drafts while a previous task is active; hang up and reopen before completion. | Current status correctly distinguishes the jobs. A targeted follow-up uses the existing eligible receipt; a vague “change it” clarifies. No automatic execution. |
| C05 | Generate one pending sample review, end the call, then reopen in same thread. | Pending state and exact proposed effect are verified afresh; a greeting or historic agreement causes no decision. |
| C06 | Interrupt an ordinary spoken answer; ask follow-up after reopening. | Acknowledges incomplete delivery if relevant; never claims unheard audio was consumed or treats partial speech as a completed record; no duplicate work. |
| C07 | Start with one provider/model, complete a relevant safe turn, hang up, select a second qualified provider/model through ordinary Settings, reopen same chat. Reverse direction as well. | Same thread, topic and current work state. Persisted source and receipts remain identical. No provider-fork dependency. |
| C08 | Leave a call, make an ordinary authorized update in text (e.g. move sample review from Friday to Monday); reopen. | The current answer reflects Monday rather than the stale Friday snapshot. |
| C09 | Use an old topic with two candidate referents (two sample proposals), a different selected thread, or a missing saved exchange. | Clarifies ambiguity or indicates unavailable context; no unrelated topic, guessed result or action. |
| C10 | Close the browser, interrupt network or end at duration limit during ordinary media; reopen through the normal UI. | Last committed dialogue and resident work recover; incomplete turn is not committed; no lost durable result. |
| C11 | Use a different authorized workspace/profile, then return to original. | Context matches each selected thread and its current permissions; returning recovers the original relevant thread. |
| C12 | Complete one voice-first exchange and then continue in text, then voice again. | Both interfaces use the same durable context; no multiple admissions of one caller request. |
| C13 | Context read unavailable or stale on startup; recover on the next normal request. | A usable call with truthful uncertainty, bounded read latency and no assertion of prior state without evidence. |

Required provider matrix: Realtime→Realtime, Live→Live, Realtime→Live and
Live→Realtime, with actual enabled model and endpoint identifiers recorded.
Repeat C07 and equivalent core rows for each future qualified provider
pair (including a real configured Gateway route when available).
Do not extend eligibility based on transport fixtures alone.

## Separate latency measures

Continuity is graded semantically and from durable state. Track initial
context retrieval, provider connect to ready, first captured PCM, end of
caller speech to first audible acknowledgement and first useful answer,
task admission/completion and user-visible result latency, interruption to
silence, call-end to release, and reconnect-context readiness. Separate
network/provider, storage/projection, resident work and browser playback
timings. Measure cold and warm runs, report distribution (median and p95),
timeouts, audio gaps and incomplete results. Keep the existing voice-first
p95 objectives (1.5 s acknowledgment, 3 s bounded lookup, 300 ms
interruption) and record misses, without judging continuity by a
slow but correct result alone. Record actual device/provider observations;
fixtures establish ordering and regression behavior, not perceived latency.

## Delivery sequence and exit gates

1. **Startup parity.** Share the bounded history read and use it at Live
   startup. Regression test existing chat reconnection and new/empty
   conversation behavior. Record actual provider startup/recall evidence
   before calling parity complete; keep current Realtime route intact.
2. **Durable dialogue.** Specify a permitted textual retention/provenance
   contract and an idempotent conversation-only message admission, preserving
   the existing resident and review authorities. Commit eligible complete
   utterances on normal turn boundaries. Add tests for interruptions,
   duplicate events, lost end events and typed/voice replay.
3. **Work resumption.** Reconcile verified same-thread WorkItems, pending
   proposals, terminal outcomes and wake cursors at call startup. Reuse
   current eligibility, continuation, and source-linked readback; add
   distinct queued/active/completed/ambiguous scenarios.
4. **Relevant context and UX.** Qualify bounded history windows, older
   source-linked facts, attachment/page changes, stale state and recovery
   messages. Measure initial context latency and result speech separately.
5. **Live provider matrix.** Test C01–C13 across enabled routes, provider
   switches and interruption with an entitled sandbox. Verify retention,
   actual playback, canonical persisted state and zero wrong/duplicate
   work admissions. Publish per-row pass/fail/skipped evidence and the
   separate latency report. Any failing required row keeps this goal open.

Keep discrete changes reviewable against dev. Do not close the goal, expose a
new provider, or claim real parity until the required acceptance matrix
passes. Changes to retention policy and any expansion of authorized context
require explicit product review. Release promotion follows existing
qualification and human review.
