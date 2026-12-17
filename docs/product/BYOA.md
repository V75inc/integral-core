# Bring your own agent

External agents connect to Integral through MCP. They can discover and invoke exposed capabilities under authenticated identity, workspace scope, resource permissions, and applicable policy/review paths.

The external agent remains responsible for its own reasoning and model environment. Integral remains responsible for the substrate perimeter and resulting authorized effects. A tool description or skill cannot replace a grant.

Use the deployed MCP transport and authentication configuration. Inspect current tool discovery rather than hardcoding an old catalog. Supply required scoped inputs and preserve the backend's error and result semantics.

MCP resource results expose `action_url` links using the deployment's trusted
`APP_BASE_URL`. Configure that value to the public SPA base URL behind a reverse
proxy. Clients should copy these URLs rather than invent a hostname. Native
browser links remain relative. This presentation does not change resource
permissions, receipts or source evidence.

Reads and writes need separate qualification. Test two principals/workspaces, private library visibility, revocation, invalid scope, proposed changes, approval application, and exact record readback. An HTTP success must not be presented as a completed effect if the result reports review or uncertain status.

Inbound MCP is distinct from outbound external MCP connectors. Neither establishes an agent-to-agent peer delegation fabric. For architecture, read [resident harness](RESIDENT_HARNESS.md); for application capabilities, use the [extension contract](../platform/extension-contract-v1.md).

### Delegated MCP tool permissions

MCP enforces the authenticated OAuth grant for discovery and invocation. Read,
propose and execute grants cover the corresponding catalogue operation classes
and the classes below them. The legacy standalone `integral` grant includes
read and propose. An empty or unrecognized grant exposes no tools. Clients
using a tool advertised as propose, including the mixed App-operation dispatcher,
need a propose or execute grant. Existing workspace and approval checks still apply.
