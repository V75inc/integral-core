# Agent profile App permissions

A profile selects narrowly defined App tools and skills. The owner configures
Off, Review or Standing for each exact capability. Every call still requires
current authority; an automatic permission removes only optional human review.
The same contract applies to typed read and write operations. Public Web Chat
and WhatsApp supply their admitted published profile and verified requester
context; neither conversation text nor model arguments select that authority.

## App declaration

Use the existing registered App operation contract for both reads (`kind: read`)
and writes (`kind: execute`). Export the exact operation and its underlying tool
through `app.profile_exports`, version 1. Operations need closed input/output
schemas, explicit typed authorization, an idempotency declaration, matching tool
inputs and compatible explicit audiences. A query tool can be wrapped in a
registered read operation using the same handler. An export is metadata; it
neither registers a handler nor grants access.

```yaml
profile_exports:
  version: 1
  operations:
    - key: change_reservation
      tool: change_reservation
      audience: public
      tool_audience: public
  skills:
    - key: manage_reservation
      name: Manage a reservation
      audience: public
      required_operations: [change_reservation]
      required_skills: []
      instructions: >-
        Collect the requested change, obtain any required customer confirmation,
        then call the reservation operation. Report pending review as pending.
```

Apps own business fields, identity matching, conversation procedures, validation,
confirmation requirements and response wording. Core has no contact, inventory,
email collection or request-filing workflow. A skill's instructions cannot grant
permission. The public tool catalogue is built from current signed registrations
and exact owner grants, using Pydantic AI's supported JSON Schema tool adapter.
Descriptions include the declared operation key so App skill references resolve
against namespaced model tool names.
Native staff profiles and public channels share the signed tool builder and policy
executor. Native invocations use the trusted harness run ID; visitor invocations
use the verified channel event ID. No resident staff broker or generic CRUD tools
are added to public profiles.

## One owner save

The managed-identity and profile-grant workspace allowlists still default empty.
They are operator admission controls, separate from installation and owner grants.
The authenticated Agent Profiles editor submits one
`PUT /api/workspace/agent-profiles/permissions` with a profile key, expected
configuration revision, unique request ID, and complete mode and skill-scope maps
for each changed installation. Include each current source fingerprint. Omitted
Apps retain their settings; explicit `withdraw` removes their grants.

Core checks current management authority, signed installed definitions and the
issuer's exact delegable App roles. It commits settings, actor binding, exact
Policy nodes and audit intent together. Policies are rooted at the profile's
non-login principal. Old policy nodes are disabled on replacement. They remain
for approval/audit history and cannot authorize execution after replacement.
A policy alone is insufficient: execution rechecks the matching profile grant,
publication, artifact, issuer authority and capability path.

| Mode | Behavior |
| --- | --- |
| Off or absent | Exclude from discovery and deny invocation. |
| Review | Record an exact durable Approval; an authorized human decides through the existing approval service. No business effect occurs before approval. |
| Standing | Execute automatically if the App permits direct execution and all current authorization checks pass. |

An App-staged operation cannot be configured Standing. Skill-only scope restricts
an operation to its declared dependency path. A separate standalone operation
permission is independent of a skill. Required dependencies cannot be Off or
weaker than the selected automatic skill. Current public profile permissions may
be edited while connected; stale bindings and calls fail closed.

## Execution, requester scope and approvals

The host derives the installation, operation, skill ancestry, profile principal,
publication and requester context. It calls `invoke_profile_operation`, which
uses the existing App operation dispatcher, policy evaluator, typed effect permit,
transactional receipt and outbox. The profile is the agent actor and record author;
the permission issuer remains the independently checked authority ceiling.

`OperationContext.requester` is an optional defensive copy of trusted channel data:
`channel`, `identifier`, `scope`, `event_id`, `message` and completed `history`.
Web Chat supplies its admitted visitor session identifier and provision scope;
WhatsApp supplies its verified sender identifier. Apps must never establish record
ownership from a phone number, email or name typed into chat. Typed target resolvers
receive the same trusted context. Their resolved target properties are omitted
from model-facing schemas and rederived by the dispatcher before authorization.

Review captures original and resolved input, current definition and trusted profile
invocation in the existing Approval envelope. Approval executes under the original
profile principal, rechecks current grant and issuer rights, reruns selectors and
rejects changed targets. Replacing or withdrawing the grant invalidates the old
policy and pending authorization. Rejection uses the existing terminal decision
path. Approval never converts a visitor into an internal reviewer. Customer
confirmation is a separate App precondition and remains required when the App
requires it, including under Standing.

Tool results and final responses are released only under current profile authority.
Private diagnostic text-only model adapters reject tool-enabled prompts. A host
model adapter must pass the admitted tools and App skill instructions to its
supported model runner; it must not silently discard them or add staff tools.

## Upgrade and qualification

Legacy `requester_record`, `follow_up`, and `public_query_prefix`/phrase declarations
are not supported by this contract. Migrate the owning Apps to typed operations
and App-owned skills, sign and install the new packages, then explicitly save the
new permission selection. Old declarations/grants fail closed; do not silently
promote them. Upgrade comparison preserves old exposure metadata as opaque data
so local conflicts remain visible, while validating the historical record schema.
Incoming packages and effective upgrade candidates still compile strictly. This
comparison path cannot register handlers or authorize a capability. Keep
publication, channel/certificate admission and deployment separate from saving
permissions. Hosts must install the matching App SDK and refresh installed
handler registrations before the new permission selection is saved.

The independent PostgreSQL fixtures in
`backend/tests/contract/test_profile_operation_runtime_postgres.py` exercise
structurally different reservation and inspection records through the same Core
read/write and approval path. App-specific flow qualification belongs with the App.
Run the repository's full verification gate and applicable channel/hosting checks
before release. Local tests are not evidence of live provider or production rollout.

## Invalid model arguments

The profile tool adapter uses Pydantic AI's public `args_validator` and
`ModelRetry` facilities to allow one correction of arguments that do not match
the disclosed JSON Schema. Validation happens before operation invocation. It
does not invent or drop fields, supply authority, or change the App schema. The
corrected call still rechecks the current grant and uses the normal dispatcher.
Authorization, handler and output failures are not treated as input retries,
so an effect is never blindly repeated on that basis. Host model/turn budgets
remain in force. This recovery is shared by all App schemas and contains no
business workflow selection or App-specific fallback.

## Installing an App-supplied profile

A signed App can supply named workspace profile drafts through `app.profile_templates`. The workspace administrator sees each draft in **Settings → Agent profiles**, including the supplying package, audience, persona and requested App capabilities. The administrator can edit the wording, publish, choose narrower permissions and then configure a channel. Installation itself creates a rooted non-login identity with no workspace membership. Publication admits that same identity as a guest. Grants, channel exposure and scheduled work need their own authorization.

```yaml
app:
  profile_templates:
    - key: visitor_guide
      revision: 1
      name: Visitor guide
      audience: public
      icon: book
      persona: Answer visitors briefly using the approved information.
      requested_capabilities:
        reception: [answer_visitor_questions, find_hours]
```

Use an App-scoped signed library package and a transactional PostgreSQL installation. Each template needs a stable key, a positive revision, a name and an explicit `staff` or `public` audience. Requested capabilities are keyed by signed package slug. List each skill and its required capabilities. The owner can select eligible signed exports only within this ceiling. Ordinary App operations continue enforcing their own roles, targets, record access and approval requirements. An empty ceiling creates a profile without App operation access.

Repeated installs of the same App reuse its drafts. Separate installations get separate profiles and service identities. Bump the template revision when changing its defaults. A compatible update refreshes unedited fields and preserves local wording and the current publication. An audience or permission-ceiling change withdraws the old publication, assignments and operation grants and requires fresh review. Pausing the source App prevents use of its profile. Removing the template or uninstalling its App withdraws the profile. Existing manually created profiles and the `app.agents` scheduling contract have independent lifecycles.
