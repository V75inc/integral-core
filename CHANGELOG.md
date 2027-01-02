# Changelog

This pre-launch change record describes the supported Integral Core runtime.
Package publication and deployment are separate release gates; a local version
bump does not establish that a release is available on a package index.

## Unreleased

- Recognize Synergy by the same bullseye in the app, Feed, Field, settings
  and entry insights. Existing custom app icons are preserved.

- Scan Synergy insights in the Field’s List view. Expand evidence for a
  result, search across cited excerpts or open its connection on the map.
  Returning from a source restores the expanded list and reading position.

- Read Synergy insights on the entries they cite. Expand the Outcome and
  paired excerpts, open the connection in the Field and return to the same
  reading position. The Field and entry share one evidence layout with
  each excerpt under its source. Insight text in an entry matches the
  surrounding body text. The Outcome has more space below the map and
  the entry controls, including on narrow screens.

- Set up a private Outcomes Track in Synergy. Choose Context and Guardrails
  for each Outcome. Active Outcomes get independent reviews when discovery
  is authorized. Editing or pausing an Outcome invalidates work for its old
  revision. Earlier signed installations retain their original scope.

- See parallel Outcomes on one Field. A shared source appears once on the
  map. Inspect why a connection matters, what could contradict it and which
  original entries support it. Configuration records stay out of the Feed.

- Let the resident assistant recall current and earlier findings. Recheck
  the sources and permissions on every read. Looking up a finding does
  not start another model review.

- Follow the post under the pointer in Hybrid, even when all posts fit
  on screen. Scrolling away from the feed uses the reading midpoint.
  Keep the Field in sync as connections appear or are withdrawn.

- Restore Synergy connections when access returns to unchanged sources.
  Keep old Chat links unavailable after edits or deletion and discard late
  notice responses that arrive after an access denial.

- Let owners authorize selected Synergy sources once for ongoing DeepSeek
  discovery. The worker checks for new or edited entries without a prompt,
  rechecks access on each review and respects the configured budget.
  Existing approvals for individual excerpts keep their original scope.

- Let a workspace owner give Synergy a purpose in ordinary language. The
  optional DeepSeek mode discovers connections in approved text without
  domain matching rules, checks supporting excerpts and returns private
  suggestions through the existing Field and selected notice channel.

- Configure Synergy relationships through a signed workspace definition.
  Field and Chat use the configured labels. The same authorized observer
  connects measured requests and offers or qualitative observations and
  references. Existing signed presets remain compatible.

- Optionally discover typed needs connected to a reviewed resource goal.
  The Field shows open needs beside matched offers. Owners can revise a
  private target, coordinate or record an observation from Chat or the
  Field. The signed test suite includes a fictional Guyana ecosystem.

- Choose Feed, Hybrid or Field on the existing workspace Feed when Synergy
  is active. Hybrid places entries on the left and the linked Field on the
  right. The Field scrolls independently and shows authorized suggestions
  without duplicating activity or changing notifications. A reading indicator
  follows the active entry’s title and first row of details.

- Open the interactive Field from Synergy Home. Inspect current suggestions
  on a map or in a list, follow permitted sources and return to the existing
  Chat conversation. The workspace overview no longer shows suggestions.
  Refresh the App and Track lists after a workspace switch.

- Allow a signed, suggestion-only Synergy installation to check named public
  synonyms with DeepSeek through a separately authorized Ollama session.
  Updated the frontend js-yaml and ws locks for security advisories.

- Add optional Synergy workspace matching for equipment, workshop skills and
  shared resources. Owners can approve revision-bound private holds, dismiss
  automatic flags and open the original authorized Chat notice from the Field.
  Installation alone grants no read, delivery or execution rights.

## 0.1.2 — proposed PyPI release

### Highlights

- Add profile-scoped Agent Analytics with usage, tokens and cost attributed to the active agent, separating signed-in activity from public Web Chat. Missing provider pricing is shown as unknown, not zero.
- Add Zoom server-to-server, Read AI and bring-your-own-OAuth meeting connector support. Revalidate routine permissions at dispatch. Add a fail-closed ClamAV adapter for deployments that need attachment scanning.
- Improve native voice continuity and provider dispatch, including GPT Live browser audio, safe handling of empty calls or transcripts, and verified continuity for eligible WhatsApp sessions.
- Expand governed staff profile operations, execution attribution and named staff review. Keep business workflows in external Apps and enforce current workspace, profile and capability grants.
- Improve document, image and declared-query handling, including visitor image captions and bounded historical/relational recall. Document the governed profile boundary and public-conversation retention proposal; those proposals are not new default policies.

### Upgrade notes

- Review the release qualification guide and run representative upgrade tests before deploying. App packages with legacy requester-specific operation declarations require review and renewed owner permission. Optional connectors and attachment scanning still require deployment-specific configuration.
- This is a release candidate in source. PyPI publication requires independent review, merged exact-revision CI and final artifact checks.

### Changes


- Label image descriptions in Web Chat and display the caption supplied with an illustration. Visitors can open an explicit illustration link from the reply.

- Signed Apps can install workspace-specific agent profile drafts. Administrators review the packaged persona, audience and requested capabilities before publication and grants. [App profile templates](docs/backend/profile-review-policy.md#installing-an-app-supplied-profile)

- Web Chat’s embed-code and private-test routes authenticate the signed-in manager through the standard management endpoint contract. Embed builds can include the same reviewed illustrations as full-page chat.

- Local QA builds can display the issued full-page link for a pinned visitor host. Developer API now labels its specification separately from endpoint setup.

- The App sidebar lists primary tracks. Entry extension tracks remain accessible under Entry extensions on the App’s Tracks tab.

- Let profile tools request one schema-valid argument correction through Pydantic AI before execution, while preserving current authority and normal operation receipts.

- Published profiles can execute signed App read and write operations through shared policy, approval and receipt services. Exact owner permissions support Off, Require review and Allow automatically; business workflows remain in Apps. Legacy requester-specific declarations require App migration and a fresh owner permission save.

- Add read-only Tasks visibility to native chat and workspace navigation, using explicitly published task Entry semantics, live Entry permissions and independent resident-assignment readiness. No task execution or duplicated task store.

- Add tracking-only task authoring from Tasks and native-chat multi-task capture through a single explicit review, mapped canonical Entry fields, source provenance, and exact duplicate refusal. Recording a task does not assign, schedule or execute it.

- Add opt-in task semantics v2: explicit domain status, owner/project and dependency links, blockers and revision-checked completion evidence; expose current canonical task reads in native chat and retain admitted source locators in existing working memory. No assignment or task execution authority.

- Add bounded native relational recall of source-linked caller quotations and current published Entry relationships, keeping ambiguous names separate and current task/evidence readback authoritative. Integrate scoped historical archive recovery and canonical metadata refresh corrections.

- Add deterministic direct relational evidence reports with separate same-name candidates, canonical record and historical conversation citations, current permission/revision readback before publication, and bounded output. Keep evidence-only context mode for mixed reviewed workflows.

- Improve bounded historical recall with admitted project-qualified phrase recovery, diverse verified source candidates and exact quotation deduplication. In restored native history, prior relational results require a fresh governed read.

- Preserve a narrow read-only relational workflow nomination for a new authenticated request after a terminal interrupted relational read, using existing scoped Core receipts without changing reconciliation or approvals. Admit a bounded deadline-facet title fallback only for a unique readable task with published due-date semantics.

## 0.1.1 — PyPI release (2026-12-01)

- Prepare final package identity after qualification of the rc69 prerelease. Publication and exact-artifact qualification remain separate gates.

## 0.1.1rc69 — prerelease candidate

- Improve authenticated conversational information handoffs through bounded, current source discovery and declared read contracts. Keep reads within the existing governed broker and preserve ordinary discovery when source metadata is unavailable.

## 0.1.1rc68 — TestPyPI pre-release

- Update React Router and the ESLint subprocess dependency to patched releases after the fresh release audit identified new blocking frontend advisories.

## 0.1.1rc67 — TestPyPI pre-release

- Present staged changes inline in native chat before, during and after a call. A direct conversational reply can approve, reject or defer the single reviewed proposal. Users can discuss the change, revise an editable record, expand **View details**, and complete stronger review when required. Show verified completion receipts once.
- Reconcile historical approval states so resolved proposals do not block new requests.
- Keep Integral’s voice and text experience in one conversation. Realtime asks concise questions about eligible proposals and interprets natural replies, including dismissal. Spoken interpretations are read-only; approval or rejection still needs a direct authenticated review response.
- Shorten spoken navigation and results, suppress speculative repeated lead-ins, and keep the opening greeting intact while allowing caller interruptions.

- Render checkpoint and recovery review/apply receipts in the default CLI output, preserving full JSON review details and the existing recovery checks. Clarify collaborative workspace channel discovery.

The [Core dev qualification checkpoint](docs/ops/RELEASE_QUALIFICATION.md#core-dev-source-checkpoint--2026-11-30)
records the integrated source and test evidence through PR #294. These entries
are unreleased; a matching source version is not evidence of publication or
production deployment. Configured Realtime browser calls have been exercised with synthetic caller audio
on later local trees. Hands-free decisions and external delivery remain outstanding.

- Include the enabled record title in automatically generated scaffold tables and newly built default tables; correlate approval receipts across chat surfaces; show recent human-reviewed proposed changes in Approvals; separate local audio preparation from voice provider connection timeouts.

- Compose bounded exact voice reviews from ordered existing leaf projections, including multiple simple record creations, using canonical per-child validation and saved-outcome readback; retain visual review for unsupported effects.

- Retry a temporarily unavailable supported voice-review projection and retain pending presentation until an actual confirmation offer starts; keep independent spoken approval and visual fallback requirements unchanged.

- Show destination package restore requirements in App import preview, including App-owned validation requirements, before creating any destination resources.

- Prepare portable App package artifacts locally for operator review with `integral portable-package-review`, preserving destination package admission and restore validation.

- Add an explicit App export option for available data and report records omitted because required links or files are missing.

- Seed first-run admin credentials for a new managed installation with an explicit `integral up --admin-env` file.

- Show each Track’s own materialized fields when sibling Tracks share a schema template. Mark previews incomplete when a declared type has yet to be materialized.
- Guide chat to the App’s declared read queries after a generic record read is refused, and retain pagination details when compacting resource suggestions.
- Consolidate declarative, operator-controlled connector installation, scope,
  health, lifecycle and settings contracts; preserve existing credentials,
  grants, bindings and sync cursors. Web Chat supports published profiles,
  private testing and configured visitor/API surfaces with existing service
  identities and authorization fences.
- Align saved model-role assignments with the resident harness and categorize
  supported custom realtime model IDs. Reduce repeated or truncated native
  browser speech, preserve accepted work during call interruptions, and use
  a familiar first-name greeting where available.
- Introduce the separate GPT Live browser adapter for the documented
  `gpt-live-1` and `gpt-live-1.1` model IDs. Keep explicit provider/protocol
  selection and no fallback; retain the existing Realtime path. Live is
  selectable for qualification, not a claim of release-qualified browser
  playback, interruption, durable review or call teardown.
- Route eligible member WhatsApp calls through the same Core voice transport
  boundary as native voice using the configured Realtime model. The connector
  owns verified handset/line admission, the media peer and call-control
  lifecycle; Core owns provider/model selection and audio-event translation.
  Public calls, when enabled for a published public profile, are strictly
  tool-free and separately grant-bound. Core and jvvoice passed a joint API
  check with simulated LiveKit. Real handsets, provider event lifecycle,
  public-caller product acceptance and durable multi-worker coordination still
  need qualification. GPT Live handset calls are refused rather than falling
  back; telephone approvals remain fail-closed through the existing text path.
- Share one exact approval policy and explicit coverage inventory across
  browser chat and voice. While an eligible voice call is active, present
  supported bounded proposals conversationally, independently verify exact
  decisions against their current proposal and revision, and read back
  independently verified results. Support recurring routine creation and
  qualifying scalar and bounded batch effects. Ordinary, domain and access
  effects without a qualified exact spoken projection retain the existing
  review path; this is not yet universal verbal confirmation and does not
  silently expand Auto or Custom permissions.
- Bound native conversation working-memory recall to encrypted, source-linked
  and reauthorized historical pointers; use the resident's authorized
  retrieval on a miss. Current record facts still require fresh reads.
- Correct schema previews for shared Track templates by selecting the admitted
  Track's materialized EntryTypes before applying the preview budget; preserve
  explicit incompleteness and existing scope checks. Retain authorized
  declared-query candidates and recovery guidance when generic lookup is
  insufficient, without adding new grants.
- Retire the withdrawn November 17 frontend advisory exception. Normal
  dependency audits remain mandatory and fail closed on new unreviewed
  high/critical findings.

- Preserve deliberate review for permanent deletion, with a voice confirmation path for a single eligible leaf Entry. Prefer direct scoped record resolution over unrelated dashboard lookups; suppress speculative audio prefixes before a tool handoff.
- Reconcile active filtered Track views on committed Entry changes; use authorized scope-only deletion refresh hints (live and catch-up), without exposing deleted record data. Start the independent event worker with the default local Docker stack.

- Give Custom permissions an explicit Home and dashboard selection for eligible owned private Apps, with exact proposal and revision checks. Existing list-only grants do not silently expand. Independently confirm bounded record descriptions, Home labels and dashboard metadata edits in voice; retain review for complex effects without an App grant.
- Reuse a completed, task-specific navigation acknowledgment rather than voicing it twice; speak the verified route outcome without recap. Use semantic turn detection in the native OpenAI realtime session to reduce interruptions on natural pauses while retaining barge-in.

- Stabilize live voice navigation acknowledgments across route transitions and concurrent result observers, retaining authorization and stale-route checks. Preserve the full qualified destination request when delegating named navigation.

- Honor Auto and Custom permissions for schema-declared simple scalar edits (including text registrations), preserving canonical validation, revision fences and review for unsupported effects.

- Restore voice confirmation for bounded multi-paragraph and bullet-list task descriptions, independent of unrelated UI focus; speak directly to the signed-in person.

- Add bounded encrypted, source-linked native conversation working memory.
  Voice can recall verified dated caller statements without a resident turn;
  ambiguous or stale recall falls back to the resident’s scoped memory tool
  and fresh authorized retrieval. No new physical PostgreSQL indexes.

- Local Docker setup provisions the reviewed PostgreSQL index catalog in a
  separate one-time maintenance container before serving. The API and native
  launcher disable automatic index creation, verify the catalog and use
  restricted serving credentials. Existing databases without a catalog
  require a reviewed upgrade.

- Native chat and browser voice share a per-workspace **Permissions** control.
  **Ask for approval** reviews each change by default. **Approve for me**
  covers simple record edits in owned private lists, **Custom** remembers
  selected lists across mode changes, and **Full access** covers record
  creates and edits across apps the caller can edit.
- The call uses the configured realtime voice for acknowledgments, workspace
  lookup results and eligible reviews. Callers can answer yes or no, request
  the details again or correct a supported field before deciding. A new private
  record and a one-time reminder to the current chat can be reviewed together.
  Chat keeps the review details and the saved outcome.
- Mute, end call and composer actions share one row in narrow chat. Dictation
  returns when the call ends. The attachment hint stays inside the composer
  on hover and keyboard focus. In-call controls retain their pill shape at
  constrained widths; a quiet local ringback sounds during setup only.
- A call started in full-page native chat stays active in the sidebar when
  navigating inside its workspace. Explicit conversation departure offers
  a confirmation; accepted work continues after hang-up. Document departure
  uses the browser-native warning and best-effort media/transport cleanup.
- Voice no longer treats arbitrary pre-tool speech as a task recap, or cancels
  an undecided caller tool response when a completed result interrupts speech.
  Every actionable voice request, including quick reads and direct navigation,
  is gated on one brief spoken intent before execution. Spoken intent keeps
  the assistant and caller viewpoints distinct without rewriting the resident
  request or changing third-party ownership and quoted titles.
  Substantive work uses a distinct action tool and a recap synthesized from
  the original request if the model omits its cue; explicit plan follow-through
  keeps the saved plan but avoids a redundant pending spoken replay.
  App-owned reload uses the Integral leave dialog; explicit spoken hang-up
  has bounded acknowledgment and teardown recovery.

- Live calls give results and review status aloud while chat remains available for optional written answers, file uploads and approvals. Voice can read more of a saved answer on request.

- Live voice can queue a related lookup during active work and pick up a separate question after completion. The caller receives clearer feedback when another call is open.

- Stream ordinary native chat replies as their model produces answer text. Platform administrators can enable whole-answer protection in AI Models. Local workers and event readers wake as chat work arrives.
- Callers can ask the workspace voice assistant to post a directory in their current chat. It rechecks access, writes the ordered names, and speaks a brief confirmation.
- Browser voice presents directory names conversationally in their original order without reading tool headings aloud. Ordinary replies share the same brief spoken style.
- Browser voice can open a named App or a numbered choice from its last spoken directory through the resident’s authorized navigation tool.
- Voice can answer which workspace a call belongs to from its authorized binding, and read back a saved chat note. Named-workspace calls retain their opening greeting.

- Capture the initial Track IDs created by a package install on its first App definition. Existing installations retain their original history.
- Bind a bundled schedule to its dedicated conversation on first eligible dispatch, so installing an App does not open a blank chat.
- Let trusted Apps restrict Entry edits and attachment writes by declared record state. The Entry editor shows the effective restriction and downloads remain available under normal read permissions.

- Refresh affected track views and totals after committed Entry changes.
- Apply the shared outbound URL policy and DNS pinning to JV Connect requests.
- Order published profile service membership creation with workspace
  authorization mutations.

- Keep completed native voice results available for the next spoken task
  and reconcile a finished worker before refusing a follow-through request.
  Avoid repeating history summarization within the same admitted native run.

- Voice can revise a pending record’s title or date by its schema-defined
  field name and recover one pending revision for the same selected target.
  Optional empty rich-text fields no longer prevent simple spoken creation.
  Live calls can discover new approval outcomes for older turns in the same chat.

- Register reviewed native OpenAI Sol Responses and streaming capabilities through the pinned SDK so function tool calls retain their exact arguments and selected model identity.

- Confirm agent-requested voice navigation from the originating browser, preserve drafts and handle thread deep links. Retain scoped terminal decision correlation for rapid card actions and distinguish application errors. Add independently confirmed scalar record creation with schema/value checks, date correction and saved-value readback.

- Route live voice App and Track requests through native browser navigation; observe durable review outcomes across chat and voice. Reduce repeated typed-message acknowledgments and offer concise review prompts for supported record edits.

- End a live voice call by explicitly asking to hang up; release the browser and provider connection after a short, bounded farewell without cancelling admitted work. Present structured record details as natural speech while preserving exact requested values and verbatim review readbacks.

- Give verified task results priority over ordinary voice small talk: stop stale synthesis and discard its buffered speech, keeping caller speech, review and other committed readouts protected.

- Speak a concise task plan before substantial delegated work, offer bounded verified progress at quiet pauses, and suppress unsolicited repeated replies after a lookup. Report temporary microphone interruption and resume capture without closing the call; distinguish the connection time limit from normal task completion.

- Keep a live voice call connected when expanding chat from the sidebar or moving full-page chat back to the sidebar. The microphone keeps its mute setting across both transitions.

- Live voice sends filtered questions and multi-step App tasks to the same resident as typed chat. Ask which workspace you are in, save a note to the current conversation, or hear a saved reply. Accepted work can announce when it needs review.

- Add call-local spoken navigation, numbered App, Track and record selection, and revalidated focus for native voice requests. Add voice entry to the Home composer and explicit cancellation of accepted native work. Calls remain bound to their original workspace and profile. Add independent, one-use spoken confirmation for supported reversible record edits, using the configured Speech to Text adapter and the existing staged decision service.

- App and Track imports can restore configuration alone from a full export. Select **Include records and attachments** in the import preview to copy the data as well.

- Every published agent profile receives a persistent, addressable workspace user. Service identities start as guests and participate in scoped sharing and mentions. Existing publications can be adopted without publishing pending drafts.

- Platform administrators can edit six installation-wide native chat limits in AI Models. The host sets the maximums, and individual model profiles can impose tighter limits.

- Browser voice calls through `integral web` preserve the caller's origin during the WebSocket handshake. The production build serves its microphone processor as a same-origin asset.

- Quick Configuration summarizes current model assignments and accepts Google Gemini API keys and registers provider-specific specialist profiles. Images and documents lists compatible saved profiles in the Vision model selector, with image processing preferences below it on the right. Model assignments use the registered catalog. Embedding settings review the selected encoder’s dimensions and workspace consent. Custom encoder IDs can be registered in Providers & Models.

- Live voice now routes quick workspace lookups according to the active assistant profile. Interrupting a spoken reply trims unheard audio from the realtime provider’s conversation, even when generation finished ahead of playback.

- Native chat loads a bounded set of read and write schemas for each workflow and uses Pydantic AI to reveal further tools on demand. Broad procedures send smaller model requests while keeping workspace checks and write review in place.

- Route native chat by the state or actions required, using completed exchanges and verified account context across phrasings. Keep routing format errors within Pydantic’s bounded output correction, preserve physical model usage, and send fewer unrelated skill descriptions. Check execution authority at public delivery while buffered candidate text stays private.

- Re-enable Web Chat after Disable when the host approves the current installation generation. Previously issued visitor links stay revoked. Removable connector rows now have a named, confirmed removal action.

- Installed connector rows expose per-installation lifecycle switches where supported. Web Chat Configure groups public transport settings beneath the published agent profile and private test. Approved hosts can supply a copyable server API endpoint, an exact-site popup launcher and a full-page visitor URL.

- Preserve Firefox's browser-generated Origin on full-page Web Chat POSTs while keeping requests scoped to the visitor origin.

- Add an explicit, confirmed New chat control to the ready full-page visitor Web Chat. It uses the existing server-owned session rotation and keeps unresolved message retries attached to their original conversation.

- Connector packages declare Workspace, Personal Workspace, or both. Add records the chosen scope before authorization and preserves the installation through OAuth.
- Admit operator-controlled declarative connector folders through Rescan. The project scaffold includes `integral-connectors/`, and the managed launcher discovers the sibling folder beside the configured App path.
- Add an offline, repeatable catalog migration and rollback that preserve Connector IDs, credentials, bindings, and cursors.
- Prepare WhatsApp credentials and manage workspace grants through the managed-channel lifecycle. Saving credentials leaves the grant disabled, and enabling or removing one grant preserves other workspaces’ access.

- Authorize Gmail and QuickBooks workspace installs from the connector package panel, preserving the installation, Track binding and sync cursor on reauthorization. Enable checks the provider after consent.

- Register management-only Web Chat in the managed-channel registry at startup, and refuse that API when no registry is installed.
- Add confirmed New chat and reload recovery to the temporary website embed using a fresh approved iframe document. Closing the launcher retains its current mounted conversation.
- Add an offline, reversible credential migration for legacy connector rows. Store package secret fields encrypted regardless of their names.
- Ship the connector schema and first-party integrations in the Core wheel. Core wires built-in adapters through fixed imports at startup.
- Run package MCP health and tool calls through the shared client, including OAuth credentials and supported stdio configuration.

- Drop the cached conversation after a chat turn releases its admission, so a queued follow-up can start instead of seeing a stale busy thread.

- Save provider and supported default model roles from Quick Setup using the same settings as Models and Providers, preserving explicit voice and embedding choices. Group Providers & Models and Model Assignments under a collapsible Advanced Configuration section.

- Polish the in-app voice controls and request one greeting per call. Voice-first calls attach to a saved conversation once ready; delegated work uses that same conversation.

- Align Settings page layouts, open agent profiles in dialogs, and move workspace chat visibility to each eligible profile. Fix a missed initial Approvals read and keep internal conversation-title jobs out of the active work list.

- Reconcile personal WhatsApp text chat with native threads and approvals; require an account-issued one-time code for new phone pairing. Add an opt-in server connection-profile execution boundary for local host pilots, with current authorization and scoped sessions. Public provisioning remains unavailable. The later opt-in WhatsApp calling adapter and its remaining qualification limits are described above. Authenticated in-app realtime voice remains a separate opt-in pilot.

- Give each Track its own entry count in the Home snapshot when hidden per-record Tracks are present.
- Show "5 of 12 entries" in the Track header when the open view or filter shows part of the Track, so it agrees with the entry count on the App and Track lists.
- Let editors change dates from app-designed record views: the calendar opens and the change is written with Save, against the record revision on screen. The calendar also opens above a field when there is no room below it.
- Show member email addresses again on Workspace Members. The admin-only members list now returns each active account's email; the shared public user view still omits it. A blank or invalid stored address leaves only that row without one.
- With a type or tag filter chosen, the Track header says how many entries are shown beside the whole Track count. A date saved from an app-designed view stays with the record it began on, leaves other dates free to refresh, and offers a read-only retry if the record cannot be read back. Date offsets use the record revision the save is checked against. The view ignores save results older than the displayed record and shows unavailable live values as unknown, including while a date draft is open.
- Move domain form workflows, document UI, template selection and legacy App aliases to explicit host contracts; Core renders declared groups, review and acknowledgment steps without inferring business policy from field names. Host migration/readiness and paired artifact qualification are required before adoption.
- Require declared create-action argument names and import eligibility; remove implicit record-copy and identifier-preview behavior from Core forms. Enforce an app-neutral runtime and SDK architecture gate without named-App exceptions.

- Bind optional create-only public links to one server-validated entry type; scope changes require a new token, while unconfigured legacy shares retain their behavior.

- Render anonymous create forms with neutral grouped editable fields and visible prompts, while retaining existing assigned-form behavior and sensitive-field exclusions.
- Allow per-form plain-text confirmation copy and optional hiding of the repeat-response button without implying duplicate prevention.
- Report unavailable retrieval explicitly instead of treating failed search as empty evidence; retain scoped degraded retrieval and separately verified direct-record recovery.

- Require exact destination-admitted packages and fresh App destinations for portable restores; leave shared package files and catalog rows unchanged.
- Fail closed for protected App restores pending an App-owned validation contract. Preserve the original v1 export wire shape and redact secret settings in v2.
- Preserve App tags, Track/View presentation and shared-template snapshots; report record loss explicitly and account only for retained attachments, with thumbnail/runtime cleanup on failure.
- Export shared-template entry types from their per-Track materializations, preserving shell-bound records without duplicate schema keys.
- Return the normal permission denial when a member-provisioning recipient is disabled between identity and profile reads; keep unavailable active profiles fail-closed.

## 0.1.1rc66 — 2026-11-18

- Bind reviewed native storage plans to the PostgreSQL cluster and database so Windows can apply the same approved plan after its private listener changes ports. Reject a different database before creating serving credentials.

## 0.1.1rc65 — 2026-11-17

- Plan exact-Track entry reads and grouped charts without discovering unrelated Track inventories, retaining current canonical workspace and per-Entry admission.
- Discover only Apps in the requested workspace for scoped App listings; avoid loading Track inventories and keep current access checks, ordering and pagination.
- Count plain dashboard records through the admitted count executor without selecting, sorting or hydrating a display row; retain the canonical executor for filtered sources.
- Discover only the selected App/Track candidates for exact activity summaries and dashboard Track breakdowns, preserving listable parent metadata, independently shared records and current admission.
- Choose built-in Track icons when creating or editing a Track, with a dot fallback in navigation, lists and headings. Preserve existing package icons until explicitly changed.
- Show Home by default for existing and new Apps, preserve explicit opt-out and authorization, and move the former “Start here” Track shortcut into Home without changing saved data. Preserve section deep links and browser tab-navigation history.
- Reduce duplicate bootstrap and navigation reads, share slow pending reads within the current identity/workspace, and avoid repeated confirmed scope writes. Fetch track-link choices and dashboard editor metadata on demand.
- Render readable App content while access details load, withholding edits until authority resolves. Keep temporary-outage retries separate, clear content and outward context on explicit denial, and preserve the selected dashboard across default changes.
- Reconcile paginated event catch-up once per bounded burst, reducing repeated dashboard and list reads. Preserve completed pages through partial failures, hidden tabs and credential renewal, and retire pending replay on account/workspace changes.
- Keep App-owned breadcrumbs in their App hierarchy, preserve linked parent-record paths, and provide Previous/Next record navigation within the current authorized list.
- Honor saved Track default-view selections on navigation and reload. Preserve hidden-view choices and keep shared-model Track overrides local, including when missing template views are repaired.
- Discover protected write capabilities under their current review contract, reject unsupported model operations before staging, and validate that default selection identifies the existing saved view without rewriting its layout.
- Keep chat answers focused on the current request, refresh capability evidence on explicit retries, and show a failed approval once with expandable error detail.

## 0.1.1rc64 — 2026-11-16

- Require current canonical-workspace access for full and revision-aware transcript reads, including unstamped rows and final admission before release; retain conversations through revocation and restored membership without rewriting their location.

- Preserve the previous saved signature until replacement storage and graph writes succeed; serialize replacements and retire old files only from committed cleanup facts.

- Relay committed chat-message invalidations to every authorized local API session, preserving current identity/workspace checks and bounded socket queues.

- Validate every link-preview connection against its exact public DNS addresses, including redirects, without changing the process-wide resolver.

- Serialize PostgreSQL account creation and complete admin/profile/workspace bootstrap atomically across serving processes; refuse ambiguous identities without merging or deleting data.
- Recover missed App and Track changes from the permission-filtered selected-workspace feed.
- Withhold explicitly denied events without disconnecting healthy subscribers; retain fail-closed disconnects for unavailable authorization and backpressure.
- Match descending event-history filters to the existing managed ordering indexes, retaining bounded keyset pagination.
- Restore native turn input from current primary thread/message facts across serving processes, preserving scope and accepted-input fingerprint checks.

## 0.1.1rc63 — 2026-11-15

- Centralize relation-picker label configuration in the permission-checked cross-App resolver.
- Require meaningful App and Track descriptions during package provisioning and scaffolding.
- Restore advertised action-bar and editable-table widget registration in packaged and cold-start workspaces.
- Recover workspace views across navigation, remounts and native session renewal without discarding drafts or attachments.
- Add explicit, reviewed offline native storage adoption with restricted serving credentials and interrupted-operation retry.
- Restore governed inline Entry editing, including Assignee changes, with explicit save/cancel and stale-record protection.
- Permit compatible populated App upgrades whose tracks are declared through templates, preserving existing records and customized views.
- Make documentation accuracy, migration guidance and platform qualification explicit release gates.

- Preserve approved designs and uploaded source context through scaffolding and reviewed document filing.
- Save original attachments with their project records and bound long attachment names inside chat bubbles.
- Default to preferred heavy models for operational work; reserve light models for the light role and show warnings only when relevant.
- Preserve signed Anthropic thinking across tool round-trips and restored conversations.
- Keep fresh provider setup free of warnings about an unconfigured model.
- Require patched SoupSieve selector parsing, OpenTelemetry API, and Python 3.11.5 or later.

## 0.1.1rc62 — 2026-11-12

- Prepare the next Integral Core release candidate.

## 0.1.1rc61 — 2026-11-11

- Start desktop workspaces without warming or downloading the optional search model. Load it when a search or indexing operation needs it.
- Report database and workspace startup stages, and keep readiness checks within the local API request budget.

## 0.1.1rc60 — 2026-11-11

- Keep App Home widgets evenly sized on wide layouts and stack them on narrow layouts.
- Wait for text extraction when a file is uploaded and immediately sent in chat.
- Link answers that use an Entry attachment directly to the source file.
- Match the browser favicon to Integral’s selected theme.

## 0.1.1rc58 — 2026-11-10

- Reduce redundant protected reads for eligible shared Entry creates.
- Improve Entry Detail type resolution and date display in table views.
- Share library validation across overlapping view requests and batch tag lookups on Entry pages.
- Fall back to portable title pagination when native title sorting is unavailable.
- Pin the published jvspatial 0.2.9 release.

## 0.1.1rc57 — 2026-11-09

- Reduce repeated authorization work in Track Detail and recheck current Track and collaborator-directory access before returning the response.

## 0.1.1rc56 — 2026-11-09

- Reduce Entry write contention and add opt-in shared admission for eligible standalone Track creates.
- Pin jvspatial 0.2.8 for opt-in exact counts on a configured Track. Preserve live authorization and native fallback.

## 0.1.1rc55 — 2026-11-08

- Add opt-in timing for PostgreSQL Entry write locks.
- Reduce work performed during Entry create and delete admission.

## 0.1.1rc54 — 2026-11-08

- Shorten PostgreSQL write admission by reusing verified authorization and indexing configuration reads.
- Pin jvspatial 0.2.7 to reduce exact count query cost while retaining graph binding checks.

## 0.1.1rc53 — 2026-11-08

- Count Track records without loading a page and keep native counts available when concurrent writes take a Track above 500,000 records.
- Acquire the PostgreSQL search index barrier without rewriting its unchanged epoch.

## 0.1.1rc52 — 2026-11-08

- Show Track Detail records and cursor pagination while the exact total loads separately.
- Restore inline entry type additions and repair scheduled CI coverage.

## 0.1.1rc51 — 2026-11-08

- Speed up exact counts on large Tracks and use indexed PostgreSQL title pagination where supported. Preserve exclusions, direct grants and access revocation.
- Pin jvspatial 0.2.6 for PostgreSQL title ordering.

## 0.1.1rc50 — 2026-11-07

- Let local desktop owners save providers and model profiles, set routing and context limits, and select a model for a conversation. These actions still require the existing authentication and ownership checks.

## 0.1.1rc49 — 2026-11-07

- Reduce repeated permission admission and database work for exact totals and paginated record lists. Preserve current exclusions, direct grants, and revocation checks.
- Allow independent record metadata edits to proceed concurrently. Stale revisions still require a fresh edit or approval.
- Keep complete Track schemas available during linked-record requests and explain when repeated schema reads prevent the assistant from finishing.
- Pin jvspatial 0.2.5 for native PostgreSQL query support and transaction locks.

## 0.1.1rc45 — 2026-11-05

- Supply direct dashboard destinations in authorized read and change responses, so native and external clients can open the named board independently of remembered App tabs.

## 0.1.1rc44 — 2026-11-05

- Keep the approved build’s verifier available after a successful apply, so completion can perform its required permission-checked readback without rediscovering the scaffold procedure.
- Repair saved resource links that place a canonical Entry, Track or App ID under the wrong local Core collection; destination access remains checked by the resource API.

## 0.1.1rc43 — 2026-11-05

- Keep oversized Agent and Home chat drafts available for editing, explain the 8,000-character message limit before submission, and apply the same limit after dictation and deferred submission.

## 0.1.1rc42 — 2026-11-04

- Add purpose-bound mailbox proofs and recoverable activation delivery. Apps can protect public submissions with expiring capabilities bound to their workspace, form and record.
- Preserve trusted App query boundaries through canonical counts and pagination, and retain direct record grants when a parent Track is unreadable.
- Repair restored resource citations against the deployment URL, reduce resident model preparation overhead and qualify PostgreSQL reads with custom plans by default.

## 0.1.1rc41 — 2026-11-02

- Bound governed reads, catalogue coherence, and request database telemetry so equivalent queries share one execution path.
- Index App and Track metadata incrementally and cut repeated agent discovery rounds.
- Store each checkpoint message once per execution scope, cap new-message inserts, and load only the latest snapshot row.
- Pin jvspatial 0.2.4 so PostgreSQL transaction reads, counts, and projections stay on the held connection and walker setup is cheaper.

## 0.1.1rc40 — 2026-10-30

- Restore keyword, semantic and hybrid search results for signed-in users who can read records in active installed Apps. Keep live workspace/record permissions and declared App-query boundaries for machine callers and the resident harness.
- Apply selected App and Track scope before retrieval ranking, preserve restricted-read coverage metadata through result hydration, and avoid misleading empty states and counts.
- Queue welcome guidance through the shared system notification bar so stacked notices do not overlap the sidebar or clip their content; clear the notice at sign-out.
- Require joserfc 1.7.6 or newer and update the frozen lock to address the release dependency audit findings.

## 0.1.1rc39 — 2026-10-30

- Add governed workspace email with scoped providers, durable delivery and current recipient authorization.
- Clear dialogs and pending confirmations when sessions expire or users sign out, including immediate sign-in with the same account.
- Repair App deletion with nested comments and pin jvspatial 0.2.3 for bounded non-cascading graph deletion.
- Improve approval prose, scheduled-task navigation and recovery, attachment handling, and resident-harness preparation while preserving live authorization and staged writes.

## 0.1.1rc36 — 2026-10-27

- Review per-record App command inputs in a single approval while preserving scoped authorization and durable partial-failure recovery.
- Improve record form validation, number editing and display, embedded-view themes, and conditional App actions. Keep host-record refreshes serial, visibility-aware, and scoped to the current record and workspace.
- Distinguish scheduled live reports from fixed-text reminders, report a current count before proposing bounded follow-ups, and discover scheduling alongside one-time reads. Release leased routine chat slots after settlement so later updates run and appear in the open chat.
- Show compact, wrapping invitation headings with a clear email-verification step instead of truncated titles.
- Fix owned App deletion with anchored collections and populated shared Tracks: avoid deleting anchored siblings twice, and retain shared records without granting destructive authority over them. Clarify App versus dashboard deletion in resident skills, and leave an open App page after its agent-approved deletion completes.

## 0.1.1rc35 — 2026-10-26

- Keep concurrent sign-ins and background activity from rejecting valid credentials when only the activity timestamp changed; retain current account, credential and refresh-token guards.
- Authorize entry update/delete staging before loading private preview details; execution still rechecks current authority.
- Initialize native model-library metadata off the event loop before accepting traffic, avoid duplicate Core skill parsing, and separate local preparation spans from model/provider latency diagnostics.
- Require explicit App public-page directories in development/preview and keep the dev-page plugin out of production builds.

## 0.1.1rc34 — 2026-10-25

- Bound resident task procedures and tool-result history while protecting current work, pending writes and governed App-read discovery.
- Let the Light routing pass nominate a freshly authorized workflow for Heavy execution, reducing repeated discovery calls without changing model settings or tool authority.
- Add bounded App record pages and streaming explicit counts, with rooted schema selection, live authorization and per-window containment/block-query reuse.
- Improve scoped read guidance, source links and recoverable query errors for App developers and the resident harness.
- Check incoming contributor attribution across complete history and make hydration regression checks independent of test import order.

## 0.1.1rc33 — 2026-10-25

- Strengthen semantic and hybrid search with independent lexical indexing, bounded candidate ranking, integrity manifests, repair and reuse of verified unchanged vectors.
- Build embedding model changes in a separate space before verified activation; keep serving/building progress visible and support revision-bound cancellation. Previous-provider use requires explicit continuation consent.
- Give focused resident lookups direct access to the governed query surface, bound automatic Light routing and reuse guarded custom-provider connections within a turn.
- Reduce Feed/Track page hydration and redundant type lookups; preserve ranked search results through authorized list APIs and avoid retry storms after rate limiting.
- Index canonical attachment metadata, native document text and source-bound image descriptions/visible text from configured multimodal models, without OCR. Add image-processing controls and file-specific search selectors while preserving live access, scan state and source identity.
- Streamline local verification and parallelize contract/PostgreSQL qualification with isolated worker databases, bounded pools and retained reports. Preserve all qualification lanes and cross-process exactly-once checks.

See [search rollout and recovery](docs/ops/DEPLOY.md#search-rollout-and-recovery)
before upgrading an existing index. Scanned document pages, audio/video content,
qualified rollback/retention and production relevance/capacity targets remain
outside this release's completed qualification. Publication and deployment are
separate from this version declaration.

## 0.1.1rc32 — 2026-10-24

- Bound resident-harness context and model-call history, improve turn compaction and refresh the qualified Pydantic AI runtime.
- Renew active sessions consistently across hosted and desktop deployments, and show the installed Integral Core version in Settings → About.
- Expose permission-scoped App passage search through the SDK while preserving caller visibility and workspace boundaries.
- Make timeout and PostgreSQL dispatch-lease regression checks deterministic under release-test load.

## 0.1.1rc31 — 2026-10-23

- Simplify provider setup and chat model controls, improve model settings feedback, and make lengthy messages and usage details easier to read.
- Improve model routing, clarify tool activity, and preserve the responsive layout across chat sizes.

## 0.1.1rc30 — 2026-10-22

- Consolidate App discovery, installation review and full package details in Manage Apps; retire the duplicate Operational Models Settings and catalog screens.
- Keep attachment mosaics consistent between feeds and detail views, with full-image navigation and five outline reactions available on hover, tap or keyboard activation.
- Reconcile comments and mention notifications across delayed requests and live events, preserving recipient, workspace and read-authority checks.
- Expose pending App designs with guarded recovery/discard, preserve nested pasted lists and accept harmless numbered labels in moderation.
- Align local display-name readback and Home AI setup state with saved profile and credential settings, and update the vulnerable PDF dependency.
- Retain parallel CI lanes while keeping source qualification tied to the exact release revision.

- Allow hosted package view frames from the configured public SPA URL as well as the OAuth frontend origin; normalize configured origins and reject malformed CSP sources without disrupting valid parents.

## 0.1.1rc29 — 2026-10-21

- Personalize chat with the signed-in profile name throughout conversations and welcome new users with a brief explanation that Integral can build Apps and set up their workspace as they chat.
- Center the workspace setup acknowledgement and make inline message, tool and approval errors expandable, preserving the full API error when reopening a chat.

- Restore external App handler namespaces when replaying compiled references after extraction or restart.

- Update vulnerable backend/frontend dependencies; replace FastEmbed's incompatible Pillow cap with pinned text-only ONNX inference, retain MiniLM semantics and isolate new artifact profiles during backfill.

- Guide unconfigured chat to Settings → AI Models with a friendly setup notice and an in-app link, including after reopening a saved conversation; offer the same help for a model connection that needs attention.

- Let the agent open permitted Apps, collections, records and saved views in the current tab through `integral_open_view`, preserving chat and suppressing navigation from history, background or interrupted turns.

- End completed write approvals, denials and cancellations with the host review receipt; reserve agent continuation for answered questions, approved designs and unpublished profile revisions that need further work.
- Expose registered App tool discovery and invocation together in record and attachment skills, distinguish registered tool keys from declared queries, and encode binary checkpoint data safely in session exports.

- Refresh chat approvals at committed staging results, reply start and turn completion; retain refresh signals arriving during an active status check so new cards do not wait for idle polling.
- Use contrasting toast surfaces in both themes, vertically centre messages and controls, and allow up to three message lines with status-coloured left borders.

- Preserve approval and other server continuations through native image-input preparation; keep internal host receipts out of chat bubbles after reload and carry exact receipt IDs into scoped readback.

- Add native image understanding from persisted chat uploads, with live image-access and content checks before every model attempt, durable reload/follow-up support, and clear image-format/model errors.

- Close verified setup workflows with a brief result and current resource links; clear applied design state and avoid repeated summaries of unchanged history consuming the response allowance.

- Highlight short chat invitations to confirm or reply; show stopped requests as neutral status notes in live chat and saved history.

- Describe live chat activity in one short line, including reading, search checks and answer preparation; keep retry and cancellation notices current.
- Reuse repeated parent-App checks during Track discovery while retaining fresh canonical admission; route installed-App record questions through their registered read tools or declared queries.
- Bound silent model streams and enforce their full request deadline, preserving uncertain usage and effect receipts during interruption.

## 0.1.1rc28 — 2026-10-20

- Keep current-origin and recognized placeholder record citations inside the active installation and tab; preserve external website links.

- Let App owners edit their installed Apps and current Tracks through the same permission and approval contracts; retain separate package publication authority.
- Add durable, itemized collection updates with current-permission/revision checks, partial-result receipts and interrupted-work reconciliation; reduce repeated Track-list permission scans.
- Add declarative Track/EntryType search policies, durable passage indexing and rebuild/status capabilities. Use local versioned FastEmbed/pgvector embeddings, hybrid retrieval, current-source/permission checks, bounded cited context and recoverable keyword fallback.

## 0.1.1rc27 — 2026-10-20

- Preserve common clipboard formatting as editable Markdown, including nested lists and document inline styles; retain visual-editor limitations explicitly in release qualification. Validate cancellation targets through the typed API contract.

- Read back the current typed App design before building, preserve entry-type identities and fields, validate View configurations before approval, and adapt equivalent board/sort shorthand without relaxing persisted validation. Keep failed-step details readable and typed record links local.

- Give chat failures and recovery everyday wording; bind active skills to their declared workflow tools, expose validated Home starters, and keep approval replies brief while preserving authorization and source checks.

- Polish tag chips across filters, records and editors; remove the redundant Tags prefix and keep entry-tag filters inside Filters instead of the Track header.

- Delay full conversation-title previews until 700 ms of sustained hover/focus, and cancel pending previews during navigation and dismissal.
- Resolve durable chat cancellation from the stored WorkItem key rather than an Object query that incorrectly targets a nested ID.

- Acknowledge chat cancellation only after backend release, retain retryable failures, and fence retries to the observed turn.
- Apply live tag additions through durable approved command batches, preserve existing tags and colors, and explain invalid or duplicate names.
- Keep pasted chat drafts editable, reopen tag selection consistently, and render feed action menus outside clipping containers.
- Remove unused Kanban field options with record/default checks and consistent updates to affected boards; expose authorized library model deletion from the model picker.
- Show readable App/Entry change reviews, retire all Enhance actions and their recommendation service/tool, keep tag filters compact, and filter the global feed by Track-qualified tag identity before pagination.

## 0.1.1rc26 — 2026-10-19

- Validate same-App seed relations during installation using the current human installer authority. Keep incomplete Apps private, respect live access denials, and preserve required-hook rollback.

## 0.1.1rc25 — 2026-10-19

- Require aiohttp 3.14.4 or newer and qualify the 3.14.5 patch release to remediate transport dependency advisories blocking publication.

- Recover Home authoring turns and retain tool outcomes without replaying completed effects (#158).
- Finish stalled native harness turns within request, tool and token budgets, with grounded completion and truthful scaffold outcomes (#158).
- Brand the session renewal dialog and preserve the workspace behind a translucent blur. Increase default access lifetime to 60 minutes and silent renewal activity eligibility to 15 minutes; expose session timing as deployment configuration (#158).

## 0.1.1rc24 — 2026-10-19

- Renew expired sessions in place, preserving the open page and drafts, with same-account password reauthentication when refresh is rejected. Keep temporary outages retryable and do not automatically resubmit interrupted actions or chat turns (#156).
- Preserve CORS headers on authentication rejections so cross-origin clients can handle session expiry correctly (#155).

## 0.1.1rc22 — release candidate

- Extend the finite API deadline to 120 seconds and explain uncertain write outcomes without offering an automatic retry (#150).
- Continue new interactive chat turns after terminal recovery conflicts without replaying old tool effects or clearing pending approvals (#151).

## 0.1.1rc21 — release candidate

- Add a standalone desktop launcher with a managed local Core runtime and a shortcut to BYOK model settings. Installer signing and platform release qualification remain separate distribution gates.
- Preserve workspace App rows during failed background refreshes and distinguish loading from an empty directory.
- Publish workspace scope before dependent requests, display governed tool summaries and refresh partial batch results.
- Show provider credential validation messages in model settings.

## 0.1.1rc20 — release candidate

- Allows owning App mutation facades to maintain readonly computed relations while retaining direct-edit and target-read restrictions.

- Incorporates PR #145 and the reviewed PR #144 integration: transactional audit delivery, Agent/UI recovery, access-policy and generic extension fixes.
- Consolidates maintained documentation and retires chronological review reports; preserves outstanding hardening work in a current backlog.
- Fresh-wheel Business qualification is recorded in `docs/ops/RELEASE_QUALIFICATION.md`.

## 0.1.1rc19 — 2026-10-16

- Preserve JSON array order and primitive types when saving entry edits, while
  normalizing representations only for fields with a known non-JSON type.
  Optional select fields can be cleared with None; required and read-only
  fields retain their restrictions.
- Require signed service authentication on MCP paths, including nested URLs;
  only the exact system uplink routes retain their signature exemptions.

- New Apps and Tracks default to Private, including catalog, anchored and scratch Tracks. App visibility offers Private, Workspace and Public; App Inherit is removed and rejected by the API. Explicit authorized sharing remains available; saved access settings are preserved. Agent creation schemas now use the canonical Workspace spelling.

- Retry recoverable model failures up to three total attempts with inline retry
  progress, distinct attempt accounting and fresh admission; never restart a
  complete agent run or replay already delivered output.
- Continue completed conversations safely after uncertain earlier model attempts
  by checking original tool receipts while preserving unknown billing evidence.
- Add native approval claims, atomic effect receipts and recovery for App/Track/
  Entry mutations and identified comments; retain reconciliation for unresolved
  effects and explicit single-process limits for local adapters.
- Bind audit/event history to current workspace authority with bounded keyset
  windows and per-recipient snapshot filtering, and recheck stream release access.

- Background jobs for Apps: `ToolContext.enqueue_job`, `report_progress` and
  `job_status` run an App's own tool as a durable, resumable work item (kind
  `app_tool`) as the person who queued it, with progress and results shown in
  background tasks. App jobs run on their own in-process loop; the supported
  `WORKERS` baseline is unchanged. See `docs/platform/background-app-jobs.md`
  and ADR 014.

- Scheduled tools: a tool may declare `schedule` (cron, optional timezone) and
  Core queues it once per due slot as the App's installing person.

- A generic `region-system/processing-status` region and an optional
  `min_height` for App extension views.

- Compact message debug request context by omitting empty optional session/focus
  fields and identical page-context focus duplicates; retain diagnostic evidence.

- Clarify the chat activity line with Thinking, observable tool activity, and
  distinct finished/stopped/interrupted states; explain expandable usage details.

- Ordinary chat starts with compact public dialogue and no workspace functions;
  the configured model can request operational context within the same turn.
  Approvals, builds and recovery retain the operational harness. Conversation
  replies preserve operational checkpoints and omit automatic title inference.

- Home card accent borders follow the selected Workspace identity color and
  retain the theme fallback when no Workspace color is configured.

### Fixed

- Recheck current workspace membership and privileged-tool authority when App
  jobs are queued and on every execution attempt. Apply canonical work observer
  authorization to App job status so members cannot inspect another member's
  progress, failure details or result references.

- A bundle tool that updates its own App's records now resolves the App in the
  workspace where it is installed, not only in the caller's personal workspace.
- Keep ad-hoc Track relation identity stable through display renames, including
  bounded recovery from retained creation snapshots for legacy Tracks.
- Give passive agent polling and approval actions independent bounded rate
  budgets; retain token preflight in the action budget and retry-after responses.
- Retain failed/skipped approvals as unapplied, label explicit application
  retries, and distinguish an applied write from a failed review refresh.

- Show the actual App and Track collaborator count to invited readers while
  keeping collaborator names and access details restricted to managers.

- Resolve dashboard widgets with bounded parallel reads and independent live
  permission checks, reducing measured local dashboard latency while preserving
  widget results, ordering and error handling.
- Batch scoped bundle entry reads through canonical audience admission, avoiding
  repeated point authorization cascades while retaining current membership,
  exclusions, direct grants and active-App checks.

- Keep Kanban relation labels and unchanged board state stable so mounting a
  board cannot trigger a render loop that stalls route navigation.

- Publish admitted entry fields and revisions before save hooks run, preserving
  nested updates and transaction rollback without false revision conflicts.
- Prevent same-task save hooks from recursively re-entering themselves on the
  same entry, while allowing independent tasks and subsequent saves.

## 0.1.1rc18 — 2026-10-13

- Pin published jvspatial 0.2.2 and remove the transaction compatibility adapter.
  Restore admin inventory and owner labels, invited-user track listing, and
  quiet successful database operations while preserving error logs and metrics.
- Prevent passive approval reconciliation from starting another model run;
  retain explicit-action continuations and single receipts across refresh races.
- Streamline Home and Admin, unify chat composer capabilities and theme styles,
  send Home and Enhance requests immediately, and dismiss the floating welcome
  hint after acknowledgement or a user message.
- Correct search-icon spacing, navigation and profile routing, and remove
  internal IDs from ordinary lists, details, pickers and missing-name fallbacks.
- Default native turns to 1,200,000 tokens with bounded context retrieval.
- Refresh documentation and add PostgreSQL, browser and artifact evidence.

- Let trusted hosts supply temporary commercial entitlement access without
  creating durable grants. Recheck installed package access during execution,
  settings finalization, resume and startup; retain generic read/export access
  when entitlement access is removed.
- Expose read-only effective workspace model-key readiness so host quota notices
  can reflect validated owner BYOK without exposing credentials or updating
  usage telemetry.
- Continue safely after terminal failed or cancelled assistant runs when scoped
  receipts permit it; preserve uncertain provider usage and unresolved-write
  fences. Close provider streams in their owning task during worker interruption.
- Preserve App editor controls when non-admin access responses hide the
  collaborator directory, using the caller's current server-resolved role.
- Store per-user IANA time zones, infer unset zones from the authenticated browser,
  and expose an editable Profile setting. New reminders and relative-date query
  plans inherit the account zone while existing and approved schedules retain
  their saved zone; ambiguous local one-shots require an explicit offset.

## 0.1.1rc17 — 2026-10-12

- Typed relation writers require current target-read authority and canonical
  Entry/Track/App containment. Declared cross-App targets resolve through the
  existing workspace and instance contract, and verified owning App IDs are
  stored on reference edges. Denials preserve the source record and links;
  delegated provenance does not supply independent authorization.
- Establish governed access-control lifecycle checks and preserve authorization
  fences across staged operations.
- Return App and Track nodes to the caller's active graph context after creation
  so subsequent writes remain usable and inside the enclosing transaction.

## 0.1.1rc16 — 2026-10-09

- Integral AI, powered by Pydantic AI, is the sole resident harness and is
  always active after installation. No activation flag or harness selector is
  required. Saved provider choices cannot replace the resident.
- Model setup uses Settings → AI Models. A missing model produces actionable
  setup guidance while Integral AI remains active.
- Model configuration exposes one primary chat model and optional voice input;
  obsolete harness slots and JVAgent compatibility are removed.
- Native discovery returns bounded model overviews and precise capability
  results before loading full definitions. Rejected tool calls retain structured
  refusal codes, and interrupted budget failures preserve completed effects.
- Core requires Python 3.11 or newer. Managed installations isolate their
  settings and enforce authentication, credential encryption and rate limits.
- Core installs as one wheel with ordinary PyPI runtime dependencies. Portable
  resident skills ship with the wheel and use the same instructions as a source
  checkout.
- Managed local startup reports the actual resident identity. A previously
  running installation must be restarted before it can be reused by the desktop
  launcher.
- Business's desktop launcher consumes the public Core startup contract and
  bundles Core without a separate agent runtime.
- Packaged HTML is not cached across upgrades. Business clears its HTTP cache
  before opening the local workspace so a prior interface cannot mask the
  installed resident or reference removed assets.
