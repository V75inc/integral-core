# ADR 021 — Agent profiles as governed interfaces and system actors

**Status:** Architecture direction accepted; creation-time pairing and
app-native profile templates and governed public App operations are target
work, not shipped capabilities. Agent Capability Packs are a deferred optional
extension.

**Date:** 2026-12-12

## Context

Integral already distinguishes named published profiles from the built-in
workspace assistant, creates a dedicated service identity at publication, and
limits public visitor text to tool-free publications. A profile's experience,
its service actor, and the requester's actual authority must remain distinct
as named agents take on more specific business roles.

## Decision

Treat a named agent profile as both a user-facing functional interface and
an independently governed actor. Pair its lifecycle with its own service
identity from creation in the target architecture, with no authority before
reviewed publication. Current Core establishes the service user at publication;
this ADR does not change that implementation.

A governed effect is performed by the agent itself on behalf of the requester
only when the applicable current profile/operation policy, actor grants,
requester relationship and authority, and required consent/approval all hold.
Standing owner authorization is a permanent Core policy surface in the target,
not a Tris exception: equivalent named/scoped CRUD and App-owned operations
use the ordinary governed effect contract. Core selects direct execution
only when all conditions hold and no independent approval is required;
otherwise explicit authorized review or deny. Customer consent is distinct
from an internal staff approval, and an agent cannot authorize itself.
Prefer App-native profile templates: the App package declares profile
defaults, intended audience and maximum requested permissions alongside its
schema, skills and supported operations. Every installation provisions a
distinct inert agent actor for each template; public and internal staff/system
profiles are separate. Installing a template does not activate a grant or
expose a channel. Authorized workspace administrators separately review
publication, exposure and scoped grants. Core enforces current authority
independently at invocation and effect/result release. Compatible metadata
and local overrides may carry forward, but material authority or audience
changes require review; incompatible or removed contracts disable affected
capabilities. Existing App-bundled agents and schedules retain their current
semantics absent reviewed migration.

The stable specialized function/skill interface proposes a typed, narrowly
bounded App-owned business action; it cannot confer permission. Start with
one App-shipped Tris template and one narrow confirmed-quote operation using
synthetic data and its own authorized sandbox actor. No wrapper pack is needed
for the initial increment. If an independently validated composition need
later warrants it, an installable/versioned
[Agent Capability Pack](../../platform/agent-capability-packs.md) may wrap
expressly exported supported App/Core contracts with independent review and
binding. Prefer declarative wrappers, with isolated code only if necessary.
Do not fork the vendor App, use private endpoints or combine authority across
Apps or tenants. Missing exports fail closed.

The Core decision retains default denial and revocation, safe result-only disclosure and no
generic public CRUD. Programmatic MCP invocation is a UX precedent only,
not a precedent for skipping checks.
Retain separate requester, actor, approver, grant/policy and durable outcome
attribution. The canonical concept, model of authority, lifecycle,
signed-in/public comparison and quote receipt example are in
[Agent profiles and governed actors](../../product/AGENT_PROFILES.md).

## Alternatives and consequences

A persona-only profile or a human user's shared privileges would obscure
attribution and authority. Public generic workspace capabilities would make
a narrow external audience indistinguishable from staff access. Neither
is the accepted direction. App-owned workflows, explicit review and bounded
results allow narrowly described business intent while retaining Core's
current governance and approval perimeter. New lifecycle, admission,
receipt and revocation behavior requires separate implementation, independent
maintainer review and real authorized qualification.

A vendor-specific fork or undocumented private-endpoint wrapper is not an
acceptable substitute for a published operation. Missing exports leave a
capability unavailable. Independent pack admission, published export
contracts, lifecycle and bounded composition are deferred additional Core
contract work, not a prerequisite for the App-native prototype.

Current tool-free public visitor behavior, existing access policies and
approval requirements remain intact. This decision grants nothing, introduces
no runtime dispatch or transport and is not release or deployment evidence.
See [ADR 003](003-singular-resident-harness.md), [ADR 011](011-public-app-extension-platform.md)
and the [access-control contract](../../product/ACCESS_CONTROL_CONTRACT.md).
