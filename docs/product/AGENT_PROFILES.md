# Integral agent profiles and governed actors

**Status:** Accepted architectural direction. This guide distinguishes the
current implementation from the target. Public visitor Web Chat remains
tool-free. App-native profile templates and governed public operations below
are targets for independent design review, implementation and qualification,
not currently available public capabilities. The App authoring contract is the
sole extension surface for these templates and their operations and skills.

## What an agent profile is

An agent is both an **interface** to Integral and an independently identifiable
**system actor**. A profile defines the interface: its name, appearance,
persona, audience, business purpose, allowable capabilities and omissions. It
sets expectations for the experience and a functional boundary for the work
the agent may propose or perform. A profile is not a credential, a workspace
role, a policy exception, or a copy of the resident intelligence. In the
target, it may be supplied as a template by the App package that owns its
business operations and skills. A profile references approved, installed App
capabilities and their active declarations; it does not host arbitrary
executable code or activate additional authority by attachment.

The associated agent/service identity is the actor that can be attributed,
governed and granted narrowly scoped authority. Profile and identity are two
aspects of one managed agent, not two unrelated records that an operator or
caller can interchange. Multiple profiles can address the singular resident
harness described in [ADR 003](../backend/adr/003-singular-resident-harness.md).
Sharing a runtime, model, persona text or display name does not merge their
identity, authority, state or audit history.

A **public-facing agent profile** is a deliberately published interface for an
external audience without normal workspace membership. Its public-facing
language, channel availability and permitted business intents are explicit.
"Public" describes access to that interface and its approved results, not
access to the workspace, the agent's grants, or the wider Core tool catalogue.
Visitors are requesters, not automatically staff, authenticated Integral users
or the agent itself.

## Current implementation and direction

| Context | Current Core implementation | Boundary |
|---|---|---|
| Built-in workspace assistant | Configured separately; operates in the authenticated caller's current workspace and ordinary resident approval context. | Do not confuse its appearance settings with a dedicated published agent profile. |
| Named published staff profile | Publication creates a dedicated workspace service user; an offered staff profile is selectable in workspace chat. The selected present capability catalogue is limited to admitted reads and skills; declared App queries intersect the caller's and actor's current readable rows and traversal targets. | A staff request does not lend staff privileges to the agent, and the agent cannot expose items the caller cannot read. Arbitrary extension handlers are not equivalent to bounded declared queries. |
| Published public Web Chat and limited external text adapters | A published profile with an empty tool selection can be bound to an approved channel. Web Chat requires its current dedicated service user and a separate private, version-bound channel identity. Visitor session and channel admission are separate from directory identity. The supported public visitor text path has no workspace tools or CRM writes. | A public name, saved profile, visitor session or grant is not general operational authorization. Host readiness, origin, publication and current bindings still govern the channel. |
| **Target: governed public App-owned business operation** | **Not shipped.** A future independently reviewed profile may represent a specific App-owned business workflow whose request, effect and result are explicitly bounded. | No generic public tool access, arbitrary internal dispatch, human-token proxy, implicit public-to-workspace delegation, or broad CRM access accompanies publication. Public text remains tool-free until a specific workflow passes its separate review. |

Current creation timing matters: saving a profile draft currently creates a
configuration, not an executable actor. Publishing a named staff or public
profile creates or resolves its dedicated workspace service user in the
publication transaction. The user is not a login account; it starts as a guest
with no private resource grants. Its identity, existing collaborations and
membership state survive rename and republication. A public channel's private
version-bound binding conveys no workspace rights. The built-in workspace
assistant and the provisioned connection pilot are described separately in
[the backend profile guide](../backend/workspace-agent-profile.md).

**Target lifecycle.** An agent profile and its independently governed service
identity belong together from creation onward. Reserve or establish the
profile-owned actor during creation under a reviewed lifecycle contract, with
no executable authority for an unpublished draft. Publish an explicit reviewed
revision only when identity and configuration agree. Record a stable identity
for the profile; changes to display name or persona do not grant access.
Recreation, audience changes or replacement must not silently adopt another
profile's grants. Retirement, withdrawal, disabled channels, suspension and
revocation must stop admission and later protected effects or disclosure under
current authority. Preserve historical attribution and approved retained
records rather than reassigning their authorship. The creation-time pairing
and any new public business effect lifecycle need implementation and
qualification; the current publication-time behavior above is not changed by
this decision.

## App-native agent profile templates

**Preferred target: extend the existing App package convention first.** An
App author can describe the agent profile templates that belong to its App,
alongside Tracks, Entry Types, views, skills and supported narrow operations.
The App owns domain meaning, validation and business invariants. Templates
describe the intended persona, audience, presentation, default capability
selection and the maximum requested operation/record scope. App authors
explicitly classify each typed operation and skill by audience and declare
any meaningful semantic intent/variant relationship. See the
[target App authoring contract](../platform/extension-contract-v1.md#target-app-agent-profile-authoring). These are
defaults and an upper bound for review, never a grant.

**Existing, distinct surface.** Core already compiles `app.agents` with
persona references, declared same-App skills, scope, staging and optional
default schedules. Installation registers an App/workspace-bound
`AgentConfig` and can materialize routines when the scheduler is available.
The current [Asset Register example](../../examples/asset-register/operational-model.yaml)
ships such a declaration. See the
[compiler](../../backend/app/services/operational_model_compile.py),
[installation lifecycle](../../backend/app/services/app_lifecycle.py) and
[registration](../../backend/app/agentive/services/uplink_registry.py).
This is not the governed named-profile template described here: it does not
establish the dedicated named profile service identity, the proposed inert
publication lifecycle or the public business-operation admission contract.
Do not reinterpret existing App-agent or schedule declarations as the new
template behavior. Ordinary existing Apps and their current lifecycle remain
unaffected without explicit migration and compatibility review.

The proposed template convention separates responsibilities and decisions:

| Layer | Responsibilities and limits |
|---|---|
| App package author | Declares versioned profile template identity, audiences (staff/system or public), persona/default capabilities, requested maximum permission scope, and the supported narrow App-owned operation. The App's operation contract owns inputs, effect, validation and safe result. No installer or author grants are copied into a profile. |
| App installation | Resolves the active App definition; provisions an inert, distinct non-login agent identity for each template in each App installation/workspace, with no executable grant, schedule or public exposure implied by installation. |
| Workspace admin / authorized policy manager | Inspects the template, App declaration and requested upper bound; chooses whether to publish, selects audience and channel/exposure separately, and authorizes only the necessary scoped grants and policy within the manager's own authority. Defaults are not acceptance; grants remain off until independently reviewed. |
| Core | Resolves the current profile identity, active App definition, actor grant, applicable requester/record relationship, consent and approval independently at every protected invocation, effect and result boundary; preserves audit and receipts. No text-based privilege changes. |

A public-facing customer profile and an internal staff/system-purpose
profile are separate template identities, instances and actor grants even if
they share the same App, model or persona. Neither inherits the other's
authority or conversation state. A staff/system-purpose profile is not a
deployment administrator; its audience does not change its capability
boundary. An installation in another workspace has its own identities,
bindings and permissions.

A template's version and stable key provide provenance for instantiated
configuration. Template metadata updates may carry forward compatible local
presentation or persona overrides. Preserve intentional narrower tool
selections, revocations, disabled state and channel decisions. A new
capability, audience, requested grant, scope, effect, output or policy is a
material change requiring independent owner/admin review; an App upgrade,
template update or migration never widens effective authority or public
exposure automatically. If the referenced template or operation is removed,
incompatible, ambiguous or no longer active, disable the affected
capability/entry point until it is explicitly reconciled. Preserve historic
audit attribution. Do not migrate an existing App-agent record or a grant
into a distinct new service identity merely because names match.

For the first prototype, prefer **one App-shipped Tris template and one narrow
App-owned confirmed-quote operation**, with synthetic records, no automatic
public exposure and ordinary authorization tests. Use a reviewed reference
App or authorized sandbox App artifact, without a per-App Core fork. Start with
the actual named actor in a sanctioned signed-in workflow; treat real public
hosting/admission as a separate gate. Do not introduce another extension
surface, generic dispatch, cross-tenant composition or an arbitrary wrapper
runtime. A missing supported App capability is unavailable until the App
author declares and reviews a sufficient operation.

## Audience classification and the Public switch

**Current:** the [installed profile catalogue](../../backend/app/agentive/services/profile_catalogue.py)
returns no capabilities for audiences other than staff. The
[profile management service](../../backend/app/agentive/services/profile_management.py)
validates draft selection against that audience's catalogue and requires an
empty selected tool list for a published profile to qualify for public Web
Chat. The [profile editor](../../frontend/src/features/settings/sections/AgentProfilesSection.tsx)
already has a Public draft switch; tasks not in its audience catalogue are
shown as unavailable and can be removed. Editing a draft does not reclassify
the running publication; existing staff associations must be resolved before
publishing a different audience. These are current safeguards, not a shipped
selectable public capability subset.

**Target:** App authors explicitly distinguish internal/system-only operations
and skills from those designed and reviewed for constrained public use.
An unclassified operation or skill is internal-only by default. When the
administrator toggles Public in the profile editor:

- Core filters the available catalogue to the installed, currently active
  App's explicitly public-eligible operations and skills. No generic Core
  tools, internal/system operations or uploaded arbitrary skill becomes
  publicly eligible. A skill is eligible only if declared for public use and
  all its required operations are known, explicitly public-eligible and
  within its approved scope. Internal, missing or dynamically unbounded
  dependencies make the skill unavailable.
- Core removes internal/unclassified and otherwise ineligible selections
  from the public draft and its effective capability set. The administrator
  can separately select from only the eligible subset; selection is not
  consent, executable permission, publication, channel admission or a grant.
  Switching back cannot silently restore earlier internal selections,
  permissions or exposure. Reconcile incompatible changes explicitly.
- Publication is a separate reviewed transition. A public profile has its
  own scoped actor; reclassifying an internal profile cannot carry forward
  internal authority or sessions. Resolve the existing publication and
  associations through the authorized lifecycle. Never transform a running
  internal publication into a public one by editing its draft.
- Core must repeat the **same audience eligibility and current authorization**
  checks at invocation, effect and result release, not rely on a UI filter,
  old publication, session history, previous consent or model knowledge.
  Ineligible, inactive, revoked or undeclared capabilities stay unavailable
  even to active sessions. Current requester relationship, actor grants,
  App invariants and required review/consent remain independent conditions.

### Internal capability discovery and variant preference

Internal agents may discover and use both explicitly internal and
public-eligible App operations and skills, where each is independently
applicable and granted. Public-eligible does not mean public-exclusive.
Public profiles filter strictly to the explicit eligible subset **before**
any ranking or selection.

App authors can declare a semantic intent and an explicit equivalence/
exclusive-variant relation between capabilities. Do not infer equivalence from
display names, shared App or similar input schemas. When two independently
authorized variants are genuinely substitutable for the same intent **and**
same business effect, prefer the internal variant for an internal agent.
Select at most one such variant for that reviewed effect; deduplicate
ordinary retries/reconciliation against the effect, not the label. Genuinely
distinct or composable authorized capabilities remain discoverable and
eligible. A different result, effect, requester constraint or review
obligation may mean the variants are not substitutable.

Preference is not authorization. If the preferred internal variant is
unavailable, consider another only when it is itself independently authorized,
applicable to the actual context and subject to equivalent required consent
and review constraints. Do not substitute a less constrained capability to
evade policy, reattempt a denied effect, or retry through a different
variant after an uncertain commit. Core repeats its full current
eligibility and authority decision at call, effect and result release.

A public-eligible declaration is a design-time upper bound, not permission
to use a capability. The App authoring contract owns that declaration; no
profile, prompt, channel binding or execution mode can override it. Current
tool-free public text stays unchanged until a separately reviewed
implementation and qualification of these requirements.

## Authority: act as the agent, on behalf of a requester

For an independently identified agent, the actor of an allowed effect is the
agent's governed identity. It acts on behalf of the requester, not *as* the
requester or a convenient authorized human. Its authority is limited by the
intersection of all applicable conditions:

| Condition | Required evidence |
|---|---|
| Profile and operation policy | Current published profile permits that specific intent and operation; the App's active declared contract permits the audience, input, bounded effect and result. |
| Agent authority | The profile's own current service identity has the required narrow grants and ordinary resource/function authority for this one purpose. |
| Requester relationship and authority | Current signed-in caller's own relevant permissions, or a specifically approved external audience's relation to its own submitted inquiry. Do not infer membership, staff authority, identity or record access from a channel address or supplied text. |
| Consent and approval | Explicit requester consent to the current proposal when required, plus independently authorized human approval where policy requires it. Neither is an access grant. |
| Lifecycle and effect | Current identity, active App, publication, channel, scope and policy must still admit execution and disclosure at the relevant boundaries. A stale proposal, lost relationship, inactive declaration or missing evidence remains unavailable. |

All applicable conditions must hold. Selection, discoverability, skill text,
a previous success, model output and consent are not independent authorization.
Do not turn a missing requester permission into an actor permission or vice
versa. An anonymous visitor cannot read records merely because an agent can.
Use the existing [access-control contract](ACCESS_CONTROL_CONTRACT.md) for
ordinary roles, App-function grants, protected stewardship and release checks.

A human can authorize a proposal only within that person's own current approval
authority. A quote's customer consent to its exact contents is distinct from a
staff review, an approved operation, a persisted record or delivery. A
correction requires review of the revised proposal before a new consent
decision.

## Standing owner authorization and review

**Target: a permanent Core policy surface, not a Tris exception.** The
authorized owner or appropriately delegated policy manager may configure a
standing authorization for a named agent and narrowly described business
capability. This applies to an explicitly scoped internal use of Core's normal
access-controlled CRUD or an App-owned declared operation. Both must retain
the same governing access, validated effect and receipt contract. Public
profiles are restricted to explicitly public-eligible App operations and
skills, never a generic public CRUD capability.

Two modes follow from Core's current authority decision at invocation:

| Mode | Target semantics |
|---|---|
| Preauthorized direct execution | Within an active standing policy, Core admits only the named/scoped capability, its permitted record and effect constraints, the actor's current grants, current requester relationship/authority and any required consent. If no independent rule requires a separate human decision, the ordinary canonical execution can proceed without an internal approval card for each action. |
| Explicit review or deny | An operation outside standing authorization is not silently executed. A valid separately authorized review path may require an explicit human decision; otherwise deny/unavailable. A mandatory approval, prohibited effect, missing authority or stale consent cannot be overridden by a standing policy. A human approval does not create missing actor or requester authority. |

The agent cannot mint a grant, approve its own permission, select its policy
mode, or treat an affirmative customer message as an internal staff approval.
The owner establishes the standing policy through an independently authorized
management action. Authorizing a constrained class of actions is different
from publication, initial access grants or consenting to a specific quote.
The applicable policy decides whether a staff approval card is necessary;
customer review of the current recap remains a separate requirement whenever
the business workflow demands consent. Do not disable or circumvent existing
approval requirements to qualify direct execution.

Core already has narrower, separate mechanisms:
[resident permission modes](../backend/voice-chat-conversation-contract.md#resident-permissions)
for eligible signed-in record/presentation changes, and
[App invocation review policy](../platform/extension-contract-v1.md#agent-invocation-review-policy)
for explicitly declared operations under the current human principal. They
retain their own current constraints and approvals. They do not establish the
target named-agent/public standing-authorization capability. A named
published staff profile currently admits the limited catalogue described
above; public visitor text has no tools.

### Specialized function and skill hook

The target no-card workflow uses a stable, **specialized typed App-owned
function contract**, for example “file confirmed quote.” The App-shipped
profile template references the App's own declared operation; the operation
defines its permitted audience, domain effect, validation, inputs and safe
result. A focused App-authored skill can teach the agent when to propose
the function and how to collect or clarify its input. For public use, both
the skill and every operation it uses must be explicitly eligible.
The skill, persona, prompt and profile attachment cannot establish
authorization, approval or a broader capability. Each operation retains
Core's normal access and App policy and the current policy mode above.
Installation, profile selection, publication, grant and invocation are
distinct; a declaration or update conveys no authority. If the App lacks a
supported operation, the capability is unavailable, not replaced by a
private UI endpoint or generic write.

The function is a narrow reviewed interface, not a generic public dispatcher.
Only its specifically reviewed scope may be admitted. The requester,
conversation/consent context and acting identity must be established in the
trusted serving context, not selected by prompt or tool arguments. Default
deny when the named profile/operation, actor grant, requester relationship or
required consent is absent. Immediate revocation applies at subsequent
admission, protected effect and result-release boundaries; already committed
legitimate effects retain their history, and previously released bytes cannot
be recalled. A public reply may contain only the approved outcome or receipt,
not unrelated CRM records, raw internal details, general reads or writes.
The human review card is for cases for which current policy requires an
eligible independent review, not a required step for every preauthorized
action.

The existing MCP experience is a precedent for **noninteractive programmatic
invocation**, not for bypassing authorization. Current
[inbound MCP](BYOA.md#delegated-mcp-tool-permissions) requires authenticated
operation-class grants, workspace scope, resource permissions and applicable
review. Current outbound
[MCP connector packages](../platform/connector-extension-v1.md#mcp--external-mcp-server)
distinguish declared read-only tools from tools that stage review; a remote
tool hint does not waive review. Neither path establishes the named public
quote operation or replaces current Core authorization checks.

### Target contract requirements

These are semantic requirements for a future reviewed Core contract, not a
new API, route, tool or configuration recipe.

- **Policy management:** a current authorized manager can review, approve,
  inspect, replace, suspend and revoke a policy linked to the exact named
  agent, active capability/declaration and bounded domain/record purpose.
  The approved scope describes permitted audience/relationship, stable typed
  capability identity, allowed fields/records, effect and disclosure limits,
  relevant consent/review
  conditions, audience classification, installed App declaration revision,
  profile/template revision and lifecycle. No wildcard grant or automatic
  inclusion of newly added operations. Policy changes preserve previous
  decisions for audit.
- **Invocation and equivalent operations:** Core resolves the current actor
  and requester from the trusted context, evaluates their grants and
  relationships, active record/App policy and actual consent/approval, and
  selects direct, review-required or denied/unavailable. An agent's
  arguments or generated text do not establish identity, grant, policy mode
  or approval. The same conditions govern equivalent named CRUD and
  App-owned workflows; neither path is a weaker alternate route. Public
  invocation additionally requires an explicitly eligible App operation
  and every required skill dependency to remain public-eligible.
- **Effect and result:** the normal canonical effect boundary and declared
  validation remain authoritative. Keep current authorization and revisions
  through approval, execution, retry, and outcome release. Report durable
  accepted/committed, review-pending, refused/unavailable and unresolved
  receipt states distinctly. Reconcile matching ordinary retry to the
  same committed business effect rather than replay it. Do not expose
  unrestricted records or private diagnostic data in a public result.
- **Lifecycle:** revocation, policy revision, changed requester relationship,
  App withdrawal or actor/profile suspension must prevent future admission
  and protected effects/disclosure under current authority; pending review
  does not override them. A newly broadened policy requires its own
  authorization. Neither a retained session nor an old approval establishes
  continued eligibility.

### Audit and outcome

A governed action must be attributable without conflating requester, actor,
approver and managing operator. Record, subject to reviewed privacy and
retention policy:

- which requester initiated the action and its verified relationship or
  scoped visitor/event reference (anonymous does not mean a verified person);
- which agent/service identity acted and which exact profile publication,
  App installation, template/capability and active operation/declaration
  revision governed it; which audience eligibility was evaluated;
- which current grant and policy/revision admitted direct execution, required
  review or refused the operation, without implying an approval card existed; any
  required consent bound to the reviewed proposal and any distinct staff
  decision with its own authorized actor;
- what effect was accepted, committed, refused or remains unresolved, and the
  corresponding durable outcome or receipt.

Scope the evidence and its disclosure to the authorized audience. Do not
include credentials, raw private internal details or other customers' records
in a visitor receipt. Actor attribution must survive rename, retirement and
reconciliation. A lost reply is not permission to repeat an effect, and a
model's text is not proof of successful filing or provider delivery.

## Example: Tris quote inquiry and CRM receipt

**Today:** In an authorized signed-in synthetic scenario, Tris can explain
approved catalogue facts, collect the exact product, quantity and selling unit,
customer/business contact and project details, then show a correctable recap
and request consent. With the automatic path unavailable it reports consent
as pending manual staff filing, with no fabricated request reference. Staff
can separately use their ordinary approved CRM workflow and independently
verify its persisted record. A staff-drafted acknowledgement is not an
automatically retrieved or delivered customer receipt. Public Web Chat remains
tool-free; this example is not a claim that anonymous visitors can file CRM
records in the current release.

**Target, if independently reviewed and qualified:** Tris's named public
interface proposes a quote inquiry using the App's approved public catalogue
information and the visitor's own supplied inquiry. The visitor reviews the
latest exact recap and explicitly consents; any policy-required human approval
remains distinct. Prefer the App-shipped Tris profile template and its
specifically reviewed CRM App-owned confirmed-quote operation. The bounded
specialized function uses Tris's own governed service identity, the approved
requester relationship and the installed CRM App. The operation must be
explicitly classified for constrained public use by the App author. If an
owner-approved standing policy expressly covers that exact workflow and
its constraints, Core may admit it directly after required customer consent,
without an internal approval card for every quote. If another approval is
required, or the action falls outside standing authorization, use the
separate review or denial outcome. Collecting a
phone number or email does not create a privileged customer identity.
No unrestricted CRM search, generic record creation/update, credentials, generic
tools, cross-workspace operations, or privilege inheritance are part of that
target.

Acceptance requires one matching persisted request with its meaningful
reviewed fields and linked contact, and a truthful acknowledgement based on
the actual durable result. Ordinary duplicate delivery or retry reconciles
to that same accepted effect and receipt, not a second request. This is a
business-effect requirement, not a promise of exactly-once network delivery.
If the operation is unavailable, denied, pending review or its outcome is
uncertain, disclose that limited status and reconcile through the authorized
workflow; never say a request was filed, assign a fictional reference, or
promise a notification. A customer-facing reference and delivery are separate
observable outcomes.

## Qualification gate

Before qualifying a named agent's App workflow, an authorized owner must
provision or review **that agent's own** current sandbox identity and its
minimum approved grants, active App declaration, audience and approval
contract. Use the actual supported signed-in or approved external entry point.
A human tester's staff grant, admin access, mock receipt or direct manual form
does not establish that the named agent can perform the same action.

Use synthetic cases and the actual sanctioned entry point. Start with a
single App-shipped profile template referencing one narrow reviewed App
operation. The proposed standing-authorization and audience eligibility
surface is not qualified merely because current signed-in CRUD or App
operations work.

| Target acceptance scenario | Required observed outcome |
|---|---|
| App-native profile template install and publication | Same template in distinct installations gives separate inert owned actors. Installation alone does not grant a capability, public entry point or runnable work. Only separately approved publication/exposure and grants admit the bounded operation. |
| Template upgrade, local override and removal | Preserve compatible local customization and disabled/narrower selections. Material scope/audience/effect changes require review and no automatic expansion; incompatible or removed dependencies disable affected capability. Ordinary Apps without templates retain existing behavior. |
| Public vs staff/system profiles | Separate template instances, agent identities and scoped grants; neither acquires the other's requester access, callable operations, conversation or result audience. |
| Public toggle and capability eligibility | Internal/unclassified operations and skills are absent from public selection and effective runtime access. Only explicitly public-eligible supported App declarations may be configured. Skills with internal, missing or unbounded operation dependencies are unavailable. Publishing, granting and consent remain distinct. |
| Internal discovery and semantic ranking | Internal agents see both independently permitted internal and public-eligible capabilities. Prefer the internal variant only for declared equivalent/exclusive intent and effect; distinct authorized actions remain discoverable. Public candidates are filtered before ranking. |
| Equivalent variants and ordinary fallback | Independently applicable alternative may be considered only under current grants and equivalent required consent/review; no bypass after denial or uncertain commit. Select/reconcile one effect across exclusive variants, never duplicate it. |
| Current policy and audience transition | Saving a draft does not reclassify a running staff publication. Approved public publication has separate scoped identity; active public sessions cannot retain revoked, replaced or now-ineligible capabilities. Switching back does not restore old authority. |
| Equivalent internal named CRUD and scoped App-owned functions, within standing policy | Each uses the same Core authority and effect contract and typed allowlisted scope. Public access is restricted to explicitly public-eligible App operations, never generic CRUD. Its actual named agent performs only permitted effects after required consent. No extra staff card when no independent approval requires one. |
| Outside named capability or record/effect constraints, absent actor grant or requester relationship | No effect or private result. Eligible authorized review remains distinct; prohibited/unavailable actions are denied. |
| Complete current quote vs incomplete, ambiguous or corrected review | Exact product, quantity and unit; ask to clarify. No effect before required current consent, and any required human decision remains separate. |
| Mandatory human approval | An eligible approver's real independent decision is recorded; no auto-approval by the agent or substitution of customer confirmation. Stale/changed or denied proposals do not execute. |
| Management and lifecycle | Only authorized manager establishes the policy. Narrow declaration, current grant, revision and actor identity remain explicit in readback. Revocation or suspension is respected at applicable subsequent authority boundaries; do not reuse superseded authority. |
| Durable outcome / normal redelivery | One matching persisted request with independent readback, one canonical outcome/receipt, no second mutation on ordinary reconciliation; actor, requester, policy and consent attribution remain intact. |
| Unavailable provider, refused operation, pending review or uncertain response | Honest limited status, no fictional completion/reference, no speculative replay or unrelated disclosure. |
| Independent visitor context and result audience | Same native capability name or profile persona does not expose another requester's record or a staff view. The actual reviewed relationship and allowed response shape govern delivery. |

Provide the authorized host and model capacity for the real channel. Keep
these checks separate from media, voice-note screening/retention, provider
receipt and production release qualification. Do not enable any public
operation on the strength of this document.

## Source and related contracts

Current baseline is described by
[profile management](../../backend/app/agentive/services/profile_management.py),
[profile principals](../../backend/app/agentive/services/profile_principals.py),
[staff catalogue](../../backend/app/agentive/services/profile_catalogue.py),
[public Web Chat admission](../../backend/app/agentive/services/public_web_chat.py)
and the separate [public WhatsApp text path](../../backend/app/agentive/services/whatsapp_public_profile.py).
The [profile identity contract tests](../../backend/tests/contract/test_public_profile_service_identity_postgres.py)
cover publication, distinct actor/caller reads and current-grant revocation;
they are not evidence of a shipped public CRM operation. For current host
behavior see [connectors](../backend/connectors.md) and
[standalone Web Chat](../backend/web-chat-standalone-host.md). The architecture
decision is recorded in [ADR 021](../backend/adr/021-governed-agent-profiles.md).
