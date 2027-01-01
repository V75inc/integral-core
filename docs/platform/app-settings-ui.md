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

Start with the [guiding vision](../product/SYNERGY.md#guiding-vision) and the [four questions for a useful insight](../product/SYNERGY.md#design-test). The purpose tells Synergy which relationships matter. The settings below bound what it may read, suggest and do.

The optional **Synergy** workspace feature is off until explicitly enabled.
The workspace owner opens **Workspace Settings → Synergy** and checks the
reviewer, read sources, Field visibility and channels. Measured relationships
also have a minimum spare capacity.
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

The following existing signed presets remain supported. New purposes use
the relationship contract below and do not require adding a preset.

| Purpose | Common goal field | Need and offer fields | Quantity |
|---|---|---|---|
| `operations.v1` (default) | `dispatch` | `equipment_needed`, `equipment_available` | items |
| `workshop.v1` | `initiative` | `skill_needed`, `hours_offered_for` | volunteer hours |
| `resources.v1` | `goal` | `resource_requested`, `resource_offered` | one agreed unit per resource |

Each installation has one purpose, a private Track pair, one pinned objective
and an `anchor` request with up to three `additional_requests`. Separate
workspaces can run different purposes concurrently. Entries must share the
objective through authorized Insights relationships. These three presets use
positive integral `units`. For these presets an operator can sign up to 32
direct `aliases`, for example mapping
“HTML tutor” to “HTML mentor”. Chains and cycles are rejected. An expression
of interest cannot stand in for an offer. Matching uses typed data and
explicit equivalence by default. Inference is off unless both grants below agree.

The worker divides a 25-comparison budget across requests and advances a
durable offer cursor.

An operator may additionally sign `linked_requests: true` for a local
`resources.v1` scope. This opt-in requires a fresh workspace review. The
observer looks at up to 25 authorized incoming REFERENCES on the approved
objective. The pinned anchors come first, followed by typed needs in Entry ID
order, up to eight requests total. The public vocabulary option is incompatible
with this scope. Track membership alone cannot activate discovery.

### Watch selected sources continuously

In **Workspace Settings → Synergy**, choose what to look for and where to look.

- Leave **Purpose** blank for **Broad discovery**, or choose **Use broad discovery**
  to return to it. The default looks for useful connections such as common needs,
  complementary work, dependencies and risks. The exact purpose shown is saved
  with the approval. A new default cannot change an existing mission.
- Enter a mission to narrow the search, for example “Help young people gain
  practical experience in technology.” Synergy evaluates connections against
  that mission without requiring matching rules or a domain vocabulary.
- Select one or both named Track and entry-type sources. A broader purpose
  grants no additional access. A source outside the signed scope stays out.

Enable observation and authorize DeepSeek to review current and future entries.
Allow the Field and save. Chat and Inbox remain optional. This permission covers future edits. Changing the
purpose or source selection requires new consent. Stop observation by
disabling Synergy. Removing a host grant also stops authorized processing.

This option requires its own signed installation. Follow the purpose setup
below with `discovery` set to
`{"mode":"sources","model":"deepseek-v4.1-flash","calls":8}`.
Use a ceiling of 2, 4, 6 or 8 calls per UTC day. Independently approve the
exact installation payload digest (`compute_bundle_payload(scope_bundle).hex()`)
in the host's `INTEGRAL_SYNERGY_APPROVED_SOURCE_GRANTS` JSON array. Approve
only Tracks cleared for ongoing disclosure to Ollama Cloud. An existing
excerpt grant cannot authorize this mode. The installation still needs the
signed objective, private recipient and scoped read authority.

Each minute the existing worker sweeps selected sources oldest update first.
It reads at most six entries per Track when both are selected or twelve
from a single Track, then repeats completed sweeps. Entries need no manual
link to the objective. Both the observer and the receiving owner must be
able to see each source. Only active human originals with inherited visibility,
nonempty text, a title of up to 130 characters and a body of up to 640
characters qualify. To watch the ordinary **New Post** composer, sign each
Track’s built-in **Post** type. Other entry types remain excluded.
Attachments, derived records and the objective itself stay out of the packet.

The model compares at most twelve distinct texts per review. If the previous
window is full and there is room after changes, Synergy can bring back up to
three older entries. It checks one oldest-first page and searches by at most
two distinctive words from the new material in each selected Track. These
local queries use the ordinary access-filtered title and body search. The
worker checks at most 24 candidate IDs under both identities and requires a
previously observed revision. It uses the goal when ranking evidence. A
shared word alone cannot authorize a suggestion. It may find none.

The Field shows
up to four current connections and can retain up to four more from three
earlier reviews under the same activation. This window does not compare every
record in a large history. Removing a source or changing its revision
invalidates the dependent live explanation. Already delivered notices cannot
be recalled. Synergy rechecks the evidence before each model call, on
publication and when opening the result.

An old Chat notice can remain visible as unavailable. Opening it requires
current permission to both entries and the reviewed revisions. Restoring
access to an identical window can reuse a verified review. An edit never
repurposes the old link or issues a second interruption for the same pair.

A review reserves two calls even if the model abstains. Unchanged input
does not spend a new review. At the daily ceiling, progress waits for the
next UTC day without a settings change. A definite provider failure or a review
invalidated by a temporary permission change can retry once after two
minutes. The exact input must be authorized again and a fresh review must
fit the daily limit. A lost response cannot
authorize publication or automatic resubmission of that same packet.
The worker can move on to later input after the uncertainty window.

### Give Synergy a goal

The workspace purpose sets the direction. A goal describes one measurable
change worth looking for within that purpose. For continuous discovery, the
reviewing workspace owner can open **Apps → Synergy → Goals & purpose**.
**Set up goal tracking** creates four private Tracks once inside that App.
It leaves source permissions, model approval and the current schedule alone.

| Track | What to record | How it connects |
| --- | --- | --- |
| Goals | The change, beneficiaries, steward, baseline or measurement plan, target, review date and optional search guidance | Each Goal is a measurable outcome. Choose one to guide discovery. |
| Strategies | A proposed approach, version, decision and reasons | Link the goal and any supporting or conflicting evidence. Save a new entry for a revised approach. |
| Actions | A step, responsible person, due date, progress and receipt | Link the strategy version. Record acceptance and completion separately. |
| Evidence | An observation, date, source, comparison and degree of certainty | Link the goal and optionally the related action or a corrected observation. |

For example, if ten learners should independently publish a web page,
an offer of mentors is a lead. A workshop can be completed. The attendance
sheet alone leaves the effect on learners' ability inconclusive. These
entries document decisions and observations. They do not attest to anyone's
consent, authorize execution or certify a result.

1. Select **Open Goals → New Goal**. Enter a one-line title of up to 130
   characters. Give the target and optional search guidance up to 180
   characters each on one line. Add more context in the body. Set the
   discovery status to **Ready** and save.
2. Return to **Goals & purpose**. Choose the goal, check the target and
   search guidance, review the sources, confirm the DeepSeek review and
   select **Save Synergy**. The selector considers the 25 most recently
   updated active Goal entries and the current selection. An older goal
   can be updated after reviewing it. Choose **Use purpose only** to
   deliberately return to discovery without a goal.
3. Open the Field or ask the resident assistant. Both use the currently
   approved goal. Follow the goal link for the original record. Open
   **How discovery works** to see the scope, purpose and any search guidance.
   Select a connection to inspect **Still uncertain**, **Next decision** and
   **Supporting excerpts**. With purpose only, the mission is plain text.

Only the selected title, target and guidance join the purpose for both model
passes. This is separate from the existing authorized input excerpts. The
four Tracks do not become watched sources. Approval binds the exact Goal
revision. Editing it, losing access, leaving Ready or passing the end of
the review day in UTC blocks discovery under that approval. Reopen settings
and review the selection. The previous activation cannot silently resume
under a different purpose. Signed source and provider limits still apply.

### Ask the workspace assistant about Synergy

In **Agent**, ask “What has Synergy found for our mission? Link both sources
and suggest one thing to check.” The resident assistant can look up the
active purpose, latest review status and available connections through
Integral Insights. A follow-up can narrow the answer without editing the
mission. A suggestion does not establish an agreement or an outcome.

The signed discovery installation registers the read-only workspace tool
`synergy_insights`. The assistant uses `integral_list_workspace_tools` and
`integral_call_workspace_tool` with an empty input object for the overview.
For an earlier connection ask, for example, “What did Synergy find about
the shoreline?” The tool input `{"query":"shoreline"}` matches all supplied
words as case-insensitive substrings of the title, reason, uncertainty or
decision. Use 1–100 printable characters. Search returns at most four
currently readable results. Only the authorized owner who receives the
suggestions can read them. The lookup
reuses the Field projection. It cannot start a new review, deliver an alert,
take action or select another workspace. The normal assistant turn still
uses the configured chat model.

For continuous discovery, Synergy keeps a bounded index of references to its
review records in the same transaction as observation progress. An unordered
pair appears once, with its newest review. A later negative review retires
prior pairs fully covered by that review. An unrelated review may leave
earlier suggestions available. The archive retains up to 48 pointers across
24 earlier reviews in addition to the current review. An existing notice
can resolve its exact pair and revisions while they remain in this index.
The index contains no copied source text. It grows from retained references
as new reviews commit. It cannot reconstruct previously discarded reviews.

Each read rechecks authority and revisions for the entire review, including
context beyond the two displayed sources. If any input disappears, its
dependent explanation is withheld. A new approval starts a separate window.
The tool returns titles, a reason, uncertainty, a decision question and
two source paths per suggestion. Older reviewed records without the two
new fields show a generic reminder to verify the sources. If
access ends, subsequent lookups cannot retrieve those insights. Replies
already delivered to Chat can retain text and links. Opening the underlying
records still requires current access.

### Discover connections from a purpose

The optional private Synergy App can run with a plain-language purpose and no
matching profile. In **Workspace Settings → Synergy**, enable Synergy, describe
the outcome you want, authorize cloud review of that text, allow both sources
and Field suggestions, and save. Chat and Inbox are separate opt-ins. Editing
the purpose clears the cloud checkbox. The owner must consent again. Keep
private information out of the purpose. A new purpose replaces the old
projection, even while the next scheduled review is pending.

The operator signs a private installation with the existing identity, objective
revision, two Track and entry-type grants, owner and notice authority. Use a
distinct purpose ID such as `discover.v1` in both approvals. Omit anchors,
relation templates, linked requests, vocabulary grants and operations.
Provide `discovery.model` as `deepseek-v4.1-flash`, `discovery.calls` as a
finite ceiling from 2 to 8 and `discovery.excerpts` as 2–12 distinct digests
computed by `Excerpt.digest()`. The host must independently supply those
exact digests in `INTEGRAL_SYNERGY_APPROVED_EXCERPTS` as a JSON array, or an
array of separate complete arrays when hosting multiple scopes. Clear the
actual title and body for release to Ollama Cloud before including a digest.
A digest grants no read access. There is no implicit clearance of future edits.
The local daemon on loopback port 11434 must already be authorized and expose
`deepseek-v4.1-flash:cloud` with the expected Ollama remote host and model.
No substitute model or automatic provider retry is allowed.

The scheduled observer reads at most 25 inbound REFERENCES to the signed
objective through Integral. Only active, approved entries seen by the actor
and the owner can enter the packet. It sends the purpose, temporary indexes,
titles and bodies only. DeepSeek may choose zero to four disjoint pairs.
A proposed link needs two verbatim excerpts. A fresh call to the same model
reviews the candidates against the full original texts and the purpose. It is
a second judgment, not independent factual verification. A reviewer can still
be wrong. Integral Insights checks current relationships before publication.
The owner can inspect the sources in the Field. The existing notification
claim suppresses repeat interruptions for the same pair across channels.
No reservation, outreach or other execution capability is granted.

One review reserves two calls in advance, even on failure or abstention.
A committed claim blocks replay for the same activation and evidence. A
lost response stays pending until a deliberate new owner authorization.
A fresh activation, including a settings resave, or changed eligible evidence
may spend another review. A four-review budget therefore permits at most
three more after an initial review. The owner must request new operator
authorization after exhaustion. Unapproved edits or lost access withhold
the old explanation on subsequent reads. Previously read information,
neutral notices and previously authorized disclosures cannot be recalled.
This is a small, explicitly approved text window, not a search of all
workspace history. Do not grant access to private production data.

### Configure another purpose

For local rule-based matching without a model, use the following alternative.
Do not combine it with purpose discovery.

The operator includes a distinct versioned `purpose`, `linked_requests: true`
and a declarative `relation` in the existing signed `scope.json`. The same
purpose ID belongs in the sender approval. Use lower-case identifiers such as
`archives.v1`. The example below is only the purpose-specific fragment. It
cannot activate a workspace by itself.

```json
{
  "purpose": "archives.v1",
  "linked_requests": true,
  "relation": {
    "title": "Connect field notes with the local archive",
    "left": {"label":"Observation","plural":"observations","field":"@body","context":"district"},
    "right": {"label":"Reference","plural":"references","field":"@title","context":"collection_area"},
    "question": "Compare the two dates and locations before drawing a conclusion.",
    "concepts": [
      {"label":"Shoreline change","left":["shifting shoreline"],"right":["coastline survey"],"exclude":["cancelled"]}
    ]
  }
}
```

- Each side maps one already reviewed private Track and Entry type. The
  existing wire names `needs` and `offers` identify the left and right inputs.
  Use a custom field name on each side for exact equality. For a title or
  body, supply approved literal phrases on both sides of each concept.
  An optional context field on each side must match exactly. When both are
  omitted, the shared objective supplies the context.
- The local matcher folds case and normalizes Unicode. It accepts up to
  20 concepts with up to 12 phrases per list. A concept with an excluded
  phrase is ineligible. No match, multiple concepts or text over 8,192
  characters produce no suggestion. This is explicit vocabulary matching.
  It cannot infer arbitrary intent or understand every negation.
- Omit amounts for a qualitative relationship. The Field then shows the
  original sources and any unpaired observations. There is no spare
  threshold or quantity progress. For capacity matching, provide each
  side's `amount` field and one shared `unit`. Both amounts must be positive
  integers. The second must cover the first plus any required spare.
- A signed label and optional local marker identify the result. Only the
  relevant marker and presentation labels reach the projection. The signed
  vocabulary, selector rules and raw bodies stay out of the projection.
  Private source links are rechecked on access.
- No executable expressions, external model or alias review are admitted
  for a custom relation. No profile adds a grant. Only exact measured
  records can qualify for a separately authorized private hold. Owners
  still approve it. Changing the signed definition requires renewed review
  and activation. Disable before replacing the approved bundle.
- The same 25 linked entry and eight primary record bounds apply. See
  [the reproducible examples](../developer/synergy-guyana.md) for two
  different domains in the same test runner.

### Inspect connections

Open **Apps → Synergy → Home**. The Field replaces the generic track shortcuts
on this App's Home. The workspace overview neither fetches nor renders it.
Select either source or a dashed suggestion to inspect the reason and
follow the source links. **List** presents the same evidence in reading order.
**Show on map** returns keyboard focus to that connection. **App details**
opens the native track and administration controls.

When Synergy is active, the native workspace **Feed** also offers **Feed**,
**Hybrid** and **Field** layouts. Wide screens start in Hybrid. Narrow screens
show a single pane and offer Feed or Field. Preferences stay in this browser
per account and workspace. In Hybrid, choose either endpoint to locate its
entry in the loaded feed. Scrolling or focusing a related entry selects it in
the graph. The active line grows beside the title and first row of details
and retracts as you scroll to another entry. With reduced motion it changes
instantly. Filtering keeps suggestions with a visible endpoint. If a related
entry is outside the loaded pages, follow its authorized source link.

This layout uses the existing feed and the same permission-checked Synergy
projection. It does not grant Synergy permission to read other Tracks or
send the feed to a model. The Field displays one current suggestion per visible primary record. A suggested
connection does not reserve resources or establish an agreement. Chat and
Inbox deliver notifications under the configured policy. Visiting the Field
never sends another notification. Only the recipient sees **Open in Chat**, and only when an exact
delivery receipt still resolves. A correction does not inherit the old link.
Read failures hide the evidence immediately. A temporary error can retry three
times. Denial stops polling until the Field is reopened or refreshed.

### Follow a goal

With linked discovery enabled, the Field centers on the approved objective.
Select the center for an overview. A dashed marker identifies a
possible match. An **Open need** or **Unpaired** observation has no current suggestion the viewer can
see in this window. **Focus feed** limits the loaded entries to the selected
sources. **Show all entries** restores them.

For measured pairs, the owner can **Revise need**, **Pass** or choose **I’ll coordinate** from
the live Chat notice or **Follow up** in the Field. **Record result** requires
a quantity and a short observation. Reports and revisions are private to
that owner and tied to the reviewed pair of source revisions. **Reopen**
resets the current decision while preserving the plan quantity and history.
A reported result still needs verification. A hold requires its own approval.
See the [Guyana test scenario](../developer/synergy-guyana.md) for a walkthrough.

### Ask DeepSeek to check public synonyms

Only enable this on a host authorized to use an existing, signed-in Ollama
daemon. No model key is read or stored by Synergy. The operator must approve
the disclosure of the **public catalog terms** and the fact and timing of
a comparison. Never place personal names, private project details or source
content in this dictionary.

1. Sign a suggestion-only scope with `public_alias_review` set to
   `deepseek-v4.1-flash`, no private operations and one or two candidate
   offer terms in `aliases`, for example `{"barcode scanner":"barcode reader"}`.
2. Set `INTEGRAL_SYNERGY_PUBLIC_TERMS` on the host to the same JSON dictionary
   of independently cleared terms. The default is absent. A missing or
   different dictionary disables the reviewed binding. Do not use wildcard
   values. Review the workspace settings and enable observation as owner.
3. A new authorized offer with the correct quantity, objective and Insights
   relationship can trigger one comparison per term pair per activation.
   An exact name continues through the ordinary deterministic path. Only
   the signed catalog pair and a fixed classification prompt are sent. No
   record ID, goal, quantity, user text, chat or workspace is sent.
4. The host checks the loopback Ollama catalog at `127.0.0.1:11434` for
   `deepseek-v4.1-flash:cloud` mapped to the expected model on
   `https://ollama.com`. Redirects, fallback models and incomplete or
   malformed answers are rejected. Only an explicit equivalent classification
   allows the candidate to proceed. The Field labels the suggestion and
   points to the original offer. It grants no tool or booking rights.

The existing scheduler claims a private vocabulary receipt under the work
lease after the Insights check. It releases publication locks for inference
and then repeats authorization and evidence checks before any effect. The
receipt stores model, version, actor, job, scope and verdict without recording
prompt text. A timeout or a crash with an uncertain response withholds the
candidate. No automatic retry spends a second call. An operator must inspect
the withheld or pending receipt and explicitly renew activation to retry.
Revoke the scope to stop processing. Bytes already delivered cannot be recalled.

For the optional live browser check, run
`bash scripts/synergy-local-check.sh 3 --live-public-terms` on a host with
the above Ollama session. This isolated test makes at most two cloud
comparisons using fictional catalog terms. It checks a scanner and a stand,
the signed App, native Chat, Field, replay, removal of the host grant and
scope withdrawal. Without the flag the same test replaces inference only.
The fixed loopback adapter binds the approved remote identity and a strict
enum response. It does not start a second agent or grant the model a tool.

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
