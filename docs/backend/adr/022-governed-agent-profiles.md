# ADR 022 — Governed agent profiles and App-owned operations

**Status:** Current architecture boundary on dev; this is not release qualification.

## Decision

A named profile is both a conversational interface and a governed execution
identity. Keep the profile, the requester, the agent actor, the owner who granted
the capability, and any reviewer distinct. A verified external visitor is not a
workspace member or an approver.

A signed App can supply a profile draft and its requested capabilities. App
installation, publication, owner permissions, and channel exposure are separate
steps. Installation does not enable a channel or authorize an operation. For an
App-supplied profile, Core creates a rooted non-login identity on installation;
publication admits that identity as a guest. Review those lifecycle steps
independently rather than sharing a staff account with an external profile.

Apps own business semantics and expose typed operations and skills through the
[App extension contract](../../platform/extension-contract-v1.md). Core does
not supply generic public CRUD. A capability's audience constrains what can be
offered: an internal profile may use authorized Internal or Hybrid
capabilities; a public profile may use authorized Public or Hybrid capabilities.
An export, preview, persona, or skill instruction never grants access.

The owner sets Off, Review, or Standing for an exact admitted capability.
Review creates an approval, not the effect. Standing removes optional staff
review only; it does not bypass the App's required customer confirmation or
Core's current authority checks. Core revalidates the relevant publication,
artifact, exact grant, issuer rights, requester scope, and typed operation as
appropriate at invocation, effect, and result release. Replacing or withdrawing
authority fails closed, including for relevant pending approvals. Record the
actual actor and distinguish a saved operation receipt from a model's claim.

## Consequences

A profile can support a narrow business workflow without inheriting staff tools.
For example, a public App can collect and review a quote request, then file it
once only after the App's consent and identity checks pass. A saved request is
not a confirmed quotation or an outbound notification. The workflow belongs
to the owning App; Core supplies admission, typed effects, policy, and receipts.

The reference implementation and evidence requirements are documented in
[Agent profile App permissions](../profile-review-policy.md),
[connector architecture](../connectors.md), and the
[qualification guide](../../ops/QUALIFICATION.md). Connector readiness and
[public conversation retention](../public-conversation-retention.md), provider
behavior, package upgrade compatibility, and live
rollout need their own evidence; this ADR makes no claim that any particular
deployment is qualified.

## Rejected alternatives

A persona alone is not an authority model. Reusing a human's privileges obscures
attribution and grants more access than the customer workflow needs. An inert
preview is useful for inspection, but it is not an alternate grant or invocation
endpoint. A stand-alone tool or skills pack does not bypass the signed App
authoring and execution boundary.
