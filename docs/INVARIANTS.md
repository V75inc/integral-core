# Integral substrate invariants

These are the constraints every substrate change must preserve. This edition removes repeated milestone history and obsolete architecture while retaining active invariant IDs and the detailed authority/admission clauses. It does not grant new runtime authority or qualify a feature for release.

Read the root [agent instructions](../AGENTS.md) and [architecture](product/ARCHITECTURE.md). A substrate-touching plan must enumerate affected invariants. A new constraint needs its rule and gate here in the same change. Weakening a constraint requires a dedicated justified architecture change and relevant migration/behavior tests; an editorial cleanup cannot silently weaken it.

## Canonical literals and graph conventions

Define ActorKind, PolicyAction, ChangeEventAction, and AgentType once in their canonical source modules. Extend existing literals additively instead of making another definition. Every non-audit-only change-event action has a policy-action counterpart; the audit-only exemption whitelist in `test_policy_audit_emit.py` is authoritative, including denial/expiry events.

New edge types use a PascalCase persisted class and ALL_CAPS alias. Existing all-caps persisted Core classes retain compatibility. Traversals pass the actual class or stored entity name, never an alias string for a differently named class. Typed edge fields carry relationship metadata.

Single-hop reads are bounded; pages/counts use their respective APIs. Multi-hop behavior normally uses a Walker. Permitted procedural/denormalized deviations require measured evidence, an inline explanation, and preserved invariants. Endpoint, exception, schema, structural-edge, and Core/App boundaries have no performance escape.

### I-GRAPH-01 — All-Nodes-Reachable-From-Root (`all-nodes-reachable-from-root`)

Every persisted Node has a named structural path from Root through IntegralApp. Creation wires its structural edge in the same transaction/unit of work. Scalar IDs are lookup caches, never substitutes. A participant in an App-bound subsystem extends from that subsystem's App anchor directly or through its valid registry/branch; hanging an App sidecar only from User or IntegralApp is forbidden. There is no orphan-Node exemption.

Use static create/edge checks and runtime reachability audits in `test_graph_contiguousness.py`. Any legacy allowlist must remain drained, not become a permanent exemption. Existing structural attachments include uploads/files/conflicts beneath records, drafts beneath published models, sessions beneath threads, and notifications beneath users through their canonical helpers.

An approved App operation may repair a missing legacy `IS_OF_TYPE` edge only inside its effect transaction. The rooted Entry must have one containing Track, that Track one attached Operational Model, and that model one EntryType matching the persisted type cache. Recheck the exact operation permit or the human's ordinary record authority before connecting the edge. Conflicting, multiple or unverifiable graph facts fail closed; the scalar cache alone never authorizes a repair. A refused or rolled-back effect must also roll back the repair.

An Entry's `HAS_COMMENT` edges index its complete discussion. A reply also has
a `HAS_COMMENT` edge from its parent Comment; these two paths are a valid
diamond, not shared ownership or a cycle. Deletion walks thread roots and then
replies once, verifies that every indexed comment was reached, and rejects
foreign Entry/thread parents, duplicate parents, cycles and incomplete graphs.
Legacy replies reachable only through their comment parent remain supported.
Comment parent caches never substitute for those named edges or grant authority.
Gates: the threaded-comment and refusal cases in `test_owned_app_deletion.py`,
run against both JSON and PostgreSQL.

### I-GRAPH-02 — Object-For-Non-Graph-Records (`object-for-non-graph-records`)

Use jvspatial Object for log-shaped/scalar-keyed records that have no meaningful graph relationship, permission resolution, cascade, traversal, or Walker computation. Graph participants remain Nodes. Conversion between these primitives is a substrate change. ChangeEvent persistence uses DBLog(Object) through the canonical logger; it does not need a graph migration. Private execution records can use scoped encrypted Objects while their owning sessions remain rooted Nodes.

## Request liveness

### I-RUNTIME-01 — Bounded repeated work

Managed PostgreSQL serving processes use a pre-provisioned reviewed index
catalog and a restricted DML role. Automatic index creation can be disabled
without weakening mandatory startup catalog verification. Index builds and
retirements belong to the reviewed maintenance lifecycle, never ordinary
request or worker execution. See [governed storage](backend/governed-indexes.md).

Async request/worker paths offload pure synchronous source parsing, manifest
compilation, document rendering and image processing. Graph operations,
transactions and authorization remain on the originating asyncio Task. Do not
move an entire graph service to a thread to hide blocking code.

Concurrent library reads share validation without caching caller authority.
Subsequent reads still check artifact/trust freshness; a cancelled waiter does
not cancel another caller's validation. Per-operation loops reuse their source
snapshot rather than rebuilding it for each App, Skill or View.

Polling waits for outstanding reads, pauses hidden-tab timers, bounds catch-up
pages and detects a nonadvancing cursor. Live event history retains its encrypted,
principal/workspace/query-bound scan position at exhaustion; workspace changes
reset subscribers; access-token renewal alone preserves scan progress. Live
activity keeps a bounded recent window; the Audit log remains the full-history
surface. Hidden tabs defer invalidation bursts until visible. An exhausted page is not permission to rescan all history on
every timer tick. Catch-up and bulk event bursts reconcile each active query
once, with one trailing refresh if an older read was already in flight. Deleted
detail queries remain stale without refetching them. Retries never replay timed-out writes.

History may withhold missing primary resources after a bounded bulk existence
read; this negative prefilter never grants access. Surviving candidates still
pass current containment, release admission and snapshot projection. Stop scans
between records when their work budget expires and return protected progress;
never report exhaustion or an outage as an empty complete history.

An activity-only AuthUser timestamp collision must not reject an otherwise
unchanged identity. Keep the persisted concurrent activity stamp only after
rechecking the same account-active, email, password, role and permission facts.
This reconciliation never retries credential mutations or token consumption
and never substitutes activity metadata for authority.

Gates: `test_authentication_current_state.py`,
`test_request_amplification.py`, `test_library_spec_cache.py`,
`test_event_history.py`, `test_operational_model_import_limits.py`,
`useSerialPolling.test.tsx` and `useChangeEventInvalidation.test.tsx`.

## Authority and access

Use canonical policy evaluation. Agents without applicable policy fail closed. Policy administration authorizes itself through the same perimeter. No API-level legacy access helper or client-selected scope can bypass authority.

Explicit scope is `X-Integral-Scope: ws:<workspace_id>`; malformed supplied scope is rejected. Private workspace access is validated server-side. Ordinary omitted scope uses the personal default; specialized stored-active-scope paths are explicit. Bind chat and approval execution to authenticated scope. Public-read/share exceptions are narrow contracts, not general writes or private enumeration.

Saved Track Views have exactly one incoming `HasView` (`HAS_VIEW`) edge from
their canonical Track, created with the View in the same unit of work. The
View's Track and OperationalModel caches must agree with that edge and the
Track's model attachment and catalog. A shared OperationalModel never merges
its Tracks' View authority or default configuration. Model-only View templates
have no Track scope; accessing their exact catalog requires separate model
authority. Missing, ambiguous or conflicting scope facts withhold access.
Legacy saved Views receive scope edges only after a unique structural path is
proven; scalar IDs alone cannot resolve a shared-model ambiguity.

OperationalModel authority follows current named attachments, draft links and
template definitions into the canonical root. Explicitly shared models validate
their complete parent set within one workspace; mutations require configuration
authority over every affected parent. Draft/source and ownership caches are
checked against those paths rather than granting authority themselves. Consumed
versions retain current parent-based read access but do not regain mutable
configuration authority. Public library publication and private library ownership
are separate named contracts; global catalog membership or an absent workspace
cache cannot declare a private model public.

### I-UI-SCOPE-01 — Connector views follow the active scope

Connector list and tool caches are partitioned by authenticated principal and active workspace. Switching scope replaces the mounted connector panel, clears open edit/configuration/inspection/authorization state, and requests the new workspace's list without requiring a reload. A delayed response from the previous workspace cannot populate the current list. Cache cleanup alone is insufficient for a mounted observer. Server permissions remain authoritative.

Gate: `ConnectorsSection.test.tsx` exercises mounted workspace switches, delayed old responses, and panel reset using a real query client.

### I-UI-COPY-01 — JSON copy feedback follows clipboard completion

The JSON inspector reports success only after the browser clipboard write resolves. Pending writes disable duplicate clicks; denied or unavailable clipboard access produces visible, retryable feedback. Row copies preserve complete values even when their display is truncated. Completion for replaced data or an unmounted inspector cannot set current success feedback or leave a reset timer running. A browser accepting a write does not by itself qualify paste delivery in an external application.

Gate: `JsonViewer.test.tsx` exercises delayed success, rejection and retry, missing browser support, complete identifiers, duplicate clicks, replacement, and unmount cleanup. Actual clipboard readback and paste delivery remain separate runtime checks.

### I-ROLE-01 — Five-Tier Role Ladder (`role-ladder-five-tier`)

**Statement.** `COLLABORATES_ON.role` accepts exactly five values, ordered
by `ROLE_RANK` in `backend/app/services/permissions.py`:

```
owner (5) > admin (4) > editor (3) > commenter (2) > viewer (1)
```

Source-of-truth literal: `VALID_ROLES` in `backend/app/services/sharing.py`.
Every consumer (invitation validators, share-link minting, collaborator
add/update, role-cap math) MUST resolve through the single tuple — no
inline `("owner", "editor", ...)` re-declarations.

**Tier authority split:**

| Tier | Track config (schema/views/tags/library/anchors/migrations) | Entry CRUD | Comment + react | Read | Delete / ownership transfer | Sharing mgmt (collab, exclusion, share-link, invite) |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| owner | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| admin | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ |
| editor | ✗ | ✓ | ✓ | ✓ | ✗ | ✗ |
| commenter | ✗ | author-only (own entries) | ✓ | ✓ | ✗ | ✗ |
| viewer | ✗ | ✗ | ✗ | ✓ | ✗ | ✗ |

The admin/editor split is the substrate boundary: **editors do entry
CRUD; admins do entry CRUD + track-config curation**. Conflating the
two (the pre-split `editor` semantics) is the bug this invariant prevents
from regressing.

**Gating helpers:**

- `can_edit_track` / `can_edit_app` / `can_edit_entry` — accept
  `owner | admin | editor` (entry-CRUD authority).
- `can_admin_track` / `can_admin_app` — accept `owner | admin` only
  (track-config authority).
- `can_edit_view` delegates to `can_admin_track` (views are config).
- `comment.create` + `add_reaction` gate via direct `resolve_role >=
  commenter` check (closes viewer-can-comment latent gap — both
  endpoints previously gated on `entry.read` only).

**Routing in `policy_engine._evaluate_human_default`:**

- `track.update` / `app.update` → `can_admin_track` / `can_admin_app`.
- Scope-fallback (resources without their own `rk` branch), three tiers, not
  two: `comment.` / `reaction.` → `resolve_role >= commenter`; `entry.` →
  `can_edit_*`; everything else (tags, operational_models, entry_types, anchors,
  migrations, views, attachments) → `can_admin_*`. Comments sit one tier BELOW
  entry mutation — gating them on `can_edit_*` would make the `commenter` role
  unable to comment, which is the whole point of it.
- **`comment.moderate` is the exception inside that namespace** — deleting
  SOMEONE ELSE'S comment, so it lands on `can_admin_*`, not the commenter tier
  its `comment.` prefix would otherwise select. `_MODERATION_ACTIONS` is
  subtracted inside `_is()` before the prefix test, because
  `"comment.moderate".startswith("comment.")` is true; a new governance verb
  added to this namespace without that subtraction silently inherits
  `commenter`, which would let every commenter delete every other person's
  words. Same tier as `track.share_link.mint`, deliberately: whoever can turn
  public commenting ON is whoever can clean up after it. `DELETE
  /api/comments/{id}` falls through to it when the caller is not the author,
  and `GET /entries/{id}/comments` reports the same evaluation as
  `can_moderate` so the UI's delete affordance cannot drift from the gate.
  `PUT /api/comments/{id}` stays author-only — rewriting another person's
  words is not moderation. Pinned by
  `backend/tests/test_public_comment_moderation.py`.
- **Entry-targeted comment / reaction actions resolve on the ENTRY**, not on
  the track named in the scope. The scope names the parent because that is how
  the cascade is expressed, but resolving there skips per-entry
  `EXCLUDED_FROM`: an excluded user resolved as the track's editor and could
  post on an entry whose reads already refused them. Callers must therefore
  pass `Resource(kind="entry", id=<entry_id>, scope=f"track:{...}")` — an
  empty id falls back to the track and re-opens the hole. Pinned by
  `backend/tests/test_comment_permission_matrix.py`, including the
  `create_comment_internal` approval path.
- `anchor.create` / `anchor.cascade` / `anchor.delete` → `can_admin_track`.

**Owner-only carve-outs** (never delegable to admin):

- `track.delete` / `app.delete` (via `can_delete_track` / `can_delete_app`).
- Ownership transfer (`/transfer-ownership` endpoints).

**Owner-or-admin carve-outs** (resource `resolve_role` ∈ {owner, admin}):

- Collaborator add / remove / role-update
  (`_require_collaborator_manage_authority` in `services/sharing.py`).
- Exclusion add / remove (`_require_share_authority` with
  `{type}.exclusion_add` / `{type}.exclusion_remove`).
- Share-link mint / revoke (`services/share_links.py`).
- Resource-level invitation create (`services/invitations.py`).

### I-ROLE-02 — Inherited-Role Cap At Editor (`inherited-role-caps-to-editor`)

This cap governs ordinary collaborator inheritance. Protected workspace-owner
governance is evaluated separately under I-GOVERN-01; it is not an inherited
role, resource OWNS edge or blanket App business-action grant.

**Statement.** When `resolve_role` recurses up the parent chain
(Entry → Track → App), any inherited role above `editor` (i.e. `owner`
or `admin`) is demoted to `editor` on the child. Roles at or below
`editor` (`editor`, `commenter`, `viewer`) pass through unchanged.
Implementation: `_cap_inherited_role` in
`backend/app/services/permissions.py`.

**Rationale.** Track-config authority (schema, views, tags, library,
anchors, migrations) is a **per-resource curation decision**. Ordinary
collaborators require a direct grant; App ownership has the separately
qualified configuration exception below. An App
owner / admin inheriting onto contained Tracks gets ordinary entry-CRUD
authority (`editor`). The explicit App-owner configuration exception below
applies separately; App admins require a direct configuration grant. Deletion and ownership transfer require ownership of the
specific resource. Sharing management requires a direct owner or admin
role there, as specified in I-ROLE-01; those rights never cascade.

If inherited owner / admin preserved track-config rights, the `admin`
tier would be meaningless at the App-cascade boundary: anyone added to
the App at admin (or owner) would silently curate every Track in the
App, defeating the per-Track delegation model the role split exists to
support.

**App-owner configuration exception (2026-10-20).** The current owner of
an App may configure its canonically contained Tracks, including installed
Apps. `can_admin_track` proves current App ownership, workspace admission,
containment and absence of Track exclusion or subtree block at the boundary.
This is a configuration capability, not an inherited admin role:
`resolve_role` and collaborator displays remain capped at editor. App admins
and collaborators do not acquire it. Comment moderation, child deletion, ownership transfer and
sharing retain their existing exact-resource grants. Shared Operational Models
still require configuration authority over every current parent. Library
packages are separate from installed copies and retain their publication rules.

**Direct-grant exception.** A direct `OWNS` or `COLLABORATES_ON{role:
"admin"}` edge on the resource itself ALWAYS resolves to its raw role
(no demotion) — only the *inherited* path caps. A user owning both the
App and a contained Track is `owner` on both. To grant track-config
rights to a non-owner, the resource owner must add them as a direct
`admin` collaborator on that specific Track (or App).

**Mirror in collaborator-listing aggregation.** The App→Track inherited
display row in `api/tracks.py:list_collaborators` follows the same map:

```
App role  → Track display role
owner     → editor    (capped — track-config requires direct grant)
admin     → editor    (capped — same)
editor    → editor
commenter → commenter (passes through — comment + react on cascade)
viewer    → viewer
```

The `services/sharing.py:_inherited_collaborators` cap variable
(`cap = "editor"`, applied to both `owner` and `admin`) and
`permissions._cap_inherited_role` MUST stay synchronized — single
demotion rule, two consumers.

### I-GOVERN-01 — Protected workspace-owner governance

The unique live canonical workspace owner governs every canonical
workspace-owned resource, including member-created private Apps, Tracks and
Entries. Privacy and inherited exclusions cannot remove that authority.
The decision states its workspace, target, capability and owner source; it
does not create collaborator/ownership edges or alter ordinary role ranks.
It passes through canonical validation and lifecycle services.

App function execution still requires its active declaration and execution
conditions. Workspace ownership grants neither personal credential export
nor host execution authority. Ordinary workspace admins do not inherit
protected ownership; delegation requires explicit scopes and ceilings.
See [the access contract](product/ACCESS_CONTROL_CONTRACT.md) and the closure
ledger for implementation and qualification status.

### I-ROLE-03 — Least-Privilege Collaborator Default (`new-collab-defaults-to-commenter`)

**Statement.** When the frontend invites a new collaborator via the
collaborators modal (Track or App), the default role is `commenter` —
NOT `editor`. Promotion is per-row through the explicit role pills.
Implementation: `addTrackCollaborator` in
`frontend/src/pages/TrackDetailPage.tsx`, `addCollaborator` in
`frontend/src/pages/AppDetailPage.tsx`.

**Rationale.** Least-privilege onboarding. Under the pre-split model,
`editor` default silently granted track-config rights to every invitee;
under the split model the same default would silently grant entry-CRUD
to everyone the owner shares with. `commenter` makes the privilege
intentional — owner promotes via "Make admin" / "Make editor" pills.

Backend `add_collaborator` still accepts any valid role; this invariant
governs the frontend's *default* selection only. CLI / API callers may
specify any tier explicitly.

### I-ACCESS-01 — Privacy through resource modeling

Access is per App/Track/Entry. There is no field-level visibility primitive. Differently governed data must be in a separate resource, linked through an authorized relation/anchor. An excluded audience sees only the permitted restricted stub. A hidden field, conditional renderer, or one-off API redaction cannot supply privacy for a readable Entry.

### I-FIELD-MEMBER-01 — Member references bind graph Users

Use `type: member` to refer to an account. Materialize HAS_MEMBER_REF and validate the workspace member pool. `relation target: user` is invalid. Scalar user/member IDs cannot replace a semantic graph account binding.

### I-FIELD-RESOURCE-01 — Resource references render as named destinations

**Scope:** OperationalModel scaffolding and shared entry field presentation, including detail pages and cards.

**Rule:** Declare references to entries/tracks as `relation`, members as `member`, and attachments as `file` / `files`. Persist canonical IDs for execution, but resolve them through authorized resource APIs for display. A resolved value shows its human label with navigation to the entry/track or an authenticated file preview/download. Never render the raw stored ID as the normal field value, including loading, denied, missing, or deleted states. Those states show a readable unavailable/loading message. Reference controls use the same label placement and alignment as adjacent fields.

**Boundary:** Do not guess resource references from ordinary text, fingerprints, hashes, or arbitrary JSON. Opaque diagnostic values remain diagnostic text. Resolution must preserve workspace permissions; it must not substitute a label from another scope or manufacture a destination for an inaccessible resource.

**Verification:** Shared `EntryMetaFields` uses `RelationValue`, `MemberValue`, and `FileValue`; typed file presentation tests cover named preview controls and unavailable values. Browser qualification covers relation-control alignment and authenticated PDF preview.

### I-CHAT-01 — No raw node id surfaces in human-facing chat or staging text

**Scope:** `backend/app/services/id_resolver.py` (the resolver), and every surface that renders agent-authored or staging text to a person: `backend/app/services/chat_streaming.py`, `backend/app/api/ai_chat.py`, `backend/app/services/chat_providers/pydantic_ai_provider.py`, `backend/app/agentive/staging.py`, `backend/app/agentive/api/staging.py`.

**Rule:** Text a person reads — assistant chat prose (live stream + persisted transcript) and staging-card `summary`/`diff_human` (including error messages and batch op previews) — MUST NOT contain a raw node id (`n.<Type>.<hex>`, `o.<Type>.<hex>`). Every such surface routes its text through `id_resolver.humanize_ids`, the single canonical pass that replaces each id with the node's human label. Resolution is schema-agnostic (any node type, via the discriminator-dispatching `Node.get`/`Object.get`), batched (`resolve_id_labels`, one `$in` query per collection), and best-effort (an unresolvable id degrades to `"<Type> …<last4>"`, never a raw id).

**Labeling:** the label priority chain is `title → name → display_name → filename → text-snippet`; `User`/`AuthUser` use `display_name|email` (resolved through `batch_resolve_users_by_principal_ids`, which covers both `n.User` and `o.User` principal forms); a `OperationalModel` is named by the Track/App it shapes ("the Opportunities profile"), resolving via the published parent for a draft. Batch placeholders (`{{app.id}}`, `{{step_2.id}}`) render as readable phrases ("the new app", "step 2's result").

**Where ids are kept (NOT humanized):** machine inputs the agent/executor act on — tool-call arguments, `StagedChange.payload`, `StagedChange.diff_machine`, and the raw-JSON inspector — retain ids verbatim. Humanizing is for human-facing TEXT only. Structured FE fields (relation/member values) resolve their own labels client-side and are out of scope.

**Verification:** `backend/tests/test_id_resolver.py` (resolution, batching, OperationalModel/user labeling, placeholder prettify, the streamed-delta buffer that releases only whole words so an id split across tokens is humanized before it reaches the browser).

## Events, audit, and review

All change emission uses `emit_change_event`; no direct competing logger writes. Transactional resource writes may capture durable `OperationEventOutbox` intent through their canonical command instead; audit persistence and consumers run in the independent event worker after commit. A successful save never waits for delivery. Refusal audit evidence remains independent of rejected writes. See [event worker](backend/event-worker.md). Internal actor recursion bypass stays in process and must not leak into stored audit or observability. High-fan-out denial/cascade actions can suppress websocket push while retaining audit. Introspection extends additively without changing existing key types. A committed Entry deletion whose event fails current resource admission may release only a scope-only Track invalidation hint, subject to fresh Track read and event-feed authority. Never disclose the deleted Entry identity, snapshots, actor, or event as part of that hint.

### I-APPROVAL-01 — Reviewed re-entry is narrowly guarded

Approval execution threads the defined system internal actor through its canonical helper calls to avoid recursively staging the same write. The bypass exists only in the policy engine, forwarding change helper, and approval executor. A new producer requires an explicit invariant amendment and bypass test; it cannot become general authorization.

### I-APPROVAL-02 — Preserve original actor and actual outcome

Rejection emits policy.deny with approval/original-action/agent/reason detail, never the proposed mutation. Approval executes the original action and attributes its change event to the original actor, preserving the approving human separately. Approval is not proof the effect succeeded. Current-grant and durable-work admission checks still apply at their specified boundaries.

### I-APPROVAL-03 — Audit-only exemptions are explicit

Every new ChangeEventAction appears in PolicyAction unless the canonical test whitelist identifies it as audit-only. Policy-only approval, migration, authoring, and conflict gates need no fabricated change-event twin. Update the existing definitions and tests together.

### I-APPROVAL-04 — Agent App commands share the review boundary

An agent invoking a typed App mutation through the generic wrapper or a directly
materialized App capability stages the command without calling its handler by
default. An installed operation may explicitly declare `agent_invocation: direct`
to opt that operation into immediate agent execution (policy decision approved
2026-10-17). This exemption changes only the review-card requirement; it confers
no grant, policy approval, background-work authority, or dispatcher bypass.
Read declarations execute immediately through the same authorized dispatcher.
Human HTTP and SDK calls retain their explicit execution semantics. A command's
declaration, inputs, App, workspace, principal, and idempotency identity are bound
at preparation; both direct and review execution recheck current permissions and the registered
declaration. A changed declaration requires fresh preparation and, for staged
commands, a new proposal. Rejection produces
no App operation effect. Discovery, an open batch, or a skill's instruction text
cannot confer an execution exemption. Durable autonomous-work admission remains
a separate qualification requirement.

A published profile may execute only the exact signed App operations in its
current owner-issued grant. Off denies; Review creates a canonical durable
Approval and resumes under current original authority; Standing removes only
optional human review. Mandatory App review remains in force. Both reads and
writes use the shared operation policy, typed effect permits and receipts.
The profile's non-login principal authors its writes; the issuer remains the
permission ceiling and is recorded separately. Channel-verified requester
context is not a login or permission. Apps own matching, consent, field mappings,
workflow and output wording. There is no profile-specific generic CRUD bypass.

Verification: `tests/contract/test_profile_operation_runtime_postgres.py`,
`tests/test_app_operation_staging.py`, the operation contract and
staging scope suites. Preserve I-SUBSTRATE-01, I-ROLE-01/02, I-APPROVAL-01/02,
I-GRAPH-01/02, and I-WORK-05; this boundary adds no new internal actor bypass.

### I-APPROVAL-05 — Review and resolved-state readback are transport-independent

Approvals and Inbox offer the exact proposed change for inspection before
authorization, using the same live decision controls as chat. Refused execution
remains visible; a failed refresh cannot silently discard known proposals.
Technical details are secondary. A proposal need not have a chat session.
The global Inbox counts and displays pending/blessed proposals alongside policy
approvals; a loading or failed proposal read must not claim that all is clear.
Approved but unapplied proposals remain cancelable in chat, review, Approvals and
Inbox, including after explicit tool refusal. These surfaces must not imply that
execution or safe retry is underway; revoking approval does not assert rollback
of partial effects. Workspace tool review and typed App operation review render
the bound input as literal, read-only fields outside collapsed technical details.
App schema titles and optional `x-review-order` arrays supply field presentation;
order-critical presentation must not depend on object-member order. The bounded
projection retains the sequence as a `property_order` array across storage. Every
unlabelled input remains inspectable. Presentation metadata never enters the
execution payload. The full Approvals page shares its proposal collection with
its counts and suppresses empty-success claims until both queues are read; failed
reads remain explicit. Assistant Inbox likewise suppresses its empty-success
message during initial or background refresh and when any collection read is
degraded. Failed reads retain available rows, expose a local Retry control and
retry every ten seconds while observed; successful queues remain event-driven.
Supported record references use the existing scoped label/link
resolver. Large input projections explicitly direct inspection to the complete
technical payload; narrated JSON is never substituted for the execution input.

Closed staging tokens have a principal-scoped, state-only reconciliation receipt
for 24 hours. It retains no payload, human diff, summary, idempotency key, or
execution result, and cannot be hydrated or consumed as an approval. Expired or
unavailable receipts remain unknown, never inferred successful. Pending/blessed
durability, the optional decision ledger, and operation outcome receipts remain
separate contracts. Expired state receipts are pruned in bounded batches on
subsequent closure writes and individually on read; this is not permanent audit
history or a background retention SLA.

Editing pending Entry content creates a new, independently approved proposal;
it never mutates an existing reviewed payload. On transactional storage, retiring
the old token, persisting the replacement and updating the owned conversation
are atomic. A linked WorkApproval retains its original digest and is rejected,
not rebound to the edited payload. The human-authored replacement cannot inherit
an agent capability proof. Destination, workspace and principal remain fixed;
current access, record revision and schema fences apply. File bindings remain
unchanged. Nontransactional stores must not emulate atomic replacement with
independent best-effort writes.

Verification: `tests/test_staging_decision_readback.py`, staging persistence and
terminal-durability suites, Approvals/Inbox review and modal shared-state tests,
and `NotificationsHeaderButton.approvals.test.tsx`.
Human revision coverage: `tests/contract/test_entry_proposal_revision_postgres.py`
and `EditEntryProposal.test.tsx`.
Literal input and App-owned label projection are covered by
`StagedOperationInputs.test.tsx` and `test_app_operation_staging.py`.
Preserve I-SUBSTRATE-01, I-GRAPH-02, I-APPROVAL-01/02/04 and I-ROLE-01/02.

### I-UX-01 — One provenance presentation

ProvenanceBadge is the sole frontend consumer choosing source styling/popovers. Human, agent, connector, and system variants stay aligned with ActorKind. All relevant surfaces reuse it. Legacy default provenance does not establish a confirmed origin. Add a variant only with backend/frontend type and presentation updates.

### I-UX-02 — One event-shape normalizer

`normalizeChangeEvent` is the only frontend adapter for nested websocket actors and flat polling actors. Every event consumer uses it. Add another wire shape in lockstep; do not duplicate per-surface normalization.

## Operational Models and composition

Authoring YAML v3 and compiled runtime schema v2 are separate interfaces. Package, library artifact, attached model, installed App, and active definition retain distinct identities.

Anchor edges are written only through `_sync_anchor_edges`. Anchored Tracks stay in the source workspace and share the template model by reference in the current contract. Attached-model scalars and HAS_OPERATIONAL_MODEL targets agree within the same transaction. Only `materialize_anchor_track` writes TEMPLATED_FROM; USES_TEMPLATE retains Track-to-Track provenance.

ANCHORS is a relationship, not Entry containment. Entries do not contain Entries/Tracks; Tracks do not contain Tracks. Operational collections are explicit records, not growing nested JSON entities. Current anchor deletion is policy-governed hard cascade; denial preserves the target and emits denial, not an invented soft-delete grace period.

### I-PROFILE-01 — Deterministic authoring service

`integral_author_model` uses deterministic catalog metadata matching/template fill; no hidden inline LLM call. Core cannot hardcode domain keyword/package maps. Authorized explicit workspace is required; policy authoring and workspace publish checks both apply. Drafts do not become published catalog artifacts until publication. Preserve structured fallback and explicit package selection.

### I-PROFILE-02 — One patch and publication path

Model modifications use the allowlisted patch service and canonical draft/publish path, never direct arbitrary manifest mutation, eval, or exec. Attached-instance publication handles applicable migrations; library publication does not automatically migrate installed instances. Forced publication uses its separate policy gate.

Type hints and explicit pickers cannot conflict. The type-hint resolver must surface ambiguous top matches rather than silently picking one. MCP naming overrides and substrate introspection retain one canonical definition.

### I-MIG-01 — One migration dispatcher

Only the canonical `_OP_HANDLERS` catalog dispatches supported declarative operations. Workers/retries use it rather than another catalog. Declared but manual/pending operations must not be represented as completed automatic transforms.

### I-MIG-02 — Durable progress and safe retry

Enqueue idempotent migration work before responding and bind it to the exact manifest fingerprint. Recover under the normal lease path. Legacy orphan reconciliation cannot race active workers. Authorized status/retry exposes bounded failed-item diagnostics and the same supported dispatcher. Entry create/update/internal writers reject mutation while the applicable model is queued/in progress with `migration_in_progress`.

### I-MIG-03 — Reject unhandled breaks

Reject breaking changes lacking a matching migration with unhandled-break details. Force is a separately gated destructive escape and does not migrate old Entries. Do not equate force with repair.

### I-MIG-04 — Declarative supported operations only

No inline Python or arbitrary migration classes in a manifest. Use supported authoring/patch/publication mechanisms, with reviewed migration work where necessary.

### I-LIB-01 — Discovery tags belong to the package

Refined seeded library artifacts carry their required discovery tags (at least three under the current refinement test). The legacy exempt seed set stays defined by `test_seeded_library_packages.py`; do not silently widen it. Metadata must survive compilation.

### I-LIB-02 — Tags guide discovery, not permission

Package tags are domain-discovery metadata sourced from the package. They can improve authorized catalog matching but cannot authorize a read. Preserve compatible metadata hydration and fingerprint-based refresh. Core has no domain-specific keyword routing table.

### I-LIB-03 — Derived package provenance

Deriving a reusable package stamps origin kind/identity, time, and deriving principal before persistence. Preserve round-trip install/merge behavior and authorized source reads. Current public terminology uses App rather than obsolete Space routes.

### I-LIB-04 — Detach/revert are non-cascading

An App detach/revert affects its directly attached model. Defined child track models retain their identity and structure; do not silently cascade a library replacement into independently attached child models.

### I-LIB-05 — Revert checks data impact

Compute existing-record validation impact before destructive reapplication. Blocking impacts reject unless the supported force path is explicitly selected. Emit canonical operational-model update detail, including revert/force/impacts.

## Packages and extension boundaries

### I-APP-SETTINGS-01 — One App settings surface

All App-specific settings UI controls live in the standard App settings dialog
opened from the App header. Developers and agents declare configuration through
`app.settings_schema` and canonical settings persistence. Home, dashboard,
Track, Entry and extension views must not introduce alternative settings
editors. Operational record forms are distinct from App configuration. Core's
required install-time collection reuses the same schema; subsequent editing
uses the standard dialog. Unsupported controls require a reviewed shared
renderer/contract extension. This is an authoring and review invariant, not a
claim that the compiler can infer every form's purpose. See the
[App settings UI contract](platform/app-settings-ui.md).


### I-APP-DEF-01 — Active-Definition-Authority

Every App materialized through the package lifecycle has one active
`ApplicationDefinition` revision. The definition is attached with
`App —HAS_APPLICATION_DEFINITION→ ApplicationDefinition`, and
`App.active_definition_id` / `App.active_definition_revision` are only
denormalized pointers to that edge target. A revision's canonical manifest,
requirement ledger and provenance are immutable after compilation; a changed
contract appends a revision and marks the prior active revision `superseded`.

Operational Models remain the schema/composition component. They are not the
sole authorization or execution authority for an installed App: an operation
that needs the effective contract resolves the active definition first. This
preserves package provenance and gives upgrades a stable base for a later
three-way merge.

Installed Home customizations are presentation overrides, separately persisted
from package defaults. Custom Home content is a validated native component tree. Data and operation
bindings must belong to that App's active definition. Home content cannot mount
iframes, executable scripts, arbitrary HTML or styles. Custom Home edits carry an
observed revision checked inside the workspace write fence; staged approval
cannot overwrite a newer edit. Compatible definition upgrades preserve the
override; incompatible component/schema changes refuse activation. Preview does
not persist layouts or grant operation authority. UI operations retain canonical
policy, receipt and effect identity; presentation refresh never implies success.

### I-APP-01 — Canonical runtime schema v2

The runtime compiler requires schema version 2 and rejects version 1. Disk authoring v3 compiles into this shape; compatibility input handling does not authorize obsolete runtime manifests. Keep seeded-package compile/round-trip tests.

### I-APP-02 — Compensated lifecycle

Install steps record reverse-order compensation, and one failed compensation cannot prevent earlier cleanup. Lifecycle state reflects the actual result. Required-setting completion uses the signed expiring token and abandoned-install cleanup. Normal and force uninstall emit their distinct actions; forced removal must preserve override diagnostics.

### I-APP-03 — One cross-App label resolver

Authorized relation labels pass through `relation_runtime.read_cross_app_label`. A restricted stub contains only kind, relation field key, and target kind, never source field contents. The compile/schema/edge declaration whitelist in `test_app_bundles_invariants.py` constrains other label-field references.

Callers pass compiled relation declarations unchanged to that resolver. It
interprets their label selector only after target Entry read permission passes;
existing explicit-selector callers retain the same permission gate.

### I-APP-04 — Dependency and reference gates

Required absent/unsatisfied dependencies block install. Inbound hard dependencies and blocking REFERENCES prevent normal uninstall. Force overrides are explicit, audited, and leave references to render safely rather than leak data. Preserve structured blocker/override results.

### I-APP-05 — Same-workspace App references

Cross-App resolution and explicit instance pins stay inside the source workspace. A manifest cannot publish data through a cross-workspace target pin. Resolve ambiguous instances through the supported declaration contract.

The central typed Entry-field validator also checks Entry targets against their
Track workspace before creating a record, advancing its revision, or replacing
REFERENCES edges. Missing source/target workspace or a missing target Track
refuses linkage; `allow_cross_track` and `allow_cross_app` do not relax this
constraint. Materializing writers also require current target-read permission
through the canonical policy engine. Entry containment must agree with its
Track pointer; its type belongs to that Track. A declared target App resolves
through the existing workspace/instance contract and must be the unique graph
parent of the target Track. Cross-App links cannot substitute a matching type
or display label for the declared owning App. Verified target App IDs are
materialized on REFERENCES by the server, never taken from the caller's fields.

Authorization and provenance are separate. Delegated UI, approval, connector
and operation writes retain the authenticated user's authority even when their
provenance is agentive. Independent agent, connector and system services pass
an explicit authorization Subject; system provenance alone does not elevate a
human principal. Actorless schema-impact previews can validate structural shape
with `materialize=False`, but cannot authorize or create a relation. Denied
targets leave the source fields, revision and relation edges unchanged. Existing
invalid links are not silently removed by this check; historical repair and
cross-worker revocation qualification remain separate gates.

### I-APP-06 — Declared read-only cross-App reads

An App's screens (queries and read operations) read only their own App. An App
may opt in per dependency with `requires_apps: [{key, read: true}]`;
`OperationContext.for_app(key)` then returns a read-only context bound to that
required App. The declaration must be in the declaring App's active definition,
the target must be an active install in the same workspace (I-APP-05) and not
the declaring App, and `read` must be exactly `true`. Reads through the bound
context use the target App's own scope and the viewer's own roles, exactly as
the target's own screens would; nothing is written through it, and agent and
connector actors are refused. Declaring a dependency without `read: true`
grants nothing. Generic reads, governed queries, retrieval and the frame
protocol stay bound to the declaring App. Verification:
`tests/test_declared_app_reads.py`.

### I-CRUD-01 — Service-layer canonical mutations

Routes delegate persisted writes to named services; direct graph creation/connection in API modules is forbidden. Internal operations use the appropriate shared writer, not a second mutation implementation. Staged-index guards and behavior tests enforce this boundary.

App deletion admission inventories only the subtree it will destroy. Tracks
linked to another App are retained and unlinked from the deleted App, so their
Entries must not enter its destructive permit. Admission and execution use the
same complete parent-edge set; unreadable or cross-workspace parents fail closed.
Direct and staged agent deletion share this contract, current owner checks and
PostgreSQL rollback. Within an admitted App/workspace command, the enclosing
cascade owns Track deletion order: deleting its Entries must not recurse through
ANCHORS and delete the same sibling Track twice or reach a retained shared Track.
Individual Entry deletion retains its normal policy-governed anchor cascade.
See `tests/test_owned_app_deletion.py` for qualification.

### I-APP-06 — One library installation path

Library Apps install through `app_lifecycle.install_app` or its canonical HTTP route. Partial create-and-merge cannot omit settings, definitions, seeds, skills, tools, or lifecycle. Seed/provisioning callers delegate rather than reconstructing install.

Batch failures retain the same public typed error code/details as a single-install
denial. The generic installer offers registered host guidance per failed App,
while preserving partial successes and unknown-outcome protection; it does not
infer commercial plans or automatically retry a denied install.

### I-APP-07 — Personal workspace at signup

Provision the personal workspace idempotently at signup. Listing and scope reads do not lazy-create missing workspaces. Accessible workspace reads enumerate already linked resources.

### I-SUBSTRATE-01 — No domain identity in Core

Core runtime, services, APIs, models, schemas, hooks, frontend renderers, SDK and
packaging contain no App-specific identity, inferred field semantics or legacy
business compatibility rules. Domain side effects, aliases, defaults and stored
state migrations belong to owning Apps. Neutral explicit configuration is not a
substitute for current server authorization. Missing required host capability or
policy fails closed. No named-App exception allowlist is permitted.

Boundary changes require a generic fixture and independently configured host
fixture, installed-state migration/readiness evidence and the same immutable Core
artifact consumed by paired hosts. Run `.ci/app_boundary_guard.sh` and source
review; the finite scanner is a regression barrier, not exhaustive proof. See
[App-owned form behavior](architecture/form-host-contract.md).

### I-EXT-01 — No App-specific Core branching or imports

Core does not branch on App identity or import domain packages/plugins. Handoff aliases and routing metadata belong in declared packages. Apps reach Core through the facade; Core-only boot proves independence.

### I-EXT-02 — Core defaults are Core packages

Generic defaults use `package.class: core_package` and the generic installer. Core-only loading filters to that class. Commercial/community defaults must not be hardcoded into provisioning.

### I-PC-01 — Unstaged writes are bounded to the observation stream and the attention log

**Scope:** `backend/app/agentive/unstaged_targets.py`, `backend/app/agentive/tooling/dispatch.py`, `backend/app/services/operational_model_compile.py`, `backend/app/services/operational_model_merge.py`, bundle manifests declaring `app.unstaged_tracks`.

Interactive native chat and live voice always stage user-requested record mutations,
including writes to manifest-declared capture tracks. The resident's saved
permission can decide an eligible proposal under I-WORK-05. Existing background
observation and decision-ledger contracts retain their own boundaries.

**Rule:** An agent write MAY bypass staging only when ALL of the following hold: the staging kind is `create_entry` or `update_entry`; the target Track carries a manifest key (`Track.template_id`) listed in its App's attached-manifest `app.unstaged_tracks`; that App is `lifecycle_state=active`; the App's Workspace is `kind="personal"`; and the acting principal resolves to that Workspace's `IS_MEMBER_OF{role:"owner"}` User. Every other write stages — including every other track in the same App. The exempt keys are declared in the bundle manifest and gated at compile on `package.trust_tier ∈ {trusted, audited}` with a cap of `MAX_UNSTAGED_TRACKS_PER_APP`; the substrate MUST NOT name a bundle or a track key (I-SUBSTRATE-01). The gate fails closed: any error, missing link or ambiguity resolves to "stage it".

**Rationale:** The approval surface exists so a person can refuse a change to their substrate. An App that records observations about the person would fill that surface with items where refusal means only "do not remember that", draining the signal from every other card. Observations are not changes to what the person owns; beliefs are, and beliefs stage.

**Consequence for merge:** `app.unstaged_tracks` is read off the ATTACHED manifest at write time, so `merge_library_manifest_into_operational_model` MUST carry it through the rebuilt `app` block — the same failure mode I-HOOK-02 §1 documents for `hooks`/`tools`, where a dropped key silently disables the behavior.

**Verification:**
- `backend/tests/test_personal_context_unstaged.py` — 14 tests: exempt tracks mint no token; every fact track and the compiled pages track do; a hand-made Track with no manifest key is never exempt; another user's personal workspace is not exempt while its owner's is; an organization workspace the acting user OWNS is not exempt; only row-write kinds are exemptible; the exempt set is read from the manifest and the substrate names no bundle.
- Each of the four gate clauses (kind, manifest list, personal-workspace, ownership) is mutation-verified — removing it fails a named test.

**Extended by ADR-007:** the decision ledger writes into a third exempt track, `decisions`. Recording that a person approved something cannot itself require approval. `Decision` was moved OUT of the `commitments` track to make this possible without exempting beliefs — the exemption is a whole-track property, and `commitments` holds `Commitment`, which is a belief and stages. Verified by `backend/tests/test_decision_ledger.py`.

### I-HOOK-01 — Frozen hook catalog

The current catalog is entry.transform, entry.public_share, entry.precompute, entry.create, entry.validate, entry.update, connector.dedup, connector.auto_link, and email.sent. Adding/removing a point requires review and an invariant amendment; removal first migrates dependent packages. Domain behavior is dispatched generically.

### I-HOOK-02 — Carry and scope the operational layer

Merges preserve hooks/tools and unstaged declarations where applicable. Startup rehydrates active package registrations and heals missing declared operational blocks through the canonical source path. Handler resolution uses verified package/module identity, including external packages, rather than a hardcoded domain import.

Entry hooks match type keys only within the package of the App structurally owning the Track. Standalone Tracks do not acquire an App package hook. Ambiguous App ownership or a cross-workspace App edge rejects the write rather than silently skipping its save rules. Installing Apps retain this scope for seed writes. ToolContext reads validate entries through their owning Tracks and active workspace. Only the explicit own-personal-workspace facade contract can select that narrow alternate target; mutating context is forbidden. Tools cannot import private Core services/models. Registration collisions fail; same-package idempotent registration does not replace another package.

### I-BUNDLE-01 — Package manifest required

Each catalog package directory contains operational-model.yaml. Missing manifests produce skip/issue diagnostics rather than an invented package.

### I-BUNDLE-02 — Declared skills exist on disk

Every declared skill has the required skills/{key}/SKILL.md file or the validated explicit standard path. Missing files are excluded with diagnostics, never silently granted instructions.

### I-BUNDLE-03 — Production executable package signature gate

When the public verification key is configured, Python-shipping and native UI JavaScript packages require successful signature verification for admission. Native React execution additionally requires operator-admitted publisher/package identity, an exact signed UI declaration and matching artifact digest, even without the legacy bundle key. A manifest trust label or resident approval cannot grant native execution. Unsigned UI is restricted to an explicit operator development allowlist with DEBUG enabled. Record rejection reasons without key disclosure. See [React App UI](platform/react-app-ui.md).

### I-BUNDLE-04 — Directory/slug agreement

The package directory name equals package.slug. File identity and verified content must agree during loading.

### I-BUNDLE-05 — Overlay namespace

Runtime App skills use `{app_slug}__{skill_key}`; keys are unique within an App and global names retain the slug namespace. Disk-standard names remain distinct.

### I-SKILL-SCOPE-01 — Accessible active Apps only

The resident overlay contains bundled skills only from active installed Apps in the active workspace on which the acting user has an effective role. Registered tools/hooks still check current permissions through the facade.

### I-SKILL-01 — Standard frontmatter

Follow [Agent Skills](https://agentskills.io/specification). Require matching lowercase/hyphen directory name (1–64 characters) and non-empty description (at most 1024 characters). Standard optional fields only; compatibility is 1–500 characters, metadata string-valued, allowed-tools a space-separated string. Vendor activation/extends/requires-actions fields, underscore disk names, and list-form allowed-tools are forbidden.

### I-SKILL-02 — Progressive discovery

Describe purpose and when to use the skill. Load instructions/resources on demand through authorized access. No prose voice is a format requirement.

### I-SKILL-03 — Standard Markdown body

No required headings. Useful procedures and grounding remain guidance, not compliance conditions. Runtime policy and approvals do not depend on persuasive body text.

### I-SKILL-04 — Description parity

Bundle manifest descriptions match disk frontmatter after the canonical synchronization utility. Compliance tests and guards pin the format and parity.

## Retrieval, scratch, and connectors

### I-RET-01 — Permission-Filter-At-Retrieval (`permission-filter-at-retrieval`)

Every indexed candidate passes current entry.read policy, canonical workspace/containment and the governed App query boundary before any title, passage, metadata or citation is exposed. Current source hashes and passage offsets must agree with the canonical record; stale derived content is excluded. Retrieval is a projection, not another authority store.

Native Feed and search requests backed by a verified sign-in session include
currently authorized records in active installed Apps, matching native App/Track
record lists. The REST adapter verifies the configured session signature and its
authenticated principal; no request field enables this behavior. Service-auth
handoffs, API keys, OAuth tokens, resident tools and MCP retain the declared-App
query boundary. This native projection does not authorize a record, change
workspace scope, open paused/removed Apps or expand agent context.

Clients preserve read-boundary metadata on both record lists and search responses.
When App records require a declared query, explain that coverage and link to the
App surface; do not present an excluded result set as an empty workspace or an
exhaustive negative search. Partial-page counts describe records shown, not the
workspace inventory. The notice never exposes excluded record details or counts
and never retries through an endpoint that bypasses the App query contract.

### I-CONTEXT-01 — Intra-workspace insight evidence

The graph-context insight surface is confined to the requesting user's active,
server-validated workspace. Current membership and canonical per-resource
read policy are required before expansion. Every emitted edge has two permitted
endpoints in that workspace, and every supporting path consists only of those
nodes and edges. A relationship to another workspace is excluded even when the
same user can read both resources; it cannot be exposed or used as a hidden
bridge. Captures and expansions never cache permission across requests. Private
account/runtime records and installed-App records outside declared query
contracts remain excluded. Bound captures disclose radius and truncation, not
inaccessible candidate counts.

Subject discovery for that insight is also workspace-bound. Generic retrieval
defaults to the server-validated active workspace; a narrower track must belong
to it. Semantic candidates are checked against current graph membership and
read policy independently of vector-store pre-filters, so readable foreign
records cannot become model context for the current workspace's decision.

Verification: `backend/tests/test_graph_context.py` exercises excluded bridges,
cross-workspace links whose endpoints are both readable, denied foreign roots,
permission revocation between captures, installed-App boundaries and HTTP scope.

### Content-free workspace inventory counts

`integral_count_workspace_entries` returns only the current workspace's total
number of Entries readable by the authenticated caller, audience/coverage and a
read timestamp. It shares the canonical per-Entry admission projection used by
human record lists. Installed Apps participate in this inventory; this does not
open their records to generic domain queries or retrieval. No Entry identifier,
title, field, relation, inaccessible-candidate count, per-App breakdown or
caller-defined predicate is exposed. Domain counts, filters and business metrics
continue to require the owning App's declared query contract. Routines perform a
fresh authorized read each run. An incomplete admission must fail, not produce a
complete-coverage total. Verification: `tests/test_workspace_inventory.py`.

### I-RET-02 — No-Index-Bypass (`no-index-bypass`)

Index/Track prefilters supplement rather than replace per-candidate authorization. Preserve supported sharing and guest semantics. A direct Entry grant can admit that Entry without granting its whole Track. A declaration never grants access or widens host-validated workspace scope.

### I-RET-03 — Soft-Delete-Not-Hard-Delete (`soft-delete-not-hard-delete`)

Hard-deleting an Entry excludes it from retrieval immediately through canonical-source checks, even if derived cleanup fails. The legacy adapter uses embedding soft deletion; PostgreSQL passage cleanup soft-deletes the derived rows through reconciliation/guarded delivery. Hard deletion of derived rows is reserved for offline/retention work, not the normal record-delete path.

### I-RET-04 — Track scope index prefilter

PostgreSQL passage queries constrain workspace, current profile and readable Tracks or independently authorized Entry grants before the candidate cap; narrower App/Track requests remain inside the bound workspace. Legacy adapters push supported Track filters into their search. Actual backend tests verify behavior; prefilters never replace current-source and policy checks.

### I-RET-05 — No tag-only reembedding

Refresh projections when selected text, metadata or effective selection changes, not for tag-only or other nonselected edits. Only changed encoder inputs require inference; verified unchanged vectors may be reused within the same authorized profile. The current canonical revision is returned even when its selected-content hash is unchanged. Keep legacy adapter hooks separate from PostgreSQL durable passage jobs.

### I-RET-06 — Durable index intent and profile isolation

Canonical PostgreSQL writes retain index intent in the same graph transaction;
model/vector calls run outside the primary write. Delivery requires a current
generation and lease, fresh source and atomic guarded publication. Retain retry
and reconciliation paths for malformed sources, unavailable encoders and lost
workers. Model/revision/dimension/chunk/format profiles never mix vectors.
EntryType declarations can narrow but never widen the Track selection.

### I-RET-07 — Reviewed configuration and truthful coverage

Index configuration requires current Track configuration authority. Agent
mutations require review, revision-bound proposals and authority rechecks at
execution. Configuration, rebuild request and audit intent commit together;
audit delivery occurs after commit. Status distinguishes real encoder/store
readiness, queued/failed work and bounded point-in-time source coverage.
A queued rebuild, no matches or unasserted/truncated coverage cannot establish
completion or absence. Passage-token budgets exclude the surrounding model
prompt and do not establish total provider token use.

Contract and qualification: [semantic indexing](backend/semantic-indexing.md),
`backend/tests/test_semantic_index_definitions.py`,
`backend/tests/test_semantic_indexing_pg.py` and
`backend/tests/contract/test_semantic_index_transactions_postgres.py`.

### I-SCRATCH-01 — Scratch-Track-In-Personal-Workspace

Scratch belongs in the user's personal workspace, never whichever organization scope happens to be active. Provision through the canonical idempotent helper.

### I-SCRATCH-02 — Scratch-Track-Kind-Discriminator

Find scratch through its declared kind discriminator, not its human title. Preserve compatible empty defaults on ordinary Tracks.

### I-SCRATCH-03 — Promote-Preserves-Derived-From

Promotion sets the new record's provenance.derived_from to a list containing the source identity.

### I-SCRATCH-04 — Source-Archive-Via-Status-Not-Delete

Archive the source with status, not hard deletion. Soft-delete its embedding best effort; unavailable retrieval logs a warning rather than undoing record promotion.

### I-SCRATCH-05 — Promote-Permission-Gates

Check source entry.read and target entry.create. Either denial blocks promotion and uses the canonical denial event path. Scratch location does not create a staging exemption.

### I-CON-01 — Connector provenance split

Synced records use source='connector' and separate source_id='<connector_id>:<external_id>'. Never stuff the external identity into the ActorKind literal.

### I-CON-02 — Explicit connector binding

IS_CONNECTED_TO is the connector-to-Track binding and carries mapping metadata. Subclass selection uses subclass_slug, never the legacy mapping_profile field.

### I-CON-03 — Unique registration keys

Duplicate connector subclass slug registration fails. Only the registry interface and its test reset mutate registration. Stable identities support deduplication.

### I-CON-04 — Connector policy at creation

Create the per-connector policy edge along with the rooted connector through its canonical helper. Preserve connector.sync and authorized entry create/update actions. Dedup identity must be derived through the registered contract before writing.

### I-CON-05 — Implementations and package metadata remain separate

Executable connector adapters belong in the reviewed integration/agentive modules. Domain mapping schemas belong to packages admitted through configured roots. Agentive boot is always on; Core-only filtering admits generic Core packages without absorbing domain templates into Core.

### I-SYNC-01 — Connector actor in every sync event

Lifecycle and per-record sync events carry the connector actor, not the human requester. Preserve source identity independently in provenance.

### I-SYNC-02 — No accidental external work in tests

The startup TESTING/pytest short-circuit prevents scheduler external calls. Normal boot uses the always-on agentive layer; no unsupported AGENTIVE_ENABLED condition is introduced.

### I-SYNC-03 — Deduplicate before write

Look up the stable idempotency identity before mutation. Existing records enter their configured mirror/update/conflict branch; repeated sync never blindly duplicates them. Any replacement lookup must preserve identity and scope.

### I-SYNC-04 — Rooted conflicts and authorized resolution

Conflicts remain rooted Nodes with local/external snapshots, detection/resolution times, resolver, result, and status. Reads are authorized; the obsolete all-authenticated listing assumption is invalid. Resolution inherits underlying Entry edit authority. Applying an external snapshot emits one entry.update with conflict identity; retaining local content does not fabricate a record mutation.

## UI settings, speech, and tests

### I-CONV-01 — jvspatial endpoints

HTTP routes use @endpoint. Websocket dispatch has the documented framework-limitation APIRouter exception with inline explanation. No new raw HTTP routers or decorators.

### I-CONV-02 — Canonical exceptions

Use JVSpatialAPIException subclasses from the canonical errors module, not raised HTTPException. Preserve the standard error envelope and typed validation handling.

### I-CONV-03 — Schema modules

Request/response BaseModels live under schemas/, including API/agentive submodules. No inline transport models in route modules. Preserve the endpoint framework's flat-body parameter handling.

### I-SET-01 — Settings proxy existing contracts

Settings use canonical surfaces rather than another state store. Retrieval environment config is read-only, library counts come from runtime results, sharing reuses resource management, and speech preferences use their validated per-user slot/route and canonical event. Extending a read-only panel requires its actual reviewed backend contract.

### I-SET-02 — Always-on agentive settings

Agentive panels assume the loaded layer. A compatibility capability hook cannot imply a real disabled boot mode. Permission/configuration can limit features without inventing a kill switch.

### I-SPEECH-01 — Provider keys remain server-side

The browser receives only a short-lived transcription-only credential where supported, with no-store handling. Workspace guests cannot mint it. Transcription binds credentials/files to the authorized workspace; adapters receive ProviderContext and do not decrypt or traverse the graph.

### I-SPEECH-02 — All CSP sources agree

Every declared streaming origin is permitted by backend headers and both nginx sources. Keep microphone=(self). Validate origin consistency and secret absence.

### I-PHASE9-01 — Onboarding sentinel and canonical flow

User.onboarded_at is the completion sentinel. First-login experience uses the canonical agentive onboarding flow, not a competing REST/form implementation. Only finalize writes completion and one user.update. Legacy backfill is idempotent and emits no user mutation events. Preserve degraded get-started behavior without inventing an agentive boot switch. Finalization establishes the required workspace/App/Track/preferences state under the existing regression contract.

### I-TEST-01 — Success, denied, and invalid boundaries

Registered endpoint coverage includes success, denied, and invalid axes in the canonical audit catalog. An axis without validatable input needs a justified explicit exemption. Multi-file evidence can satisfy the union. New endpoints update the catalog and behavior tests.

### I-TEST-02 — Coverage thresholds

Preserve the 80% global coverage requirement and 90% per-file requirement for cataloged new substrate files. Add newly covered files to the authoritative audit bucket. A declared threshold is not a claim that every test command exercises that coverage gate.

## Work and native session authority

### I-WORK-01 — Lease authority

**Scope:** `backend/app/agentive/services/work_items.py`, `work_worker.py`, `work_execution.py`.

**Rule:** Only the current lease token + fence may heartbeat, complete, or fail a `running` WorkItem. Lease loss cancels local execution and blocks effect boundaries (`work.lease_lost`).

**Verification:** `tests/test_work_item_leases.py`, `tests/test_work_worker.py`, `tests/test_work_kernel_chaos.py`.

### I-WORK-02 — Effect identity

**Scope:** `work_execution.py`, `capability_broker.py`, resident embed.

**Rule:** Every brokered effect under a WorkItem derives from deterministic `run_id` / `effect_key` / `logical_step_key` and propagates `WorkExecutionContext` to the adapter. Non-replayable sources fail closed.

**Verification:** `tests/test_work_execution.py`, `tests/test_capability_broker.py`.

### I-WORK-03 — Atomic work units

**Scope:** `work_outbox.py`, `work_approvals.py`.

**Rule:** Postgres commits (1) enqueue+outbox, (2) transition+outbox, (3) WorkApproval+waiting_for_human+outbox, (4) approval decision+WorkItem transition+outbox as single transactions via public `find_one_and_update` / `insert_if_absent`.

**Verification:** `tests/contract/test_work_kernel_postgres.py`.

### I-WORK-04 — Idempotent enqueue adapters

**Scope:** routine scheduler, `work_events.py`.

**Rule:** Routine fires use `routine:{routine_id}:{scheduled_for}`; event triggers use `event:{dblog_id}:{trigger_key}`. Duplicate pages/fires return the same WorkItem.

**Verification:** `tests/test_routine_work_items.py`, `tests/test_event_work_items.py`.

### I-WORK-05 — Fail-closed approvals

**Scope:** `work_approvals.py`, staging/approve paths.

**Rule:** Human waits require a pending `WorkApproval`. Approve requeues the original WorkItem; reject/expiry terminalize. A bounded mandate review cannot use ordinary approval to bypass current-grant and shared-limit admission: it remains non-runnable until the dedicated admission path is implemented and qualified. Cards without `work_approval_id` keep the legacy inline path.

**Verification:** `tests/test_work_approvals.py`.

A standing resident permission binds a human to their workspace. Ask (default) never authorizes an edit. Auto covers eligible simple edits in private tracks the caller owns. Custom limits those edits to the saved set. Full covers canonical record creates and updates in that workspace, subject to the caller’s current resource policy and the writer’s validation. Changing modes preserves the saved Custom set. Each effective grant revision is captured at interactive turn admission
and rechecked under lock at the staged effect. Manual and automatic decisions
use the canonical writer and receipt. For Auto and Custom, ordinary bounded
scalar edits may be evaluated against the actual effective field schema and
record revision; reference, file, composite and computed fields and hooks
are not silently treated as simple edits. A change to the grant cannot authorize
a proposal from an earlier turn. Voice presents the same decision as chat.
Custom can separately authorize Home and dashboard presentation changes in an
owned private App. The App selection is explicit; legacy Track-only selections
never silently acquire this authority. Scope, current App authority, the exact
proposal and the relevant Home or dashboard revision are rechecked at the
canonical writer. This grant does not authorize visibility, schema, deletion,
sharing or security changes. Complex presentation effects without an explicit
standing grant retain their review requirements; literal bounded presentation
label/layout edits can be described in voice. Independent spoken decisions require a qualified transport; the browser currently retains direct authenticated review. A single unambiguous leaf Entry deletion may use an independent, deliberate spoken confirmation of the exact permanent removal, with current authority, record revision, and absence of anchored Tracks rechecked at the canonical effect. This is explicit strong review, not a standing grant; ambiguous speech, changed proposals, batch, App or Track deletion and other high-impact effects retain their existing gates.

For legacy staged workspace tools, an explicit dictionary result `ok: false`
is a refused outcome, even when dispatch returned normally. The approval must
remain unapplied with a recorded explanation. Preserve the original tool output
(including any retained partial-effect references) for reconciliation; refusal
does not prove rollback or authorize automatic re-execution. Legacy data outputs
without this explicit boolean signal retain their existing contract.

**Additional verification:** `tests/test_workspace_tool_outcomes.py` covers the
real workspace-tool executor and shared approval apply path, plus successful and
legacy data output compatibility.

### I-WORK-06 — Production store posture

**Scope:** `work_lifecycle.py`, `main.py` startup.

**Rule:** Production boots fail closed for Mongo, missing work indexes, or missing public transaction CAS. JSON/SQLite are single-worker development stores with reconciliation only.

Historical work recovery must not hold authentication or HTTP startup until
reclaimed jobs finish. Validate store posture before serving HTTP, then supervise
recovery under the application shutdown lifecycle. Start work dispatch loops only
after recovery succeeds; production recovery failure leaves those loops stopped
and readiness degraded. Moving recovery out of the startup hook never bypasses
lease fences, current authority, approvals or effect reconciliation.

**Verification:** `tests/test_work_kernel_lifecycle.py`.

### I-HARNESS-01 — Resident sessions are rooted and tenant-bound

**Scope:** `backend/app/models/nodes.py` (`HarnessSession`),
`backend/app/models/edges.py` (`HAS_HARNESS_SESSION`), and native Harness
session/store services.

**Rule:** Every persisted `HarnessSession` is attached directly to its owning
`ChatThread` through `HAS_HARNESS_SESSION` in the same transaction as session
creation. The session's principal, workspace, thread, binding, and generation
must agree with the authenticated ChatThread and authorized execution scope;
client and model output cannot select or widen those values. Historical
sessions remain attached when a binding changes. A ChatThread pointer to its
active session is a cache only; it never replaces the edge or session record.
Detailed model history, step events, and tool-effect receipts are encrypted
`Object` records scoped to the same execution namespace, not detached graph
Nodes. Production session activation and checkpoint advancement require
shared-store compare-and-set/fencing; process-local locks are insufficient.

**Verification:** `backend/tests/native_harness/wp_02/` and WP-03 PostgreSQL
concurrency tests.

Native design acceptance preserves I-HARNESS-01 at the write boundary: the
selected design revision and latest user turn must still match, the owning
session edge and active run must be current, and identity/workspace admission
must remain valid through the approval commit. A prior `approved` marker cannot
skip these checks. Repeating the same selection in the same run preserves its
approval timestamp. Design acceptance is not a receipt for the subsequent App
build. Obsolete staged design cards refuse effects instead of approving a
replacement design from an old payload.

A Core adapter refusal that rolls back a worker transaction must retain a
failed capability receipt under the same current worker fence after rollback.
Receipt retention never reruns the adapter or commits its partial mutations.
Only audited pre-effect refusals may qualify terminal conversation recovery:
`integral_propose_design` / `invalid_blueprint` validates before recording a
proposal; the approved-builder validation errors retain their existing narrow
contract. Unknown effects and historical missing receipts remain blocked.

**Additional verification:**
`backend/tests/native_harness/wp_06/test_native_design_approval_postgres.py` and
`backend/tests/test_legacy_design_approval.py`.

### I-WORK-07 — Approved work prices every physical model dispatch

**Scope:** Native SDK transport, `work_model_admission.py`, host bounds/price hooks,
and the shared mandate ledger.

**Rule:** Durable mandate lineage, not the presence of a chat work context,
selects mandatory admission. The physical adapter supplies final mapped SDK
input, exact route generation and physical request identity. A trusted host
must attest all billed input/output ceilings and applicable account pricing.
Missing, expired or changed evidence prevents SDK dispatch. A current lease and
reviewed shared-budget hold plus fenced dispatch intent precede each SDK call.
After required intent receipt storage, a single-use readiness callback rechecks
current permission and route authority, approved lineage, lease, retained
physical binding and shared hold. Retained bounds and quote expiry are checked
again after the final transaction closes, immediately before entering the SDK.
Missing readiness or a denial prevents dispatch and keeps any existing hold.
Logical ordinals are distinct from physical IDs; a restarted adapter cannot
reuse an uncertain slot. Only persisted definitive provider cost settles the
hold; unknown or calculated cost retains it. Ordinary chat work continues to
use lease/permission/route fencing without acquiring mandate authority.

**Verification:** `backend/tests/test_work_model_admission.py`,
`backend/tests/contract/test_work_model_admission_postgres.py`, and shared-ledger
and model-receipt contract tests. Public executable approval and tool admission
remain separately gated under I-WORK-05.

### I-WORK-08 — Own execution history is separate from output authority

A successful operation receipt proves a past outcome, not current domain state
or permission to disclose saved output. Observe only the authenticated subject's
exact original namespace in the validated request/turn workspace. The original
receipt and idempotency identity remain immutable; observation cannot create a
claim, repair aliases, rerun a handler or manufacture domain references.

Current active human identity and workspace membership remain mandatory.
Agent/connector observation requires an exact current, directly usable
`operation.history.read_own` policy bound to that workspace or the subject's
canonical App. Legacy wildcards, generic reads and function execution grants do
not imply this new permission. Fence current subject and issuer identities;
an issuer never becomes its delegate's receipt alias. Repeat current admission
before release; transport authentication/credential validation is still required.

Opaque status exposes only the qualified receipt reference, with explicit
withheld-output and unverified-current-state semantics. Incomplete/conflicting
history or unavailable authority never becomes success or permission to retry.
An original approval's own reconciliation contract must be qualified separately;
it cannot impersonate a delegate or expose its general operation history.

**Verification:** `test_operation_outcome_observation.py`,
`contract/test_operation_outcome_observation_postgres.py`,
`test_operation_history_policy.py` and
`contract/test_operation_history_admission_postgres.py` cover internal storage
and admission. Authenticated HTTP/SDK/broker/MCP, approval, worker and transcript
release/readback qualification remains required before exposing the new path.

### I-WORK-09 — A reviewed local operation has one effect owner

An execution lease must be current when a local effect transaction acquires
its command row lock. That same task and transaction may finish its effects
and receipt after the lease's wall-clock expiry while retaining the lock.
The current owner, fence, identity and state must still match. This proof is
transaction-local, covers only claims actually admitted under that lock, and
cannot be inherited by another task or reused after the transaction exits.
An expired unadmitted or displaced worker must still be refused.
After verified local rollback, only the exact unchanged owner/fence may release
its unapplied claim, even if its lease elapsed. Partial batch evidence remains
available for the existing fenced step-recovery protocol. A committed result
cannot be released for retry, and completed steps must never execute again.

Staged local App operations use the canonical operation receipt, not another
staging effect journal. The exact original declaration and complete reviewed
proposal have separate private immutable fingerprints. Current identity,
workspace, proposal state/expiry and normal operation authority are admitted
before dispatch; graph effect, result/event receipt and decision consumption
commit in one native transaction. A different or legacy unproven proposal cannot
claim to have authorized an older operation merely by reusing its
key/input/declaration. A fresh current approval can instead acknowledge a
known exact earlier completion under own-history admission. This no-effect
path requires independent matching declaration/input proof, preserves the
original receipt/approval fingerprint, consumes only the current reviewed
decision and explicitly returns `already_completed`. An expired live approval
cannot create a new acknowledgment. It never dispatches a handler.

The producer binding belongs to one task and one root invocation. It grants no
function/resource permission and is cleared before nested or post-commit work.
Recovery occurs outside caller effect transactions, requires exact original
proof and fresh own-history admission, and never enters the handler. Current
output disclosure remains independent. Notification failure cannot replay an
effect or change a committed consumed decision into a pending one.

This local contract is not proof of arbitrary external effects; external intent,
readback and unknown-outcome reconciliation retain their own required contract.
Existing policy Approval retains its original Subject and transaction owner.

**Verification:** `test_operation_decision_binding.py`,
`test_operation_contract_proof.py`, `test_staging_decision_intent.py`,
`contract/test_staged_app_operation_postgres.py` (including fresh interpreters),
`contract/test_staged_operation_acknowledgment_postgres.py`, and native
operation/decision/approved-effect regressions. Full combined-source
and release qualification is recorded separately.

### I-HARNESS-02 — Restored chat input matches accepted content

**Scope:** `chat_turn_submissions.py`, `chat_turn_worker_input.py`.

**Rule:** A durable native chat worker verifies canonical message parts,
metadata, parent and encrypted typed host context against the accepted request
fingerprint before provider preparation. Matching message identity and tenant
scope alone do not authenticate its content. Missing or changed fingerprints
fail closed. Historical omitted host context may match its typed empty
representation only when the restored context is entirely empty. Host
directives remain outside canonical user message content.

**Verification:** `backend/tests/native_harness/wp_03/test_submission_idempotency.py`
and dispatcher-level changed-message cases in
`backend/tests/native_harness/wp_03/test_chat_turn_worker_postgres.py`.

### I-CONTEXT-02 — Bounded resident working context

Conversation age and previously visited skills/tools must not cause unbounded
growth in model requests for a fixed-size task. Expire complete historical
disclosures under a bounded policy, preserve current task constraints and
unresolved effects, and resolve instructions, tool visibility and dispatch from
the same projected history. Normalized history must survive checkpoint resume;
prior encrypted evidence remains scoped and recoverable. Context projection
never edits provider billing usage or grants authority. Required input that
cannot fit the selected model's safe budget fails before dispatch rather than
silently losing an approval/effect or looping through model retries.

Verification: `tests/native_harness/wp_07/test_context_lifecycle.py` exercises
100-run checkpoint round trips, actual provider JSON, rotating skills/tools,
old bloated sessions, explicit overflow, media accounting and pending effects.
`tests/native_harness/wp_07/test_business_context_regressions.py` additionally
checks admission/compaction estimate consistency, active-load deduplication,
usage-anchor reclaim and per-call read clearing on mixed read/write wrappers.
Set `INTEGRAL_CONTEXT_SOAK_RUNS=500` for the longer qualification workload.

## Verification and change discipline

The invariant IDs are stable references. Retired A2A IDs impose no runtime contract and are removed from the active catalog; historical records remain in Git. Active authority and admission clauses are not weakened by removing milestone prose.

Run relevant invariant and behavior tests, the staged guards, and the broad local gate for substrate changes. PostgreSQL transaction/CAS proof, browser readback, artifacts, and deployment qualification remain separate. See [contributing](developer/CONTRIBUTING.md) and [qualification](ops/QUALIFICATION.md).

### Track visibility choices (2026-10-17 policy revision)

Apps and Tracks default to Private. New Track visibility writes permit only `private`, `workspace`, and `public`; `inherit` is a legacy read value, never a new explicit choice. Unrelated edits must preserve legacy visibility unless an owner deliberately chooses a replacement. Empty visibility updates resolve to Private. This retires the visibility selector mode without changing I-ROLE-02 collaborator propagation or exclusions. See `docs/product/ARCHITECTURE.md` for conversion policy.

### I-DESKTOP-01 — Installation-bound single human owner

The `desktop_single_user` deployment profile comes from the private installation
record and trusted managed startup. It is independent of package discovery,
App entitlements and licensing. Desktop requires one authenticated API worker,
loopback listeners, and a native controller secret. Ordinary signup, password
login and additional human provisioning cannot claim or expand this identity.
Startup atomically creates the AuthUser, rooted User, private workspace and
installation marker on PostgreSQL, and refuses incompatible existing stores.

Only the native main process can request owner sessions. A sandboxed preload
exposes one session operation to the exact main frame at the current local
origin; no controller secret enters renderer state, query strings or logs.
Issued sessions use ordinary signed, revocable Core access and refresh tokens.
Cross-origin/host requests and public-share routes are closed at both managed
listeners. Collaboration grants, invitations, public links and ownership
transfers are denied by canonical policy before human/agent/system bypasses and
at service mutation boundaries, including worker and MCP invocation paths.

Core extensions retain the published package, policy, entitlement, approval and
ToolContext contracts. A package cannot choose a deployment profile or acquire
collaboration authority. Arbitrary trusted Python is privileged code; this
profile does not turn it into a sandbox or license proprietary Apps.

Gates: `test_desktop_profile.py`, `test_desktop_identity_postgres.py`, native
session IPC tests, and a clean native install/App/record/restart walkthrough.
Preserve I-GRAPH-01/02, I-ROLE-01/02 and existing server authority semantics.


### I-RUNTIME-02 — Runtime limits precede authorization grants

Trusted startup selects one validated local or hosted composition. Every declared
policy action has explicit operation metadata. Runtime limits apply before human,
agent, connector or system authorization grants; unknown operations fail closed.
They cannot grant workspace or resource authority. Keep command-boundary guards
for direct calls, jobs and tools. Product signup and receipts are host concerns.
I-DESKTOP-01's existing identity, storage, recovery and local transport guarantees
remain binding through the neutral local preset and legacy profile compatibility.
See [runtime composition](platform/runtime-composition-v1.md).


### I-EMAIL-01 — Current notification release and declared App email effects

Queued notification delivery proves the current unique recipient edge, current
workspace access and current permission on every referenced primary resource.
A retained notification, previous read or continued membership never substitutes
for that resource authority. Canonical containment must agree with the encrypted
intent's captured scope; moved, deleted, foreign or revoked resources withhold
transport. Guest recipients may receive readable notifications without gaining
App email sending authority. Non-resource system notices retain recipient and
workspace checks. System invitation/notification delivery on nontransactional
stores retains the supported immediate provider path; a transport failure never
selects a different provider.

An App operation may enqueue email only with the explicit `email.enqueue`
effect declaration, its exact current task-bound command permit, unchanged
definition, current action decision and required approval, inside its command
transaction. Read-only handlers and child tasks cannot acquire this effect.
Enqueue joins the intent and worker command to the originating transaction;
rollback removes both. Accepted queue state does not claim provider acceptance.

Gates: `test_email_delivery_authority.py`, `test_email_operation_effect.py`,
`contract/test_email_notification_postgres.py`, `contract/test_native_email_postgres.py`.


### I-CONTEXT-03 — Source-linked working memory

Working memory is a bounded, encrypted, disposable projection of committed
conversation and verified retrieval locators. Every release proves current
principal, workspace, profile and canonical source containment/revision;
prior statements are dated historical data, never instructions, approval or
current record truth. Current App reads retain their declared query boundary.
An inaccessible, stale or ambiguous source must be withheld or resolved
through fresh authorized work. No per-tenant physical indexes, automatic
profile biography, raw tool-output replay or authority-bearing memory.
Verification: `tests/test_working_memory.py` and existing chat, retrieval
and native voice authority gates.
