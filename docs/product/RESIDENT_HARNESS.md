# The resident harness

Integral hosts one resident mind per active binding, faceted by principal and scope. The default binding is Integral AI through Pydantic AI. Integral AI is the only resident harness; There is no harness selector.

The native resident is always registered, including when no model credentials have been configured yet. First-run model setup selects a model provider, not a different harness. There is no jvagent runtime, dependency, embedded HTTP surface, or selectable compatibility binding. Stored frontend settings that name a removed provider are normalized to Integral AI.

## Division of responsibility

The harness owns model interaction and reasoning-loop mechanics. Core owns authenticated execution scope, capabilities, policy, staging, effect boundaries, product transcripts, session records, and immutable usage observations. A model output or provider handle cannot select identity or tenancy.

Native workspace chat and browser voice share the caller’s **Permissions** setting. Core stages the proposal and checks the policy revision bound to the turn before applying an eligible record edit. Switching modes preserves the caller’s Custom selections. App access, effect validation and execution receipts remain the responsibility of the canonical writer. See the [resident permission modes](../backend/voice-chat-conversation-contract.md#resident-permissions).

## Harness engineering principle

Use the Pydantic AI Harness and Pydantic AI as fully as practical for the resident agent's runtime behavior. Before implementing or extending a custom harness mechanism, inspect the supported facilities and public extension points in the pinned library versions and prefer them when they meet Integral's requirements. Custom code belongs at Integral's substrate integration boundary or fills a documented gap where the libraries do not provide a suitable facility.

Review existing custom behavior against this principle as it is touched; do not remove safeguards merely because an upstream feature has a similar name. Verify functional and security parity, including authenticated scope, current policy, staging, effect receipts and recovery, before replacement. Discovery and model-provider optimizations remain subject to the same boundary.

Native model routing resolves saved profile and single/dual-model settings
for each turn. Local demo launchers must use that resolver.
The reviewed OpenAI Sol models requiring Responses for function calls use
LiteLLM's supported model registration and Responses bridge, with native
streaming metadata. This fills a gap in the pinned SDK's model table that
otherwise rejects tool choice or fabricates duplicate streamed arguments.
Integral retains the original model identity, dispatch admission, credentials,
usage observations and effect boundaries. Custom endpoints retain their
Chat Completions route. These metadata updates preserve existing pricing
and do not choose a different model. [OpenAI model contract](https://developers.openai.com/api/docs/models/gpt-6.1-sol)

The agentive layer is always loaded. `AGENTIVE_ENABLED` is not a supported kill switch. Core-only mode filters domain packages; it does not remove resident intelligence.

## Context and skills

Current workspace, thread, binding, and generation define execution. App instructions appear only from active accessible Apps. Skill descriptions support discovery and bodies load progressively. They do not confer permission.

Record requests use the App's current fields and allowed values. If a caller's
wording could mean several values, the resident asks for clarification. A
request for one record does not itself authorize proposing a new field or a
new choice in the App's schema. This applies to typed and delegated voice work.

Principal facets express personal, organization-facing, and system contexts without a peer-agent fleet. Wider facet experience and cross-client matrices require qualification; the architectural discriminator alone is not a finished product journey.

A named [agent profile](AGENT_PROFILES.md) defines a functional interface and
its governed service identity, not a separate resident. The actor and requester
retain distinct authority; public visitor text remains tool-free. The target
App-owned public business workflow requires separate review and qualification.

## Continuity and effects

HarnessSession attaches to ChatThread and shares its authorized namespace. Product messages, encrypted execution records, checkpoints, effects, traces, and usage facts have separate duties. Provider handles remain opaque.

Native chat uses durable WorkItems by default on PostgreSQL. Accepted request fingerprints, worker input, event replay, stable transcript writes, lease fencing, cancellation, and transcript convergence are required for every turn. Current access applies to resumed tools and approval execution. Legacy request-bound turns remain an explicit opt-out only.

## External participants

External agents use MCP under the same relevant policy and scope perimeter. There is no A2A delegation fabric. Outbound MCP connectors expose external tools through their own declared trust boundary.

Read [chat lifecycle](../backend/ai-chat.md), [BYOA](BYOA.md), [work mandates](../backend/work-mandate-contract.md), and [qualification](../ops/QUALIFICATION.md).

### Bounded working context

The resident follows I-CONTEXT-02: long-lived encrypted execution evidence is
separate from the bounded context submitted to a model. Native capabilities
continue to own execution, disclosure, summarization and checkpointing. Core's
retention policy expires old disclosures at settled step boundaries, preserves
current work and pending effects, and admits the final request against the
selected model's usable budget. Expired procedures can be rediscovered. Existing
sessions normalize on valid resume; no chat deletion is required. See the
[working-context contract](../backend/ai-chat.md#working-context-and-long-conversations) and the
[qualification report](../ops/qualification/harness-context-lifecycle.md).


### Source-linked working memory

The resident and native voice can explicitly recall dated caller statements
from a bounded source-linked index. Current graph and conversation authority
remain decisive; a prior assistant result is not current knowledge. See
[ADR 020](../backend/adr/020-source-linked-working-memory.md) for scope,
retrieval, retention and fallback boundaries.

### Tasks visibility (Stage 1)

The signed-in native user can open **Tasks** in the assistant's tab strip or
workspace navigation, distinct from Inbox, Approvals and Background Tasks.
Tasks are canonical Entries with a valid published EntryType
`task_semantics` v1 or v2 declaration. `GET /api/tasks` requires the active
workspace scope and returns a bounded cursor page of currently readable tasks,
their declared outcome (bounded preview)/due date, canonical Entry link, record lifecycle and
existing resident assignment/readiness. The v1 projection does not infer
human owners or workflow states from arbitrary field names, or equate assignment with approval,
work progress or completion. Other owner/status details remain in the Entry.
The Stage 1 list does not enqueue work, write task records or grant access. Installed-App
agent/MCP reads retain their separate declared-query boundary; this surface is
native-session only. A sparse page may have a continuation; no exact totals
are claimed.

The broader memory milestone remains a proposed bounded, source-grounded relational
projection: [ADR 021](../backend/adr/021-relational-memory-milestone.md).


### Task capture and user authorship (Stage 2)

A signed-in native user can select **New task** in Tasks, choose a writable
published task type, describe the outcome and optionally add a date and notes.
**Record task** is an explicit user-authoring submission, not a resident
assignment. The task remains the ordinary Entry in its existing App/Track.
Types without a mapped date field preserve the explicit requested date in
the Entry body and disclose this in the form/review; the list does not invent
a structured date. Additional required fields use the existing Entry editor.

In native text chat, explicit tracking requests use the Integral entries skill:
read the current Track schema, resolve the published declared type, and call
`integral_capture_tasks` with up to ten distinct outcomes. One pending batch
card describes each destination, outcome, given deadline and any requested
context or uncertainty. Approval records Entries through the ordinary
mutation fence, never assigns or executes tasks. The tool requires a
server-bound current human chat turn and its committed source message. The
existing proposal origin and mutation audit retain the source link; only
the task's requested notes are copied to the Entry, not private transcript
identifiers or the entire conversation.

- Current permission, published schema fingerprint and exact normalized
  outcome identity are checked again at creation. A visible matching outcome
  in the same type/Track refuses capture; distinct types/Tracks may legitimately
  have equal outcomes. No fuzzy deduplication or hidden-record disclosure.
  Identical pending content in the same thread reuses the existing review;
  a different conversation is not a global draft deduplication scope.
- Reject or defer a pending proposal without creating a task. To correct it,
  reject and ask for a new review. Correct a saved date/outcome or archive a
  saved task with the existing Entry editor or reviewed Entry update tool.
  Archive is record lifecycle, **not** evidence of completed work.
- The native chat can query current canonical Entries in fresh conversations,
  not depend on the previous assistant's prose. Installed-App generic
  agent reads/writes remain subject to their declared operation boundary.
- The existing multi-op review has per-child progress, not an all-or-nothing
  promise. A schema/permission change or duplicate can stop later children;
  inspect the receipt and actual records before retrying.

### Continuity and verified tracking (Stage 3)

Published `task_semantics` v2 adds an explicit `tracking` declaration without
changing v1 behavior. Map a select field's **entire** declared enum to
`proposed`, `open`, `in_progress`, `blocked`, `completed`, or `cancelled`
using stable field identity; arbitrary field labels and platform record
lifecycle are not workflow status. The declaration supplies its initial domain
value (mapped to proposed or open). Stage 2 capture previews and records that
initial value, with no assignment. A schema requiring additional ownership or
relationship fields uses the ordinary Entry editor.

Example (besides the corresponding typed fields in the same published schema):

```yaml
task_semantics:
  version: 2
  outcome: {source: title}
  due_date_field_id: deadline
  dependencies_field_id: dependencies
  tracking:
    status_field_id: workflow
    status_map:
      queued: open
      working: in_progress
      waiting: blocked
      signed_off: completed
      withdrawn: cancelled
    initial_value: queued
    owner_field_id: responsible
    project_field_id: project
    blocker_field_id: reason
    completion_evidence:
      relation_field_id: proof
      source_field_id: accepted
      equals: true
```

Owner and project are **domain Entry relation fields** (a person or project
record), not platform membership, delegation, permission, or resident
assignment. Blocker is declared text. Dependencies are the existing declared
Entry relation field. The evidence contract maps a single Entry relation plus
a stable, typed supporting Entry field and exact value (boolean, integer, or
text). A completed claim is verified only when the currently readable,
non-archived supporting Entry's current published field has exactly the
declared value and the task has no unresolved recorded direct dependency or
blocker. This is evidence of the declared criterion, not independent proof of
an external real-world action. A missing, revoked, edited or archived evidence
record removes the verification; the asserted status remains unchanged.

Each linked Entry must agree with the current typed relation and canonical
REFERENCES edge, current workspace containment, App boundary and ordinary
read policy. Unavailable links return no IDs/titles; unknown or malformed
states are not inferred. A restricted or absent dependency proof yields
incomplete coverage, not a claim that a particular task was never completed. At most eight direct dependencies are examined per
task. Recursive/transitive dependency clearance and cycle resolution are not
evaluated; a dependency with its own recorded blockers or dependencies cannot
be declared clear via this shallow projection. Status, evidence verdict,
direct dependencies and explicit blocker are separate: verified dependency
clearance does not automatically change the human-recorded blocked state.

Tasks displays live canonical links, declared domain status/owner/project,
blocker/dependency coverage and completion evidence. Open the canonical Entry
to edit its fields, including corrected deadline, owner, cancellation, and
evidence. In chat those changes use ordinary reviewed Entry updates. No new
mutation or execution authority is introduced.

`integral_list_tracked_tasks` provides a current bounded native-conversation
read (up to 10 records per page with optional Track scope); installed-App
generic reads remain closed. Other authorized native Sessions use the existing
Tasks API. Successful native task reads contribute current revision-bound
task/owner/project/dependency/evidence locators to existing encrypted working
memory through the existing post-success capture path. Related facts remain
in canonical Entries; earlier locators are hints, not current facts. Existing
recall revalidates source ownership, graph authority and revision; current
answers require a fresh task or declared App read. No separate memory store,
entity fusion, speculative cross-conversation graph, or automation is added.
Stage 4 adds bounded current canonical relationship discovery and linked historical quotations below. Broader inferred relationship extraction remains future work.

#### Next qualification gates

- Live-model blind multi-conversation task recall and correction against a
  larger corpus, with measured accuracy, latency, and evidence grounding.
- Explicit transitive dependency semantics and cycle handling; multiple typed
  completion criteria where a published App requires them.
- Authoring-specific schema guidance, optional filtered task views, replay and
  duplicate refinement. Keep proposal lifecycle independent of task lifecycle.
- Assignment, scheduling, proactive follow-up and external action remain
  separate explicit authorization decisions; none are enabled by tracking.


### Stage 4 — Bounded source-grounded relational recall

Native conversations can use `integral_recall_relationships` for questions
about people, projects and commitments. The result groups dated, source-linked
historical caller quotations separately from current distinct Entry candidates,
current explicitly declared relation edges and compact verified task states.
It explores no more than two canonical relation hops, re-admits both endpoints
and checks the field identity/value against the actual REFERENCES edge. It
never joins people on a shared name, infers ownership from a label, claims
absence from a bounded miss, or treats a historical instruction as approval.
See [ADR 021](../backend/adr/021-relational-memory-milestone.md) for exact
budgets and current boundaries.

The canonical graph remains the source of truth; existing
encrypted working memory carries authorized historical and verified-resource
locators. Present facts require fresh reads, and revoked sources/archived
historical threads are omitted. No additional scheduling or autonomous action
surface has been added.

### Stage 5 — Deterministic evidence-grounded answers (local candidate)

For direct relationship and commitment questions, the existing relational
read now offers a host-rendered report. It separates same-name candidates and
shows exactly which declared directional links connect the current records,
with canonical clickable record links and separately dated historical
conversations. Current mapped task deadlines, dependency state, blocker and
completion status are presented separately from historical quotations.
A fresh scoped read immediately before publication prevents the report from
using an outdated date or a withdrawn source obtained earlier in the turn.
Ordinary mixed work explicitly uses context presentation; the tracking/read
result creates no task assignment or action permission.

See [ADR 021](../backend/adr/021-relational-memory-milestone.md) for the
bounded direct-report contract and limitations. The evidence path remains a
first-cut lexical/current-graph retrieval; broad eidetic or autonomous
assistant behavior is not claimed.

#### Remaining boundary and recommended next milestone

This qualifies the small direct-report path, not unrestricted personal
assistant memory. A qualified phrase can still miss an earlier unqualified
correction; a narrowed phrase recovered it, but the model did not do that
automatically. Historical relevance can surface repeated prior questions as
quotations. Current graph claims and exact IDs remain reliable only inside
the admitted bounded result. Larger corpora, semantic/paraphrased recall,
multiple ambiguous candidates beyond the cap, interrupted turn/checkpoint
recovery, selected profiles, mixed workflow synthesis, and richer temporal
contradictions remain unqualified. No inferred graph was added.

Next milestone: a fixed blinded query/correction evaluation with controlled
similar names and repeated questions, narrow source-phrase recovery and
historical relevance/deduplication; verify interruption recovery and the
same permission changes. Measure false-link and stale-claim rates,
uncertainty, latency and source citation completeness. Reduce remaining
model request overhead only where compatible with normal turn settlement and
approval authority. Do not add proactive assignment, execution or scheduling
until separately approved and qualified.

### Stage 6 — Historical relevance and conversational continuity

The bounded reader uses an admitted project relation to derive a single
optional narrower historical phrase, diversifies pointer candidates before
canonical checks, and deduplicates identical verified quotations. It never
merges identities, treats a historical instruction as approval, or publishes
an old quotation as current fact. Previous relational results in restored
model history are replaced with a source-refresh reminder while preserving
tool pairing and the canonical transcript. Fresh requests require governed
reads under current permissions.

The fixture contract is documented in
`backend/tests/fixtures/qualification/contracts/relational-recall-stage6.json`.
The qualifier fallback is limited to a unique admitted task candidate, a
declared readable project and at least two retained terms. Broader semantic
or paraphrased matching needs separate qualification.

### Stage 7 — Physical interruption followed by fresh read-only recall

After a terminal interrupted read-only relational run, the next separately
accepted authenticated request may nominate the existing narrow read skill
from the same scoped Core receipts used for reconciliation. This is a
read-workflow hint, not a permission grant, replay or new execution
authority. Mismatched scope, pending reviews, mixed/non-read receipts,
running work and the same WorkItem receive no nomination.

A bounded deadline-facet fallback admits at most one additional literal title
lookup after a miss, dropping only `deadline` if two or more terms remain
and a unique admitted task publishes due-date semantics. The report
discloses the omitted facet. Literal matches win; ambiguous or unmapped
candidates remain withheld.

See ADR 021 and
`backend/tests/fixtures/qualification/contracts/relational-recall-stage7.json`.
This does not authorize automatic continuation of unknown requests or effects.
Other facets, broader paraphrases and mixed recovery remain unqualified.
