# Agent Capability Packs

**Status: optional, deferred platform extension proposal.** This is not an
implemented package kind, manifest schema, runtime, API, sandbox, or public
capability. Existing named profile and public visitor boundaries remain
unchanged. The preferred first increment is an
[App-native agent profile template](../product/AGENT_PROFILES.md#app-native-agent-profile-templates)
with its own narrow App-owned operation. A pack is not required for that
prototype. Revisit this extension only when a concrete independent wrapper
or composition gap justifies it; independent architecture review and
qualification would be prerequisites to implementing or admitting a pack.

## Purpose and ownership

If a concrete enterprise need exceeds the App-native template convention,
an **Agent Capability Pack** could be an independently authored, installable,
versioned **server-side extension** that supplies reusable, specialized agent
functions over published governed Core and App contracts. It is neither a
replacement App nor part of the agent prompt. For example, an enterprise can
install a third-party CRM App unchanged and author its own confirmed-quote
capability using the App's expressly exported business operation. Several
independent agents can reference the same pack without sharing identities,
permissions, conversations or data. The enterprise does not need to fork
Core, modify the vendor package, or ask the vendor to customize its UI for
that business journey.

| Artifact | Owns | Does not own |
|---|---|---|
| Installed App | Domain records, validation, business effects and published operation/export contracts | Agent persona or the customer's separate authorization policy |
| Capability Pack | Typed specialized function, supported dependency references, bounded input/output mapping, optional skill guidance and declared orchestration | App records or invariants, independent grant authority, arbitrary internal endpoints |
| Agent profile | Experience, audience, service actor, selected pack capability versions and validated binding configuration | Executable pasted code, the pack's implementation or automatic authority to invoke it |
| Core | Package and binding admission, current identity, policy decisions, governed execution, audit and receipts | Application-specific business logic or implicit authority from package installation |

An App author, enterprise extension author, or other independent publisher may
author a pack. A profile distribution may reference or ship a declared pack
dependency; the pack still has its own identity, version, provenance and
review lifecycle. Installing an App or profile must not silently install,
enable, grant or upgrade another executable extension.

## Current contracts and extension boundary

Integral already supports independent drop-in App packages with schemas,
skills, typed queries/operations and separately admitted implementations.
See [App extension contract](extension-contract-v1.md) and the
[reference external App](../../examples/reference-hello-app/operational-model.yaml).
The current [ApplicationDefinition](../../backend/app/services/application_definitions.py)
captures compiled effective App contracts; package admission includes
[artifact provenance checks](../../backend/app/services/package_trust.py).
Core supplies canonical scoped operation execution and the
[current operation authority contract](../../backend/app/services/app_operation_authority.py)
for supported human and service subjects. The App's declaration and grants
remain authoritative.

These mechanisms do **not** constitute a shipped Agent Capability Pack:
current `requires_apps` and `OperationContext.for_app` admit only declared,
same-workspace, read-only cross-App access under the human viewer's own roles.
The [current implementation](../../backend/app/services/app_operations/context.py)
expressly refuses agent and connector callers on that cross-App read facade.
It is not a general cross-App writer or named-profile orchestration mechanism.
An App operation's existing `agent_invocation: direct` option is also not
a public grant. See the [review policy](extension-contract-v1.md#agent-invocation-review-policy).
The [profile contract](../product/AGENT_PROFILES.md) records the present
read/skill-limited named staff catalogue, separate service actor lifecycle and
tool-free public visitor baseline. No present-day pack registry, cross-App
composition authority or public capability admission is implied.

## Capability declaration and binding

Prefer a **declarative** pack: a finite, reviewable specialized function whose
contract validates and binds inputs, selects only specifically allowlisted
published operations and shapes bounded results. Composition may sequence
documented governed operations only where their contracts expressly support
it; the pack does not reproduce their domain logic or implement its own record
writes. An optional skill supports ordinary collection and clarification of
the function's typed inputs; neither skill instructions nor model text are
policy.

A future declaration/review contract must identify the pack publisher, stable
pack and capability identities, immutable version and artifact provenance;
supported Core and App contract versions; each expressly exported operation
and allowed use; typed input/configuration/output contracts; permitted
purpose, field/record relationship and effect/result constraints; required
consent/review; dependencies; replay/failure semantics; and resource/data
budgets. These are semantic requirements, not a new manifest syntax.

**Install, attach, grant, publish and invoke are separate decisions:**

- An authorized manager admits a reviewed artifact and resolves compatible
  dependencies. Installation alone only makes a pack available for selection.
- A profile may attach specific reviewed capability identities and versions
  with validated non-secret configuration and an explicit bounded audience.
  Binding is to the tenant's actual installed dependency; never resolve a
  different App, workspace or version on absence or ambiguity. A profile
  cannot carry an installer's credentials or embedded code as configuration.
- An authorized policy manager independently grants only the named actor and
  approved scope, with the App's own declaration and authority retained.
  Attachment, dependency declaration, author signature, or installation is
  not a grant or a direct-execution policy. Default denial is preserved.
- Publication and ordinary invocation remain subject to current profile,
  policy, operation, actor, requester and consent/review eligibility.
  The Core decision determines preauthorized direct, independent review or
  deny; the pack cannot decide for itself. No public capability is admitted
  in the current implementation.

Recheck active dependency versions, binding, artifact/declaration approval,
grants and policy at applicable execution and result-release boundaries.
An incompatible or absent dependency, changed effect/export, withdrawn App,
stale configuration or superseded artifact leaves the capability unavailable.
No unreviewed automatic substitution, privilege expansion or replay after
upgrade; compatibility and existing constrained grants must be reviewed
against the exact effective contract. Disable, retire, suspend or revoke
without granting new permissions, preserving lawful historical attribution
and records. Stop new or not-yet-authorized effects and disclosure as soon as
current authority no longer admits them; an already committed outcome remains
in history.

## Contracts, scope and safety

Use only **published, versioned and governed** Core contracts and explicit
App export opt-ins for pack use. A vendor's private UI endpoint, internal
handler, undocumented schema assumption or unavailable operation is not an
extension contract. The pack cannot reinterpret a private feature as an export,
relax App invariants or perform a generic CRUD substitute for a missing
domain action. If a third-party App lacks the necessary supported exported
operation, mark that capability unavailable until the vendor publishes a
sufficient contract. Do not require an App fork or fall back to hidden
endpoints. Export opt-in for capability packs is itself a target extension
contract, not a blanket opt-in assumed from current declarations.

Every composed step must independently retain the ordinary Core and App
policy, permitted records/fields, active dependency, current actor authority,
requester relationship and required consent/approval. No union of permissions
from multiple Apps, users, agent actors or tenants, no transfer of authority
through intermediate results, and no cross-tenant composition. Minimize data
between steps; a later step and final output need their own permitted
audience. A pack's result must pass bounded disclosure review and contain only
the approved result or receipt.

Separately reviewed server-side code may be considered only when the
declarative form is insufficient. It requires its own trusted admission,
isolated/sandboxed execution and a narrow approved host contract with the same
governed operation boundaries. No raw database access, ambient credentials,
arbitrary Core imports, unrestricted network or filesystem access, or
caller-supplied actor/session identity. Unreviewed arbitrary code pasted into
a profile or skill must never become executable. Package author trust is not
invocation authority. No executable pack sandbox is asserted to exist today.

Define enforceable schema, input size/cardinality, output/disclosure size,
dependency/call count, runtime/resource and retention budgets. If a budget
cannot be satisfied, return the approved limited failure or pending outcome;
do not expand scope or silently substitute a less governed route. Audit the
actual profile and agent actor, requester and required consent, pack artifact,
capability and binding revision, each contributing operation/dependency,
policy/grant/approval decision, and outcome/receipt, with authorized access
and appropriate data minimization. Do not expose raw audit details to a
visitor.

## Durable results and partial failure

The App and Core own canonical operation validation, business invariants,
durable execution and receipt semantics. A wrapper must preserve these.
Exactly-once means one intended **business effect**, not guaranteed network
delivery. Match a retry to its original reviewed intent and reconcile to the
canonical outcome under current authorization; do not replay uncertain
commits as new effects. Bound results to the authorized requester and current
disclosure policy.

For composition, do not assert atomicity across multiple operations or Apps.
Prefer an existing owning-App operation that already guarantees the required
domain consistency. If a supported composition can commit a subset, preserve
its confirmed outcomes and distinguish remaining pending, failed or unknown
steps; disclose a truthful bounded result rather than report full success.
Recovery, if supported, uses the existing authoritative reconciliation or
explicitly authorized compensating operation. It cannot broaden permissions
or silently repeat a completed effect. No speculative retry when commit
status is unknown. Reject a composition that cannot safely describe or
reconcile its permitted partial outcomes.

## Deferred reference and qualification

The initial prototype uses the App-shipped Tris template and one narrow
App-owned quote operation, not a pack. Only if a later independently reviewed
composition need warrants this platform addition, begin its qualification
with a **declarative** confirmed-quote capability pack and a synthetic,
independently installable fixture App which already declares and exports the
required bounded quote operation under the future reviewed contract. Keep
that fixture App unchanged when installing, attaching, revoking and upgrading
the separately authored pack. The existing reference Hello App demonstrates
external package independence, not a ready-made quote export. A new reference
fixture may be needed; do not retrofit a third-party vendor's private
endpoints. No public channel, live CRM, new broad grant or general server-side
code runtime is required for the first local contract qualification.

| Qualification scenario | Required observed outcome |
|---|---|
| Independent artifacts and attachment | Identical unmodified fixture App; separately installed/versioned pack; two profile bindings with independent actor and approved configuration; install/attach alone confer no authority. |
| Export/version/dependency | Explicit supported export resolves when compatible; missing, unsupported, changed or disabled dependency leaves the capability unavailable. No alternate endpoint or tenant fallback. |
| Core's normal authorization | Within current reviewed grant, valid requester/record relationship and required consent, the named actor may perform the approved effect; missing authority or applicable review holds/denies it. App policy and actor scope govern every supported step. |
| Bounded inputs, outputs and resources | Ordinary valid inputs succeed only within reviewed constraints; incomplete/ambiguous or excess inputs clarify or fail safely; only approved bounded results, no undue data. |
| Lifecycle and audit | Binding/policy changes and withdrawal are respected; receipts retain actor, requester, pack version, dependency/operation and decision attribution. |
| Receipt and normal retry | One committed synthetic business effect, verified by authorized readback and one canonical receipt; ordinary reconciliation does not duplicate the effect. Pending, unavailable and uncertain outcomes remain distinct. |
| Partial failure | If a separately qualified supported composition exists, preserve completed effect and truthfully identify unresolved remainder; do not claim atomic success or replay a confirmed step. |

These are ordinary authorization and functional acceptance requirements,
not a runtime design or test of public access. If the pack extension proceeds,
start from Core's existing external package and authorization contract test
surfaces with synthetic
fixtures, review the extension and compatibility requirements, then qualify
the named-agent workflow under its own authorized sandbox actor. Public
admission, hosting, media and provider behavior are separate prerequisites.
Do not enable new public capabilities on the strength of this document.

See [extension-contract governance](extension-contract-governance.md),
[ADR 021](../backend/adr/021-governed-agent-profiles.md), and
[Agent profiles and governed actors](../product/AGENT_PROFILES.md).
