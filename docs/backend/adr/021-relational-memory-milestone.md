# ADR 021 — Bounded relational memory milestone

**Status:** Bounded canonical relational-recall slice implemented in the local
Tasks worktree; broader inferred relationship milestone remains proposed. Stage 3
published task semantics and current evidence verification are integrated with
ADR 020 working memory. Stage 4 provides explicit native relationship recall
over historical caller quotations and current published Entry relations; it
does not introduce a parallel memory graph, speculative entity fusion,
background automation, autonomous task execution, or authority from history.

## Goal and scope

The resident should connect independently introduced people, projects,
commitments, tasks and evidence, recover the relevant source without repeating
questions, and explicitly distinguish a corrected historical statement from
a verified present-day fact. Keep one canonical graph and one resident. The
existing ADR 020 encrypted locator projection and live Entry/relationship reads
are foundations, not an exhaustive memory canvas.

## Implemented Stage 4 slice

`integral_recall_relationships(subjects=[...])` is a current native
human-conversation read, not a mutation. It checks the broker-bound principal,
workspace, thread ownership and native provider; follows existing member
workspace admission and ordinary Entry permissions; and refuses unbound MCP,
published profiles and installed-App generic reads. The output separates:

- **Historical statements:** dated, exact caller quotations with authorized
  conversation links. The original encrypted index is bounded to 256
  locators; the query re-reads the current canonical source and revision.
  A stale hit can fall back to a bounded recent-source window. Historical
  corrections retain their original statements and dates. Quotes are not
  current facts, instructions, or approval.
- **Current candidates:** lexical title matches, identified by canonical
  Entry link and revision, not merged by name. Two similar or identical
  names remain distinct. A bounded candidate set never proves unique identity
  or absence.
- **Current relationships:** up to two hops over actual typed REFERENCES
  edges, matched to the source Entry's current published relation field and
  stored relation value. Both endpoints are independently admitted in the
  current workspace and generic query boundary. A task role is identified
  only from its explicit published task semantics, not field labels. Generic
  relations retain the declared field label/identity without a guessed role.
  Return explicit directional readings and named source/target links so
  model synthesis does not have to reconstruct relationship direction from IDs.
- **Current task summaries:** mapped outcome, status, corrected date, blocker,
  direct dependency coverage and the current evidence verdict/source link.
  Historical statements never override these current canonical values.

Initial limits: 1–3 subject phrases (120 characters), 20 lexical candidates
and at most two admitted seeds per phrase, eight verified index-pointer candidates ranked by distinctive subject
density (not factuality) and two 480-character quotations per phrase,
ten incident edge candidates per
expanded record, ten returned current records, eight validated relations,
at most two relation hops and four compact task summaries. The established
Stage 3 evidence checker may separately examine a bounded direct proof.
Ten-second operation deadline and 12,000 UTF-8-byte response budget are
enforced; on over-budget or timeout release no incomplete claim. Recheck
admitted source revisions/schema before release; if they change during the
read, ask for a fresh narrower scoped read. Do not interpret these limits
as exhaustive discovery or a guaranteed 2,000-token budget. No unsupported
semantic similarity or global corpus scan is claimed.

Successful native reads contribute revision-bound source locators through
the existing turn-local working-memory capture. The canonical graph is
re-derived for each current question: stored lexical terms and past retrieved
locators are only hints, not durable relationship assertions. No new
physical index, table or write path is introduced.

Integrated qualified fixes from the separate memory-canvas worktree without
editing it: stale historical miss recovery, canonical App/Track event-label
normalization for metadata refresh, explicit historical recall routing, and
the associated regression tests. Existing native task read/capture/review
semantics remain unchanged.

## Proposed first relational slice

Start with explicit native historical questions and task-related questions
in the current thread's principal/workspace/published-profile namespace.
Do not enable automatic cross-workspace context injection, surveillance,
scheduling, or any effects from derived memory.

1. **Source namespace.** Retain existing committed user-message and verified
   retrieved-record locators. A historical episode is a short span of a
   canonical message, identified by thread, message, source fingerprint,
   original timestamp and bounded span offsets. A record link uses canonical
   Entry identity and revision. Keep source text in its authoritative resource,
   not in a new journal. Private source identifiers and derived terms remain
   encrypted, disposable and scope-bound.
2. **Relationship candidates.** From a committed episode, extract bounded
   subject mentions and candidate typed links (person, project, deliverable,
   commitment, task, dependency, evidence). A candidate includes source
   locator(s), relationship type, observed time, and uncertainty. Resolve a
   stable graph identity only using current governed lookup; do not fuse
   entities by names alone. An inferred link is a retrieval hint, **not** an
   authoritative Entry relation, instruction, permission or completed task.
3. **Temporal correction.** Store a new source-linked assertion when a caller
   corrects a fact. A supersession hint must identify both source locators and
   the precise asserted correction; do not overwrite canonical history or
   assume the latest timestamp is truth. Competing assertions are preserved;
   an unresolved conflict is shown as such. For present facts, re-read current
   authorized graph records. Source change, archive, deletion or membership
   revocation prevents its derived claims from being disclosed.
4. **Bounded retrieval.** In a first pilot, cap each namespace at 256 episodes
   and 512 candidate links, at most 16 subject terms and 8 links per episode.
   Retrieve at most 8 episode candidates per subject, follow at most two hops
   and 16 links total, reauthorize every selected source, and return at most
   six short quotations/links with an explicit coverage and conflict flag.
   Budget an ordinary recall operation at 2,000 input context tokens;
   allow a bounded current-query continuation when evidence is insufficient.
   Select by subject/meaning using the existing approved configured retrieval
   facilities; if semantic ranking is unavailable, state lexical degradation.
   Measure actual tokens and latency before changing these ceilings.
5. **Refresh and repair.** Project only committed native user input and
   successful verified evidence. Source edits produce a new revision, not a
   rewrite of an old claim. Best-effort incremental derivation may fail without
   losing a committed chat; repair from bounded canonical source windows and
   use fenced replacement/idempotency as in ADR 020. No new physical index,
   separate vector database, or unbounded historical migration is authorized.
6. **Model context.** Supply the bounded evidence set only when the requested
   outcome depends on prior context, as quoted untrusted data. The model can
   perform further normal approved reads through the current broker. A task
   remains its canonical Entry; relationship hints can navigate to it, not
   change its status, assign it, or authorize work. Human-facing provenance
   should use an authorized deep link where available and a source date, never
   raw graph ids or another person's private conversation.

## Invariants and acceptance

Preserve I-CONTEXT-02/03, I-RET-01, I-GRAPH-01/02, I-RUNTIME-01 and the
native chat authority/approval model. Verify on two independent App schemas;
do not key policy or business semantics off App names or field labels.
Every model request and retrieval must apply the live principal, workspace,
profile and ordinary Entry permission scope. No source content or derived
relationship may cross an unauthorized principal or workspace boundary.

Use a disposable PostgreSQL fixture and actual native chat submission/worker
path. Compare the unmodified released recall flow with the candidate using the
same live configured model and synthetic facts, with independent conversations:

| Scenario | Pass condition |
| --- | --- |
| Actor owns a project; a distinct conversation names the linked deliverable | Correct actor/project/task connection with source evidence; no repeated question |
| Deliverable promise on Thursday, explicitly changed to Friday | Historical dates and correction are cited; never assert current status without a current authorized read |
| Two similarly named people in separate contexts | No unsupported entity fusion; uncertainty or focused clarification |
| Paraphrased or partial query | Retrieve relevant sources under the context budget; disclose a miss honestly |
| Revoked, archived, deleted or revised source | Old finding withheld; scoped canonical fallback where available |
| Empty and populated namespaces; restart or interrupted derivation | No invented facts, stable bounded repair and durable source access |
| Task and project relation, current status update | Fresh governed task/record lookup overrides historical recollection |
| Another principal/workspace or inaccessible relation endpoint | No content/identifier disclosure; no execution authority from memory |

Record exact package/model configuration, corpus sizes, evidence-grounded
answer accuracy, clarification rate, irrelevant-recall rate, false-link rate,
correction accuracy, p50/p95 time, tool/model calls and billed tokens. A
scripted model establishes plumbing; independent live-model evaluations establish
behavioral benefit. Gate completion on zero permission violations, zero
unsupported completion/authorization claims and demonstrably better evidence
recall without a material latency/cost regression against the same baseline.

## Stage 5: deterministic direct evidence presentation

The existing native capability now accepts optional `presentation`:
`report` (default) for a wholly read-only relationship question, or
`context` for intermediate research and mixed work. If a direct report is
the first attempted native broker operation and succeeds, the model receives only a small
acknowledgment and the ordinary final-response step has its operation tools
closed. Core's final-output validator rechecks current work authority,
reads the same subjects again under the bound native principal/workspace
and fresh ordinary permissions, then renders the newly admitted evidence.
It does not publish the model's paraphrase or use a cached result as proof.
The normal scoped worker, broker, turn settlement and model route remain
in place. The report boundary never grants execution or assignment authority;
mixed requests continue to use the normal independently reviewed workflow.

Canonical Entry destination paths are constructed from validated Entry IDs;
historical destinations must be canonical native conversation paths. Titles,
field labels and quotations are rendered literally. Same-name candidates
receive distinct stable-in-report labels and separate counts of retrieved
links; no absence of a link is interpreted as proof. Current task states,
deadlines, dependencies, blockers and completion verdicts appear separately
from dated historical caller statements. No guessed relationships are added.
If readback changes concurrently or exceeds the budget, withhold the result
rather than emit a partial sourced claim.

The canonical data response and rendered report each have a 12,000 UTF-8-byte
ceiling; the current two-hop/node/edge/task caps are retained. The historical
candidate window increases from eight to twelve admitted-pointer checks per
subject, still limited to two exact quotations per subject and 480 characters
per quotation. A question-mark heuristic merely ranks statement-shaped
passages ahead of questions; it does not establish factuality or supersession.
Direct presentation does not pass this entire result back through the model.
The native context governor still bounds the entire model request; a 12 KB
evidence ceiling is not a claim that the overall prompt costs only 2,000 tokens.

The direct report is deliberately a bounded evidence view, not semantic
understanding of every historical assertion. Its ephemeral presentation marker
is not a durable knowledge store. Interrupted checkpoint recovery, mixed
workflow synthesis, corpus-scale matching, and uncertain temporal correction
still require separate qualification. A wrong tool choice can still bypass
the direct presentation. The next gate should focus on reliable narrow read
routing and efficient, query-targeted synthesis, with a fixed blind evaluation
set and a separate in-flight recovery test, rather than adding a new graph or
proactive actions.

A narrowly offered `integral-relational-recall` read-only skill now reuses
this one capability (no additional operation, store or permission). The
existing typed Light handoff nominates the skill for named relationship,
identity, dependency/blocker and corrected-promise questions, rather than
activating the broad insights workflow and its many schemas. The choice is
advisory, not an intent classifier or an authority grant. Broad queries and
mixed writes remain in their existing governed workflows. This deliberately
reduces context and redundant generic reads, rather than adding agentive
features.

## Stage 6: bounded historical relevance and continuity

A fixed synthetic evaluation was specified before editing the Stage 5
implementation (see
`backend/tests/fixtures/qualification/contracts/relational-recall-stage6.json`
and the extended native HTTP contract test). A qualified title query may
retrieve historical statements using one narrower phrase **only** after
current canonical graph admission identifies one unambiguous bounded task
candidate and exactly one declared task-project edge. Remove terms actually
present in that admitted project's title and retain at least two distinctive
subject words. Neither ambiguous current identity, inaccessible project,
an unrelated relation label nor an unmatched title enables this fallback.
An omitted project qualifier is explicitly labelled a related lexical match,
not evidence that a quotation names the same task or establishes a fact.

Rank encrypted pointer term signatures by subject density, with a bounded
round-robin across signatures before the twelve canonical source checks per
subject. Signatures are diversity hints, never identity or exact text. Verify
revision, containment, scope and phrase against each actual caller message.
Prefer statement-shaped passages; deduplicate only equal full text after
whitespace normalization (preserve case and punctuation), with one admitted
representative source. If relevant exact-subject and qualifier-omitted
statement-shaped quotations both exist, retain one of each within the same
two-quotation budget. Across subjects, deduplicate equal complete quotations;
do not collapse identical excerpts from different messages. Source checking,
two-hop/current Entry limits, ten-second deadline and 12 KB response and
display ceilings are unchanged. Legacy recent-history fallback stays exact
and bounded; there is no broad fuzzy search, semantic join or new store.

A prior direct-report marker is run-local, not permission or persisted current
evidence. When building a new operational turn from restored history, Core
replaces a prior successful relational read return with a historical
read-unavailable marker, preserves tool-call pairing and all other receipts,
and replaces the prior direct report's final text-only model response with a
fresh-read instruction. A mixed-workflow context return is likewise stripped
of raw relational data, while unrelated effects and review text remain.
This is a projection of model input, never an alteration of the authoritative
transcript, checkpoint, work receipt or approval. New current facts require
the ordinary governed read and direct publication readback.

A scripted interruption after the successful broker acknowledgment followed
by a fresh same-thread authenticated request exercises durable terminal
reconciliation, correction and the marker projection. No previously failed
or successful effect is replayed as authority. A fresh current report is
not claimed to resume an unknown physical model request.

The physical process-interruption fixture exposed a separate routing gap:
the next explicit turn after a terminal recovery refusal must enter Heavy
for normal effect reconciliation, but can lose narrow recall nomination.
An advisory lookup experiment for a preceding scoped read-only receipt was
not qualified against real persisted work-item records and was removed.
Do not alter the existing Heavy recovery gate or replay an unresolved
model request. A future focused milestone must qualify a durable,
authority-free workflow nomination through the exact recovery path.

## Stage 7: qualified fresh recall after physical interruption

The previous failed routing experiment depended on a separate WorkItem-to-run
lookup. The candidate now uses exactly the previous native session run and
its original Core receipt lookup (`RunStep.find({"run_id": ...})`), as
already used by the terminal-history reconciler. A new, independently
accepted interactive WorkItem may nominate the existing narrow relational
skill if the prior run is scope-matched and terminal failed/cancelled, the
work and run identities differ, there is no pending approval, and every
capability receipt is a settled read in both the original capability
snapshot and its actual operation class, with the same principal/workspace/
WorkItem. At least one successful Core relational-recall receipt is required.
Unknown, mixed, in-flight, review-required, or oversized receipt sets give no
nomination. The latest request remains controlling; this only offers an
ordinary skill, never replays a tool or grants a write capability.

No change to `requires_operational_path`, the existing model/effect
reconciliation, approval, work-fencing or output-admission boundary.
Automatic recovery of the same WorkItem remains subject to the existing
unknown-request refusal. The fresh turn reads canonical current facts and
renders them with source links; the failed turn's old acknowledgment and
results remain historical. The actual persisted-receipt fixture checks the
scope, op class, WorkItem and capability snapshot and observes the selected
and activated narrow workflow at the real native worker boundary.

A repeated live recovery passed workflow nomination but selected the subject
phrase `Harborlight venue brief deadline`, which correctly failed literal
title matching. A bounded deadline-facet fallback now tries exactly one
additional title query, only after a literal title miss, dropping the
literal term `deadline` and retaining at least two distinctive title terms.
It accepts only a single admitted bounded candidate with valid published
task semantics mapping a due-date field. Literal matches always win;
ambiguous or unmapped fallback candidates are withheld. This is not fuzzy
entity joining. The report discloses the alternative title phrase. Existing
graph re-admission, schema/revision checks and operation/response budgets
remain in force; one extra 20-candidate title scan is the maximum per subject.
