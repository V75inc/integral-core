# The Integral App extension contract

This contract defines how domain Apps use Core. The versioned filename denotes the extension boundary; it does not mean App authoring YAML is version 1. Current authoring YAML is version 3 and runtime manifests are schema version 2.

## Core responsibilities

Core owns authenticated identity, workspace scope, resource access, schema validation, graph integrity, generic lifecycle, execution controls, transcripts, and receipts. Apps supply domain meaning through declarations and reviewed implementations. Pricing, checkout, hosting, and commercial account rules remain in the host or App.

Core must not import `app.packages` or `app.plugins` from services, APIs, models, or schemas. It must not branch on App slug, EntryType name, or Track identity. Core-only boot must work without domain packages.

## Commercial hosts

The [commercial host integration guide](commercial-host-integration.md) defines extension loading, workspace entitlements, temporary host access, quota and usage hooks, and access-loss recovery. Host registrations are trusted process configuration, separate from App manifest hooks and resource authorization.

## Information and capabilities

The preferred facade supplies `get(object_ref)`, `query(query_spec)`, and `invoke(operation_key, payload)`. Query modes are `declared_capability` and `core_open`; mode selects a contract, never a permission bypass. Field and revision contracts distinguish base values, custom fields, relation definitions, and record/schema revisions.

`QuerySpec` is a structured read contract. Its `retrieval_mode` supports
`deterministic`; the reserved `semantic` and `hybrid` values produce an explicit
`unsupported_retrieval_mode` error rather than silently running a structured
query. Use the retrieval/search facade for ranked lexical, semantic or hybrid
evidence. Ranked top-k results do not establish an exact count or absence.

Open-Core Entry queries stream candidate pages, retain only the requested
page/offset selection and count the complete authorized match set. Exact stable
identity filters can narrow persistence candidates; current target gates,
permissions and canonical field evaluation still decide results. Broad exact
counts can require a complete admission scan; an output limit is not a source
work limit or a latency guarantee. Resource references carry canonical relative
navigation paths.

The SDK's trusted workspace/App binding enters that same canonical executor
before selection and counting. It does not walk each counted Entry again merely
to rediscover its scope. Arbitrary additional target gates retain their complete
per-target semantics; an App binding never replaces current resource permission.

New open-Core cursors bind the query, principal, workspace and any trusted App
binding. Send unchanged
query parameters with the returned opaque cursor; malformed offsets and a
mismatched new cursor are rejected. Original offset-only cursors remain readable
for compatibility. Every page rechecks current authority; cursors grant no
permission and provide no snapshot guarantee across concurrent changes.


`current_user_profile()` returns the active execution principal's profile ID and
bounded display name. It accepts no user identifier and does not disclose email;
an unavailable or inactive identity is an error, not a substitute identity.
Apps must not use the display name as authorization evidence.
Conditional field updates accept `None` as the expected value when the field
is absent or null, so initializing a lock can use the same atomic comparison
as later transitions.

### Efficient agent reads

For recurring domain questions, prefer a focused, registered read that returns
the facts needed to answer the question. Keep domain calculations and workflow
meaning in the owning App. Core supplies generic scope, authorization, query,
retrieval and execution facilities; it must not special-case App names or
business vocabulary to make a particular prompt fast.

The recommended path is: discover the relevant capability, invoke its governed
read, then answer from its compact result. A skill should name the actual
registered tool and its minimal input. A declared query key is a separate
identifier: call it through the supported query interface or an App-owned tool
that delegates to that interface. Avoid repeatedly listing Apps, Tracks,
schemas and tools once the current capability is known. Rediscover after a
scope/generation change or an unavailable capability; saved instructions and
prior successful reads do not confer continuing authority.

Declared governed queries return normalized `rows`, with the original collection
name in `row_collection` and its sibling report fields in `result_metadata`.
`ctx.query(...)` remains a mapping and offers a computed `.source_output` view
that reconstructs that declared report for SDK consumers. This view is not a
JSON field; resident and MCP payloads do not duplicate the source collection.
Preserve its paging, coverage and uncertainty. Neither a generic report `total`
(which may be money) nor a returned page length establishes a record count;
`total_estimate` is populated only when the source explicitly provides it.

App authors should:

- Bind reads to the owning installed App and current principal. Prefer stable
  manifest/resource keys over display titles. Where a facade only supports
  titles, retain the explicit App boundary and fail on unresolved or ambiguous
  selection; never clear scope or search another App as a fallback.
- To read a required App's records from a query or read operation, declare
  `requires_apps: [{key: <app>, read: true}]` and call `ctx.for_app("<app>")`
  (I-APP-06). The returned context is read-only and bound to that App; it is the
  only supported cross-App read. Handle the refusal when the App is not
  installed or not declared.
- Apply supported structured filters before hydrating records. Compute exact
  totals and domain rules deterministically from authoritative records; semantic
  top-k results cannot establish an exhaustive total or prove absence. Use
  retrieval for passage discovery and interpretation when that is the question.
- Return only needed values, readable source links, relevant dates/units and
  coverage. Distinguish zero from missing, invalid, inaccessible and unavailable
  data. Expose paging/truncation and uncertainty instead of claiming completeness.
  A capped detail list must not silently cap an aggregate's source population.
- Keep read declarations side-effect free. Read-time questions must not provision
  accounts, create drafts, send messages or trigger hidden writes. Preserve the
  ordinary staged approval and receipt contracts for subsequent mutations.
- Bound source work as well as model output. A compact response can still conceal
  a full scan or N+1 permission/graph reads. Prefer existing batch/projection/page
  facilities, document remaining scan limits, and measure before adding caches,
  denormalization or new infrastructure. Caching must preserve current authority,
  tenant isolation and invalidation; it is not permission evidence.

Qualify this path with ordinary user prompts in a realistically populated
workspace, including follow-ups, missing/ambiguous results and restricted access.
Check answers and source links against canonical readback. Record time to the
first tool request, time to the first domain-data request, full response time,
tool/model call counts and provider token usage. Separate discovery, graph/query,
model/provider and compaction costs. Compare repeated cold and warm runs under
the same data, models, routing and reasoning settings; disclose environmental
differences. HTTP 200, low passage-token counts or a single fast run do not
establish accuracy, bounded context or a latency guarantee.

### Recorded HTTP operation completion

For `POST /extensions/{app_id}/operations/{operation_key}`, retain one
`Idempotency-Key` and the exact input across retries of the same intent. A new
intent needs a different key. Never generate a fresh key merely because a
response was interrupted.

On a native journal store, Core checks for original completion before current
capability execution admission. A known completion never invokes the handler
again. Missing journal evidence is not execution authority: ordinary current
authorization still governs fresh work. Incomplete or conflicting receipts and
storage outages remain typed failures, not an absent operation.

An available response has `output_disposition: available` and the ordinary
`output`, references and evidence, subject to current function and result access.
Older servers may omit that discriminator. A withheld response instead contains
only `output_disposition: withheld`, `current_state_verified: false`, and the
original `operation_receipt` (`id`, `status: succeeded`, `replayed: true`). It
proves past completion, not current domain state, current execution permission,
or a verified business outcome. Do not substitute empty output, display a fresh
success claim, request another approval, or retry the effect with a new key.
Show a neutral recorded-completion message and use ordinary authorized reads to
refresh current state. Withheld completion never discloses the original
principal, private key, saved titles, output or current denial reason.

For extension bridge v1, withheld output uses `operation.result` with
`ok: false`, `error_code: operation_output_withheld`, `retryable: false`, a
neutral explanation, and the opaque completion DTO in `value`. This prevents
older clients from treating the `ok` flag as a fresh business success. It does
not mean that the original operation failed. Do not retry the effect with a new
key. New clients may inspect the typed status value; HTTP retains the explicit
available/withheld response union. The Core host also presents a neutral status.

Asynchronous bridge replies stay bound to the receiving sandbox, App, workspace,
view and handshake token. A scope switch cannot redirect a delayed reply to a
replacement frame. Reusing an old token while changing its owning scope does
not reauthorize the old frame. Pending host form requests are refused when the
frame closes or changes; an interrupted waiter is not a successful submission.
This does not cancel or replay a server operation that was already admitted.

The Python SDK exports `OperationResponse`, `AvailableOperationResponse` and
`WithheldOperationResponse` for the response value. These types do not alter
the handler-injected `ToolContextV2.invoke` contract or grant access. Other
transport and approved-worker recovery integration is qualified separately.

### Retained tool source observations

On distributions supporting this contract, a successful native connector read
that returns bounded HTTP source text includes `_observation_ref`. Pass that
server-generated dictionary to `ctx.get(ref)` to obtain the authenticated
`source` projection: exact `text`, `url`, `retrieved_at`, `truncated`, optional
title/type metadata, and `content_trust: untrusted`. The result also includes the
server receipt identity and output fingerprint. A verified retrieval is not
proof of publisher accuracy, customer demand or any domain outcome.

Core requires the original actor, current workspace access, private thread/session
containment and current authority on the original connector row. A shared App
does not grant access to another actor's tool transcript. Revoked, missing,
unbound legacy, corrupted, incomplete or oversized observations return `None`;
the operation must report unavailable evidence rather than trust a model copy.
Lookup never refetches or reexecutes a tool. Apps own quote/claim validation,
interpretation and approved persistence through their declared operations.

This is an input/read reference, not an owning-App mutation `object_refs` value.
Keep it as structured machine data. See the [implementation and invariant
review](../backend/tool-source-observations.md). Older distributions may
return `None` for this kind; package adoption requires qualification against a
Core release carrying the contract.

### Background App jobs

The [how-to guide](background-app-jobs.md) walks through an example; this section is the reference.

A tool can hand long work to Core with `ctx.enqueue_job(tool_key, payload,
idempotency_key=..., label=...)`. Core records a durable work item (kind
`app_tool`) and runs that tool later on a dedicated App job worker, as the same
person in the same workspace. The job survives restarts, is retried when the
tool returns `{ok: false, retry: true}`, and fails with the tool's `reason`
otherwise. An App may queue only its own tools; repeating an idempotency key
returns the existing job. Inside the job, `ctx.job_id` is set and
`ctx.report_progress(done, total, label)` records progress; `ctx.job_status(id)`
reads a job the App queued. Work item status and the background tasks list
show the App's label and reported progress.

Enqueue and each execution attempt require current workspace access; privileged
tools additionally require owner or admin authority. Job status is visible only
to its initiator or a workspace owner/admin who retains workspace access, and
only through the owning App's workspace context. Unauthorized status reads
return `None`.

Jobs keep their steps short and resumable: save progress on the record, make
every step safe to repeat, and treat a job as one worker's sequential run, not a
transaction. A tool may update its own App's records in the workspace where the
App is installed; the workspace comes from Core, never from the tool.

OperationContext is injected by Core. Its identity includes principal, workspace, scope, bundle slug, installed App, operation key, and optional idempotency/correlation keys. It offers validated create/update helpers, conditional updates, audit emission, deduplicated notifications, and the preferred facade. Raw private Core imports are forbidden.

For prose evidence within a declared App function, use
`context.search_entries(query=..., track_type=..., entry_type=...,
eligible_entry_ids=...)`. This is a bounded passage read, not a complete
collection query. `track_type` selects a stable manifest/relation key or Track
ID; only unkeyed legacy Tracks use unambiguous title matching. `None` discovers
candidates; `[]` searches nothing. Observe
the returned coverage and truncation warnings. Exact agent/connector function
delegation is rechecked while the human issuer's current ordinary audience
bounds the data read. See [App passage search](../backend/semantic-indexing.md#app-passage-search).

## Declaration requirements

Packages declare input/output schemas, operation policy and staging behavior, query shape, tools, hooks, skills, and presentation assets. Python implementations require their trust tier and signature posture. An installed App resolves the immutable active ApplicationDefinition before using its effective capability contract.

A tool may declare `schedule` as a cron string or `{cron, timezone}`. Core
queues it as a background App job once per due slot, as the App's installing
person; slots missed while the service is down are skipped.

The frozen hook catalog contains `entry.transform`, `entry.public_share`, `entry.precompute`, `entry.create`, `entry.validate`, `entry.update`, `connector.dedup`, `connector.auto_link`, and `email.sent`. A new point requires a reviewed decision and invariant update. Registration collisions fail rather than silently replacing another package's tool.

## Presentation

### App-specific settings (mandatory)

All App-specific settings controls MUST use the standard App settings dialog
available from the App header. Declare them in `app.settings_schema`; do not
embed settings editors in Home, dashboards, Tracks, Entries or extension views.
Operational record forms remain on their relevant surfaces. Developers and
agents follow the [App settings UI contract](app-settings-ui.md), including
canonical persistence, permission checks and review evidence. Unsupported
controls require an extension to the shared settings renderer, not a separate
settings UI.


App-owned declarative composites use registered Core primitives. Sandboxed iframe extension views use declared assets, hosted paths, and the view handshake; a view's `config.min_height` lets a compact view size below the default frame height. This is an implemented extension surface; arbitrary remote React plugins or inline executable manifest code are not substitutes.

Frame responses permit embedding by the API origin (`'self'`) and the explicit
HTTP(S) origins configured in `FRONTEND_ORIGIN` and `APP_BASE_URL`. Set the latter
to the public SPA URL when hosting the API and UI separately. Paths are removed,
default ports and host names are normalized, and duplicate origins are omitted.
Malformed origins, credentials, wildcards and header delimiters are ignored;
an invalid setting cannot remove the remaining valid origins or crash rendering.
Use ASCII (punycode for international domains) DNS host names. For a separate
IPv6 UI, use a DNS host name: CSP host-source syntax does not
support IPv6 literals. An invalid configuration alone leaves only `'self'`.
These parent origins do not grant App access: frame navigation still verifies
the scoped grant and current workspace/App access; scripts remain hashed and
network access remains disabled inside the sandbox.

Package App Home uses declared queries/actions under the active definition. Dashboards are instance projections. Unavailable data must remain distinguishable from empty results; action preparation does not silently submit a chat turn.

## Evidence

Use `examples/reference-hello-app/` and `backend/tests/contract/` for executable examples. Test Core-only isolation, input validation, current permissions, stale revisions, capability withdrawal, signature rejection, and browser readback. The [governance guide](extension-contract-governance.md) explains contract changes.


## Agent invocation review policy

An operation defaults to `agent_invocation: staged`. Agent mutations then require
human approval before dispatch. A package author may explicitly opt a specific
operation into `agent_invocation: direct`; this allows immediate invocation by an
agent under its current human principal. Reads remain immediate. Unsupported
values are rejected at compilation.

Direct invocation retains the canonical dispatcher, current workspace/App grants,
entitlements, policy decisions (including any independent approval requirement),
validated and resolved input, declaration fingerprint and durable idempotency.
Changing the declaration between preparation and dispatch rejects the call.
This flag grants no permission or autonomous-work admission. Installing an App
with direct operations accepts unattended agent writes for those operations;
operation discovery exposes the effective `agent_invocation` value.

This is the current App declaration contract, not a named-agent or public
grant. The target permanent [standing authorization policy](../product/AGENT_PROFILES.md#standing-owner-authorization-and-review)
covers separately approved named/scoped CRUD and App-owned capabilities under
the agent's own service identity. Core must select direct execution, explicit
review or denial from current actor/requester authority, consent and policy;
the current constraints, mandatory approvals and tool-free public visitor
boundary are unchanged.

The preferred target is the [App-native profile template](../product/AGENT_PROFILES.md#app-native-agent-profile-templates):
ship an inert template and its narrow App-owned operations alongside App
schema and skills, then separately authorize/publish the installed actor.
Existing `app.agents` registration and routines are distinct from this
proposed lifecycle; no existing App changes are implied.

## Target App agent profile authoring

**Proposed contract, not implemented manifest fields or public execution.**
The App authoring contract is the sole extension surface. Extend the existing
App package convention to describe profile templates and explicitly classified
App-owned operations and skills alongside Tracks, Entry Types and other
declarations. The canonical [agent profile guide](../product/AGENT_PROFILES.md)
defines governance, the [Public switch](../product/AGENT_PROFILES.md#audience-classification-and-the-public-switch),
and qualification. Do not paste arbitrary executable code into a profile,
wrap private endpoints or introduce a separate extension runtime.

### What the App author declares

Design the App operation and its input/output and authorization contract
first; then author the skill and profile template that refer to it. The
following is the intended declaration information, **not valid new YAML
syntax**. Existing authoring schema, compiler, effective App definition,
package trust and execution rules remain authoritative until the proposed
contract is independently reviewed and implemented.

| Declaration | Required information and bounds |
|---|---|
| Profile template | Stable key, revision, intended internal/staff/system or public audience, name/appearance/persona, business purpose, default selected App operations and skills, maximum requested actor permission/record scope, configuration and upgrade compatibility. Defaults request review; they confer no permission. |
| App-owned operation | Stable key and active declaration revision; structured `audience` classification, separate intent tags and optional equivalence group; typed input/output schemas; permitted purpose, records/fields, requester relationship, effect and disclosure boundaries, resource/size limits, domain validations and invariants, required consent/approval, failure and durable result semantics. Expose a single narrowly described business effect or read, not unrestricted App CRUD. |
| App-owned skill | Stable key/revision, structured `audience` classification, separate intent tags and optional equivalence group, bounded collection/clarification guidance and the complete set of required reachable App operations. Effective audiences are the intersection of the skill and all those operations; a skill may not silently delegate to undeclared or out-of-context operations, generic tools, or another audience. Instructions are not authority. |
| Policy and audit | Requested maximum scoped actor authority, verified requester relationship and required consent/review for the operation; approved result audience and attributable durable receipt. Core—not the App author, skill, or model—enforces current grants, standing authorization vs independent review/deny and audit. |

### Audience and safe contracts

The proposed capability `audience` field is an enum with exactly
`internal`, `public`, and `hybrid`. It is distinct from a profile's selected
context (internal or public), freeform intent tags used for discovery, and
an optional author-declared equivalence group used for variant selection.

| Audience | Meaning | Profile catalogue eligibility |
|---|---|---|
| `internal` | Internal-only. Normalized default for old untagged declarations; staff data, broad maintenance or internal system workflows stay internal. | Internal only |
| `public` | Reviewed for a bounded external requester and safe result; public-only. | Public only |
| `hybrid` | Explicitly reviewed for both internal and public contexts and their respective requester constraints. | Internal and Public |

This is the **target schema**, not a current manifest field or migration.
Normalize a missing audience uniformly to `internal` at catalogue
construction for all old untagged capability kinds, including legacy tools
and skills; leave manifests and stored artifacts unchanged. Do not bulk
rewrite declarations or infer Hybrid. Explicit invalid metadata (including an
unknown, empty or null audience) is a validation error, not a silently
repaired declaration. Only omission receives the legacy default.
An effective published profile, previous success or an
`agent_invocation: direct` option never constitutes audience eligibility or
an access grant.

Represent each declared audience as a set of allowed contexts. A skill's
effective audience set is the intersection of its own set and the sets of
**all required reachable operations** (including declared dependencies
reached indirectly through other skills). Validate new explicit declarations
against that complete known set: the declared skill contexts must all be
supported by every required operation. Reject an incompatible declaration
during validation; **never silently downgrade a new Public or Hybrid skill
to a narrower audience**. For instance a declared Hybrid skill that requires
an Internal or Public-only operation is invalid, even if its intersection
would be nonempty. A Public skill may require Public and Hybrid operations.
A known empty operation set (instruction-only skill) leaves the explicit
skill set unchanged; all normal scope and policy checks still apply.

For V1, if required reachable dependencies cannot be determined, resolved,
or validated, never admit that skill publicly. A new explicit Public or Hybrid
declaration cannot qualify with unresolved dependencies. Legacy untagged
skills retain their existing internal behavior under current normal
authorization, not automatic public inclusion. If dependencies, audience or
authority subsequently change, re-evaluate the effective intersection;
withdraw the affected incompatible capability pending correction and review,
rather than treating its former declaration as an entitlement or quietly
rewriting it. A skill cannot enlarge a required operation's scope or grant.

Use the normal App-owned typed operation and validation boundary; the public
contract is an intentionally narrow business intent. Accept only reviewed
business input, validate and constrain size/cardinality and records before
effect, bind requester/agent/tenant and current consent within the trusted
serving context, and limit effect to the reviewed inquiry or relationship.
Do not treat requester-supplied contact details as identity or authorization.
Return only purpose-approved fields or receipt and honest limited status; no
unrelated records, internal IDs/diagnostics, credentials or arbitrary data
disclosure. Preserve the App's protected fields, lifecycle and business
invariants. Missing supported operations are unavailable, not substituted
by hidden endpoints or generalized writes. No cross-tenant scope or authority
union from multiple actors, Apps or sessions.

### Semantic intent and variant relationships

Use **one shared Core audience-resolution policy** (including uniform
legacy normalization, supported contexts, dependency intersection and
invalid/withdrawn handling) for profile admin configuration, capability
discovery/search and runtime authorization. The UI, index and runtime must
not maintain separate competing interpretations of the same declaration.
An admin can inspect the eligible subset for review, and executable
discovery and invocation additionally require current grants and requester
context. In all surfaces the active App definition and reviewed declaration
remain authoritative. The shared audience policy is necessary but does not
replace ordinary App/resource/actor authorization.

Use separate semantic intent tags and an optional declared
substitutable/exclusive equivalence group; neither determines audience.
Normalize and filter candidate App capabilities by current profile context
(Internal + Hybrid or Public + Hybrid), active declaration, applicable
requester/record scope and grants **before semantic search, ranking or
selection**. An admin configuration/inspection list may describe eligible
but not-yet-granted candidates for review; executable discovery must still
honor current authority. Recommend normalized audience-aware catalogue/index
partitions; do not treat any cached partition as a permission decision or
claim measured search latency improvement without actual benchmark evidence.

For an internal agent, prefer the authorized Internal variant over Hybrid
only where the variants are truly interchangeable for the same intent and
same effect. A Hybrid equivalent may remain an option only if independently
authorized and applicable, with the same required consent/review. Do not
treat denial or an unknown committed effect as permission to switch routes.
Public-only variants are not eligible on internal profiles. Public profiles
filter to Public + Hybrid before ranking. Core must enforce the same current
audience, relationship, grant, policy and approval checks for each actual
choice.

Deduplicate an exclusive effect across its variants and ordinary
reconciliation. Preserve genuinely distinct authorized operations and skills
in discovery; composition does not combine grants, relax policy or justify
duplicate business effects. Define the equivalence group only when the App
can preserve its domain invariants and canonical receipt across variants.
If the semantics differ, describe them as distinct rather than rank one away.

### Installation, qualification and upgrade

Installation creates an inert scoped identity per template and installation
with no automatic grant, schedule or public channel. An authorized workspace
administrator independently reviews the selected capabilities, intended
audience and maximum requested scope; configures the publication and channel
exposure; and authorizes only the minimum eligible operation grant and
policy, within current ordinary authority. Core must repeat the same
public-eligibility classification and App/actor/requester/record checks at
invocation and protected effect/result release. Standing no-card
authorization is applicable only where independently authorized, required
consent holds and no separate mandatory review applies. Revocation, audience
changes, App removal and inactive/incompatible declarations halt affected
capabilities even in existing sessions.

Retain stable identity and compatible local profile overrides on template
metadata updates. Version the App declaration and normalize against its active
reviewed revision, with capability keys and policy/grant provenance in the
reviewed binding. Review material changes in requested authority, operations,
classification, audience, input/effect/output, consent or dependencies. An
expansion to Hybrid or addition of another audience is a scope change; any
broadened grant or exposure requires an explicit authorized owner review and
new approval. Do not silently expand effective selections, grants or exposure. Preserve
revocations and disabled state; disable incompatible or removed capability.
Apply the normal package provenance and review process and keep historical
actor, App/template/operation revision, requester, consent, eligibility,
grant/policy/approval and outcome attribution. Ordinary Apps without the new
declarations retain their existing behavior; missing capability audience
normalizes to `internal` without rewriting their artifacts.

### Audience contract acceptance

These are **required future tests**, not current behavior or a readiness
claim. A reviewed implementation must pass this matrix before declaring
the target ready.

| Case | Required result |
|---|---|
| Legacy omitted metadata | Every old untagged capability normalizes to Internal on all surfaces; no manifest/data migration, implicit Hybrid, public listing or changed existing internal authority. |
| Internal declaration | Eligible only in an internal profile, only when applicable and granted; absent from public selection, search and runtime access. |
| Public declaration | Eligible only in public profile, under current applicability/grants; absent from internal discovery and execution. |
| Hybrid declaration | Eligible in both profiles, but current context, App/requester/actor grants and consent/review remain separate in each. No automatic exposure or authority. |
| Invalid explicit metadata | Unknown enum or incompatible skill/dependency audience rejects the new declaration; no silent downgrade to Internal or Public. |
| Indirect dependency and unresolved dependency | Resolve all required reachable operation audiences through known dependency relationships; an otherwise public skill cannot qualify with an incompatible or indeterminate required dependency. An explicitly public skill with compatible Public/Hybrid dependencies may be eligible under normal grants; an all-Hybrid dependency graph permits a declared Hybrid skill. |
| Shared policy and permission-before-ranking | The admin audience subset, executable discovery and invocation use one consistent resolver; remove ineligible or ungranted candidates from executable search/ranking before comparison. A matching intent tag, index entry or stale selection cannot grant access. |
| Equivalent variants | Prefer Internal over Hybrid in internal context only for independently authorized, declared equivalent intent/effect. Distinct actions remain discoverable; no alternative after denial or uncertain commit to evade policy, no duplicate exclusive effect. |
| Audience change and revocation | Draft switch does not republish; remove ineligible selection/effective access, preserve no automatic restoration. Current runtime authorization restricts active sessions immediately at protected boundaries; removal or revocation makes the affected operation unavailable. |
| Versioned evolution | Upgrades preserve narrower/disabled selections and grants; incompatible changes disable affected capabilities. Broadened audience/grant or exposure requires explicit authorized owner review; no automatic migration into broader eligibility. |
| Install vs exposure | Profile template and declaration installation create no executable permission, publication, channel exposure or schedule. Select, grant, publish/expose and invocation remain independently controlled. |

### Illustrative App authoring examples

| App purpose | `internal` example | `public` example | `hybrid` example |
|---|---|---|---|
| CRM | Staff pipeline review, contact merge or internal record search. | Reviewed visitor quote inquiry only: exact reviewed products/units/quantities and minimum requester-supplied contact/project details, bounded receipt or truthful limited status. | A separately reviewed equivalent confirmed-quote operation available to both staff and visitors, preserving the same effect, appropriate requester constraints and required consent/review in both contexts. |
| Inventory | Stock adjustment or internal cost report. | Customer-only published catalogue guidance. | Reviewed published catalogue lookup of product identity, selling unit, approved displayed price and public availability available in both contexts; no supplier/cost fields or unrelated inventory data. |

For example, an App may declare Internal and Hybrid confirmed-quote variants
to represent an identical bounded quote-request effect. For an internal
caller permitted both, prefer Internal, without filing twice. Both must
preserve the applicable consent and independent approval obligations for
that request. Public-only operations never rank for an internal profile.
A catalogue read and quote filing are distinct but complementary business
intents; both remain discoverable when granted and audience-eligible. A
public caller sees only Public and Hybrid; a Hybrid alternative is not a
route around a denied or missing-authority action.

These illustrate product semantics, not shipped operation identifiers or
runtime permission settings. Start with one App-shipped **Tris** profile
template and one narrow confirmed-quote operation with synthetic fixtures.
Before any visitor qualification, verify the actual named sandbox actor's
permitted or denied ordinary actions, audience selection, consent/review,
revocation, exact-one durable business effect/receipt and honest failure.
Existing App registration tests prove legacy behavior only. Use the existing
[extension governance](extension-contract-governance.md) and
[profile qualification gate](../product/AGENT_PROFILES.md#qualification-gate);
live public operation admission, hosting and release remain separate approvals.

## App-owned computed relation updates

The owning App mutation facade may maintain readonly relation fields after active-App ownership, workspace, principal, policy, revision and protected-state admission. Readonly continues to block direct record edits. A changed relation target still requires current read access and canonical declared containment; the unchanged-legacy-reference exception does not authorize new bindings.

## App Home UI SDK

[App Home SDK](app-home-sdk.md) defines full and mixed custom Homes, typed
component properties, installed overrides, previews, coauthor revisions and
upgrade compatibility. The sandbox and canonical operation boundary remain in
force. The independent TypeScript client lives in `sdk/ui`; background-job
facade typing is also available in the Python SDK.

### Bounded App record reads

`OperationContext.read_entry_records(params)` supplies a generic, ordinary-authority
read within the installed App; callers cannot supply principal, workspace or App
scope. It accepts the owning Track title, an optional exact EntryType key, scalar
filters, a compact field projection, `limit` (1–50), sorting and an opaque cursor.
Track discovery stays inside the rooted App, and type predicates are resolved from
its rooted schema before selecting Entries. Each raw window retains current
canonical containment, membership, explicit denies, direct grants and active-App
checks. These preserve I-ROLE-01/02, I-HARNESS-01, I-SUBSTRATE-01 and I-EXT-01.

Ordinary pages return `count: null`, `count_is_exact: false`, `returned_count`,
`truncated` and `next_cursor`; they do not implicitly scan for a total. Continue
with identical parameters and the returned cursor. An exact count requires
`count_only: true`; a `group_by` with `count_only` omitted also requests an exact
grouped count. An explicit `count_only: false` conflicts with `group_by` and is
rejected. Grouped counts stream the same admitted raw windows
without retaining the full Track or hydrating every result again for presentation.
Canonical binding validation still validates each Entry within its fresh window. Groups are bounded and disclose truncation.
Counts still read matching records to validate current authority; they are not a
cached or approximate dataset total. Custom-value sorting uses the canonical
portable bounded-heap path where adapter ordering differs, so it can require a
scan while keeping memory/page hydration bounded. High-cardinality grouping must
be narrowed. Pages are live reads, not frozen reports.

### Authority, payloads and contract generations

An exact count proves the current audience from persisted identity, leaf binding,
visibility, complete ancestry and current grants. Presentation payloads do not
supply authority. An authorized stored Entry with an unrenderable payload still
counts; selecting that Entry returns an unavailable error rather than silently
hiding it or inventing empty fields. Malformed or conflicting authority facts
remain unavailable. Noncanonical containment never grants access.

Where the adapter supports it, internal scans project only authority and sort
metadata. Legacy field representations retain conflict checks, and incomplete
legacy envelopes fall back to a complete primary record. A projected envelope is
never hydrated as an Entry. Selected results reload their full payload and repeat
current admission before export. This optimization is feature-detected; adapters
without it retain the bounded complete-record path. Counts and pages remain live
reads, not transaction snapshots or reusable permission grants.

Capability generations identify workspace contract content, not a process boot
or compile timestamp. Registry definitions and current persisted App lifecycle,
package revisions and extension-view metadata participate in cache invalidation.
Removed Apps cannot be revived from a process-local registry or cached Node.
A supplied generation is refreshed and checked before query dispatch, including
on a cold worker. Different contracts reject stale generations; identical
contracts retain their generation across workers and restarts. Current policy
and canonical scope are still checked when a capability runs. Preview compilation
does not replace the active generation.

Structured `QuerySpec` executes deterministic reads. Its reserved `semantic` and
`hybrid` values fail explicitly; ranked lexical, semantic and hybrid evidence
search uses the retrieval service. The resident tool schema advertises only the
implemented structured mode. Open Entry queries share the same current admission
and bounded page/stream primitives as ordinary reads. Additional target gates
are evaluated before page positions and totals, including continuation past
denied candidates.

Declared query selection uses current catalogue definitions and the caller's
visible Apps, rather than process-local orphan registrations. Namespaced keys
must match the advertised namespace; periods inside a declared key are preserved.
Query results preserve explicit zero and unknown totals and carry the evaluated
policy revision. Standard `rows`, `items` and `entries` collections, plus a single
legacy named collection, are recognized without App-specific vocabulary.
References use typed substrate IDs and local routes; provider-supplied URLs do
not control navigation, and following a link checks access again. Operation
advertisements use the same effective policy-action resolver as dispatch.

Optional framework aggregates are an optimization for a freshly proved protected
Workspace owner. They do not replace ordinary authority. Incomplete or unsupported
aggregates retain the canonical executor; malformed facts and source failures
cannot become a successful zero. Candidate framework wheels must be qualified
separately from the published dependency before release and pinning.
