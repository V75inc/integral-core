# Private managed profile operation actor identity lifecycle

This is a persistence and owner-management slice, not an operation permission.
A managed profile's dedicated operation identity is stored in its existing
canonical workspace-rooted `WorkspaceConnectionProfiles` record. It is
distinct from the existing non-login ACL User, a visitor-channel identity,
a human and an App-bundled AgentConfig. Generic policy, tool discovery,
App operations, login and public connector admission do not consume it.

## Disabled by default

`INTEGRAL_MANAGED_PROFILE_ACTOR_WORKSPACE_ALLOWLIST` is an exact deployment
workspace allowlist (default empty). It has no wildcard or management API.
Only explicitly authorized isolated workspaces should be configured during
qualification. A workspace owner/admin must also pass the current
authenticated profile-manager checks; opting in does not grant anything.

## Private owner lifecycle

The authenticated workspace profile-management API offers:

- `GET /api/workspace/agent-profiles/operation-actors` — manager status only.
- `POST /api/workspace/agent-profiles/operation-actors/provision` — takes the
  exact profile `key` and current `expected_revision`.
- `POST /api/workspace/agent-profiles/operation-actors/revoke` — same input,
  withdraws an existing identity only.

Provision requires a current published and eligible isolated profile, its
actual canonical guest service principal, and a tool-free published public
profile identity or an offered staff profile. No enabled public route or
assigned external connection is admitted for a private public preview.
Publishing existing profiles does not automatically provision the new actor.
The explicit owner action creates one opaque identity per exact profile.
Concurrent/stale configuration updates reject; an exact current repeat is
idempotent.

A changed publication is reported stale; explicit owner reconfirmation
retains the same identity and records the new publication. Revocation keeps
a permanent tombstone in this slice, so neither a new publication nor
reprovisioning can silently reuse revoked authority. A verified manager can
still revoke an existing identity after deployment opt-in is removed.
Inspection and provisioning remain disabled outside the allowlist.
The status projection exposes neither the raw operation identity nor
existing private service IDs. It always states `activation_supported: false`.

Mutation requires the transactional graph, the normal membership/identity
authorization fence, exact configuration revision and durable workspace
relationship audit intent. The provision, reconfirm and revoke facts are
captured in the same transaction through the normal sharing outbox. Failure
to persist audit intent rolls back the identity change; subsequent delivery
is the ordinary independent outbox responsibility.

This slice makes no changes to existing profile tool selection, memberships,
public identity lifecycle or policy issuance. A future reviewed dynamic App
operation contract still needs actual owner grants, current actor, requester,
App operation and consent enforcement at effect and result release,
transactional canonical receipts and separate public hosting approval.
