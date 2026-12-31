# App settings UI contract

All App-specific settings UI controls **MUST live in the standard App settings
dialog**, opened by the Settings control in the App header. This rule applies
to developers, coding agents and the resident agent, including packaged Apps
and installed customizations. The dialog is the single settings destination
across the App's Home, Tracks, dashboards and custom views.

## What belongs in settings

Put persistent App configuration here: defaults, preferences, workflow options,
numbering rules, integration options and other values that govern how the App
behaves. Declare supported controls in `app.settings_schema`; Core renders them
with the shared `AppSettingsForm` inside `AppSettingsModal`.

Home, dashboard, Track, Entry and extension views **MUST NOT introduce their own
settings forms, settings tabs, configuration drawers or duplicate editors**.
A shortcut may direct the user to the standard dialog through a supported host
navigation mechanism; it must not create another settings surface. Do not
invent an SDK navigation target or route that the running host does not expose.

Everyday work stays on its operational surface. Creating a record, recording a
transaction, filtering the current view, or running a declared business action
is not App settings. A Home form may perform that work; a Home form that changes
an App-wide default is a settings editor and belongs in the settings dialog.
Do not disguise configuration as an Entry, Track or business action to avoid
this requirement. Account and workspace settings retain their own Core-owned
surfaces.

## Synergy on Integral

The optional **Synergy** workspace feature is off until explicitly enabled.
The workspace owner opens **Workspace Settings → Synergy** and checks the
reviewer, read sources, Field visibility, minimum spare capacity and channels.
Chat requires agreement to the named conversation. Until permission to retain
notice existence is granted, no interruption is allowed. Chat and Inbox share
one initial claim per request and recipient. An ambiguous send never switches
channels. Switching off stops new observations and hides current projections.
An earlier neutral notice may remain. The linked evidence is checked again.

### Review a purpose

The host verifies the installed package and a separately signed scope using
`INTEGRAL_SYNERGY_SCOPE_DIR` and `INTEGRAL_SYNERGY_SCOPE_PUBKEY`. The
`synergy-observer` package cannot issue its own grants. For the complete
scope and sender documents see the executable fixture in
`backend/tests/contract/test_synergy_signed_optional_install.py`. The signed
documents must agree on the purpose, owner, actor, objective, Tracks and expiry.

| Purpose | Common goal field | Need and offer fields | Quantity |
|---|---|---|---|
| `operations.v1` (default) | `dispatch` | `equipment_needed`, `equipment_available` | items |
| `workshop.v1` | `initiative` | `skill_needed`, `hours_offered_for` | volunteer hours |
| `resources.v1` | `goal` | `resource_requested`, `resource_offered` | one agreed unit per resource |

Each installation has one purpose, a private Track pair, one pinned objective
and an `anchor` request with up to three `additional_requests`. Separate
workspaces can run different purposes concurrently. Entries must share the
objective through authorized Insights relationships and have positive integral
`units`. An operator can sign up to 32 direct `aliases`, for example mapping
“HTML tutor” to “HTML mentor”. Chains and cycles are rejected. An expression
of interest cannot stand in for an offer. Matching uses typed data and
explicit equivalence. No text or private data is sent to a model.

The worker divides a 25-comparison budget across requests and advances a
durable offer cursor. The Field displays one current suggestion per visible
request. Only the recipient sees **Open in Chat**, and only when an exact
delivery receipt still resolves. A correction does not inherit the old link.
Read failures hide the evidence immediately. A temporary error can retry three
times. Denial stops polling until the workspace is reopened or refreshed.

### Authorize a private action

`private_operations` defaults to empty. The signed allowlist and an explicit
owner grant are both required. Start with **Dry run only**. Neither a match
nor an enabled channel grants permission to execute.

- `flag` automatically flags the exact proposal for private review. The owner
  can dismiss the flag.
- `reserve` automatically opens an approval request. The owner can decline
  or hold the entire offer for that request and later release it. A hold is
  local to the installation, policy generation and offer revision. It does
  not book stock, contact a person or assert that a workshop took place.
  A competing request cannot hold the same offer revision concurrently.
  If the original request becomes inaccessible, its hold remains conservative
  until expiry, an offer revision or a policy change.

Only the owner sees decision controls. Each decision rechecks authority and
evidence under the graph transaction, records the person and original service
actor, and deduplicates replays. The normal approval and tool boundaries for
external or third-party actions remain unchanged.

### Local verification

Install locked backend dependencies with the dev and test extras, run
`npm ci` in `frontend`, and put PostgreSQL utilities and a Python with
Playwright on PATH. Install Playwright Chromium or set `CHROMIUM_BIN` to
its executable. From the Core root, run `bash scripts/synergy-local-check.sh 3`
then `SYNERGY_PROOF_CHAT=1 bash scripts/synergy-local-check.sh 4`.
Check that the available quantity changes while the same request and
permission rules hold. The signed workshop path also exercises keyboard
approval in a narrow viewport. No Business package, hosted identity or
model key is required. Keep the private scratch directories off source control.

## Developer implementation

Declare an object schema under `app.settings_schema`, using the controls the
current shared renderer supports. Give fields clear titles, descriptions,
defaults and validation. For example, this is an excerpt of an App declaration:

```yaml
app:
  settings_schema:
    type: object
    properties:
      record_prefix:
        type: string
        title: Record prefix
        description: Prefix used for new record numbers.
        default: REC
    additionalProperties: false
```

Core reads the installed App through `GET /api/apps/{app_id}/settings` and
persists through `PATCH /api/apps/{app_id}/settings` with a
`{"settings": {...}}` body. Keep schema validation, current App policy and
canonical persistence authoritative. A visible control or package declaration
does not grant permission. Read configuration from the injected public App
facade, rather than private Core imports or a separate browser-local settings
store.

Core's required installation step may collect initial values using the same
schema. It is part of the canonical install flow, not a second post-install
settings editor. Subsequent editing belongs in the App settings dialog.

If a required control is not supported, propose and implement a reviewed
extension to the shared settings renderer and its public contract. Do not add a
parallel configuration panel or assume arbitrary custom settings slots exist.
This contract adds an authoring/review requirement; it does not claim a new
runtime slot or automatic semantic detection of misplaced settings forms.

## Agent authoring and maintenance

- Classify requested controls as App configuration or operational work before
  proposing a Home, view or App design.
- Use the App settings schema and standard dialog for configuration. Preserve
  existing values and unrelated fields; apply schema changes through the
  supported definition/model lifecycle and any required migration.
- Use only available, authorized tools and ordinary approval paths. Do not
  invent a settings-write tool or claim a proposed change is saved.
- When revising an existing App, move duplicate settings controls into the
  standard dialog and preserve their values. Verify the canonical readback.

## Review and qualification

Check every App surface for duplicate configuration controls. Verify the
Settings entry point from each App view, readable labels, defaults, validation,
save/reopen persistence, narrow screens, keyboard use and permission denial.
Confirm operational forms still work and existing settings survive upgrades.
Use the shared toast convention for update notifications. A successful compile
does not establish UI compliance; record browser evidence separately.

See the [extension contract](extension-contract-v1.md),
[Home SDK](app-home-sdk.md) and
[agent authoring contract](../operational-models/AGENT_CONTRACT.md).

### Settings entry visibility

Show the App header Settings control only when there are configurable fields or applicable function-access controls. Existing function grants remain manageable even if the current App definition no longer declares roles. Hide the control when neither exists. When only function access is available, open that section directly without an empty Settings tab.
