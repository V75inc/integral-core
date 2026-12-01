# Your guide to Integral

Want to run Integral on your own computer? Start with `integral up` from a launcher-enabled installation. It opens a private workspace in your browser and handles the local services for you. The [installation guide](../ops/LOCAL_INSTALLATION.md) covers obtaining the package, the source preview and everyday lifecycle commands.


Integral helps you bring information, collaboration, and AI assistance into one working environment. This guide begins with a small useful workflow, then explains how to grow it.

## 1. Find your bearings

Sign in to your installation, or create an account if registration is available. A new account receives a personal workspace. Email verification is surfaced as a reminder rather than blocking login; delivery depends on the installation's email configuration.

The workspace selector tells you where you are working. Your personal workspace is your own starting place. An organizational workspace brings a team together, with membership and resource permissions determining access.

An App groups related work. A Track collects records, and an Entry is one record. Newly generated default table views include the record title when the schema enables it; secondary saved views can choose different columns. The App's Operational Model determines which record types, fields, and views are available. You may also encounter a standalone Track in a workspace.

Breadcrumbs follow the resource you opened: App-owned Tracks appear under
**Apps → App → Track**, while standalone Tracks appear under **Tracks**.
Related collections retain their parent record in the path. Each breadcrumb
opens its named destination, including resources that happen to share a name.

Choose the workspace intentionally before creating or asking the AI to change information. Opening an accessible resource in another workspace may cause the interface to switch scope. Check the selected workspace when moving between teams.

If a resource is unavailable, you may have the wrong workspace, insufficient access, a revoked grant, or an old link. Ask the owner for access rather than assuming the item has been deleted.

## 2. A useful first session

To configure an App, open it and choose **Settings** in its header. The same
dialog holds its App-specific options across Home, Tracks and dashboards.
The options you can view or change depend on your access. Everyday record
forms remain in their Tracks and other work views.

Start with a simple collection you actually need: notes, requests, decisions, or another type your installation supports.

1. Select your workspace.
2. Create or open an App or Track using the available controls.
3. Add a few Entries. Give each one a meaningful title and complete required fields.
4. Open another available view of the same Track.
5. Open an Entry and inspect its fields, comments, relations, and attachments.
6. Ask the resident AI to summarize these records, then open the records it cites.

When creating or editing a Track, choose its **Track icon** from the built-in
symbols, or select **Dot (default)**. The icon appears in Track navigation,
lists and its heading. Templates can supply their own icon; choose Dot to clear
it. An explicit Dot choice survives later template updates. Existing package
icons remain until explicitly changed; missing or unrecognized values display as a dot. Saving an icon uses the same
Track edit permissions and confirmation as other Track details.

A second view is a second perspective on the same information. It is not a second copy to keep synchronized.

For a first AI request, be concrete:

> “In this workspace, summarize the requests in this Track. Link the records you use and identify anything you cannot determine.”

For dependency questions, ask in ordinary language: “What could hold up this launch, and how would a backup supplier help?” Where recorded graph context is configured, the resident follows stored workspace relationships and explains the selected dates, states and evidence. See [workspace graph context](../product/GRAPH_CONTEXT.md) for setup, privacy and limits.

For a change across many records, ask the AI to identify the full set and prepare one itemized review. Large sets may need several reviews. If some changes fail, check which records were updated before retrying; completed changes are retained.

The model and tools available to your installation determine what can be completed. A useful answer should preserve uncertainty rather than supply missing facts by guesswork.

## 3. Workspaces and teams

Personal and organizational workspaces have different membership arrangements. Organization administrators manage the team and its workspace-level creation rights. Joining a workspace does not automatically make you the owner of every resource inside it.

An App, Track, or Entry can have direct collaborators. Access may also be inherited through a parent resource. A cross-workspace share can provide a limited guest path without making the recipient a general participant in unrelated work.

Keep a workspace for a coherent working boundary. Use resource sharing to narrow or extend access within that boundary. Avoid relying on a view filter as a privacy mechanism; a filter changes presentation, while resource permissions control access.

## 4. Apps and Tracks

An App gives a purpose a home. It can bring together Tracks, useful views, actions, skills, and summaries. Its Home presents package-defined information where configured; dashboards provide additional instance-level projections.

If you own an App, you can ask the AI to change its record types and views, including those in an installed App. You still review proposed changes, and shared definitions may need additional permission. This changes your installed copy, not the original library package.

A Track is a collection of Entries. A record type supplies its fields and validation. Some Apps define several Track types; others provide one simple collection. Choose the type that represents the work rather than putting every kind of information into one general-purpose record.

If a library or package is available, inspect its description and requirements before installation. Installation may ask for settings before activation. Pausing an App changes its lifecycle and active capabilities; it should not be treated as deleting all its records. Owners and administrators should review the actual lifecycle controls before uninstalling or upgrading an App.

If you need a structure your installation does not provide, ask the resident to draft a design first. Explain the kinds of records, relationships, views, audience, and operations you need. Review the design before asking for implementation.

### Export and import

Open **Manage Apps** or **Manage Tracks**, then **Import / export**. Select one
or more items and choose **Configuration only** to reuse their structure, or
**Configuration and data** to include records and attached files. Select related
items together so their record links can be restored.

To import, choose the downloaded `.integral.zip` file and select **Preview import**.
Review the names and counts. Leave **Include records and attachments** unchecked for
an empty copy, or check it to bring the data along. This choice appears when the
archive contains records. Confirm with **Import copies** or **Install and import**.
Copies are private and do not replace existing content. Track imports opened inside an App stay inside that App. Sharing,
credentials and activity history are not transferred. Some installed Apps require
their original package's migration tools. See [portability details and limits](../platform/resource-portability.md).
The separate **Import template** action still accepts existing YAML/JSON templates
and template bundles for the library.

## 5. Entries: meaningful records

Use titles people will recognize. The title is useful in lists, relations, links, and AI responses. Complete required fields so the record fits its declared type.

Use the body for explanatory content and typed fields for values you want to validate, filter, relate, or present consistently. A date belongs in an appropriate date field if it should appear in a calendar. A person reference belongs in a member field. A file belongs in a file field or attachment surface.

When editing, check that the save completes. If another person or process changed the record, a revision conflict may require reloading and reconciling your changes. A stale tab is not authority to overwrite newer work.

In App record views that support date editing, choose a date and select **Save**.
Any date offset uses the saved field values from the revision you started
editing. An unavailable live field appears blank, with a notice that its value
is unknown. If the record could not be read back after saving, select
**Refresh entry** to load it again.

When a record is opened from a supported list, **Previous** and **Next** move
through that list's current order and filters. Opening the next page happens
when you navigate; each destination is checked against your current access.
If it cannot be opened, the current record remains visible. Save or cancel an
edit before moving to another record.

Comments let collaborators discuss a record without replacing its content. Reactions and comments require the corresponding access. Editing your own comment and moderating another person's comment are different permissions.

Provenance identifies the source of a record where available: human, agent, connector, or system. Inspect supporting detail when it matters to your decision. Provenance describes origin; it does not guarantee that the content is correct.

## 6. Relations and deeper structure

A relation connects a record to another operational resource. Open its named destination to see the connected information you are allowed to access. An unavailable or restricted destination may still be referenced by a record you can read.

Some models use anchored Tracks. An anchor gives a record a related collection, such as supporting evidence or restricted detail. This relationship stays inside its workspace and follows the model's lifecycle and deletion rules.

Give independently managed information its own records and Tracks. A large JSON field holding dozens of operational items loses the separate identities, permissions, and navigation that make those items useful.

If a shared record would contain information for different audiences, separate the restricted portion into a properly governed resource. Integral does not offer general field-level privacy; hiding a field in a view does not make it secret.

## 7. Views and finding information

Use the views declared by your Track or App. Feeds suit reading and recent activity. Tables suit comparison. Boards suit grouping by a state or other supported field. Calendars suit dated work. Other registered or package-owned views can provide a more specific presentation.

A view may define its own filters, sorting, grouping, and record-type selection. If a record appears missing, clear the applicable filters and check your access. Changing a view does not change the security boundary.

With permission to configure the Track, you can make an existing saved view
its default. Opening the Track without an explicit view then selects that view,
including after a reload. Choosing a default does not rename or redesign it.
Hiding the default promotes another visible view; selecting a hidden view as
default makes it visible. Tracks that share an Operational Model retain their
own saved choices without changing sibling Tracks or the shared definition.
AI-proposed changes still require your review.

Search only uses information you can currently access. On installations with semantic search enabled, you can ask in everyday words and follow the source links to check the answer. New or changed records may take a little time to become searchable. A missing result does not always mean the information is absent.

You can ask the AI whether a list is ready for search. Changing which fields are searched or requesting a rebuild requires permission to manage that list, and AI-proposed changes go through review. Queuing a rebuild does not mean it has finished. An App's declared query can provide a purpose-specific result rather than a general search.

Empty and unavailable are different states. If a widget reports an unavailable data source, do not interpret it as a count of zero. When a result matters, open the source records or inspect the relevant query result.

## 8. Files and attachments

Upload files through the provided attachment controls. Supported types and limits are set by the installation. Core's defaults allow Entry images up to 5 MiB and other attachments up to 500 MiB, with separate batch limits; your host can change these values.

A file is linked to its record and read through an authorized preview or download path. Duplicate detection may reuse content rather than uploading another identical copy. Generated documents are distinct from arbitrary files pasted into a chat message.

The AI may receive extracted text or metadata from supported files. That is not the same as understanding every page or media format. Check important details against the original file.

Malware screening depends on the configured scanner. The default no-op scanner is not a screening service. Operators should state what their installation actually provides.

## 9. Sharing and permissions

Choose the smallest role that fits the collaboration.

| Resource role | Typical purpose |
|---|---|
| Viewer | Read accessible information |
| Commenter | Read and participate in comments; limited author-specific behavior depends on the action |
| Editor | Create and edit records |
| Admin | Edit records and curate resource configuration and sharing |
| Owner | Full resource authority, including owner-only deletion and transfer |

Workspace membership roles are separate from these resource roles. A workspace administrator is not automatically a direct owner of every child resource.

Inherited owner or admin access is capped at editor on child resources. To let someone curate a particular Track's schema or views, grant appropriate authority directly on that Track.

An exclusion removes inherited access. It does not cancel a direct collaborator or ownership grant. If you intend to remove access completely, review the full access snapshot and remove the direct grants as well.

Share links and invitations are different paths. A link may be redeemable, revoked, or limited according to its configuration. Invitations identify a recipient and a role. Public reading is a narrow configured surface; it does not grant editing or access to private neighboring resources.

Use “Shared with me” and invitations to find resources others have offered. If access is revoked, an already open tab or existing AI conversation must not retain the revoked authority.

## 10. Work with the resident AI

Tell the resident what outcome you want and which workspace or resource matters. Ask for sources when the answer affects a decision. Distinguish exploration, drafting, and execution in your request.

Useful examples:

> “Explain how this App is organized. Describe its Tracks and the relations between them.”

> “Draft a new request using the facts below. Leave unknown fields empty and let me review it.”

> “Design a review process with submissions, decisions, and evidence. Show me the proposed model before creating it.”

> “Summarize the open records I can access. Link each record and call out missing information.”

When you first start chatting before workspace setup is complete, the assistant
welcomes you by your profile name when available, explains that it can build
Apps and set up your workspace as you chat, and helps you choose a starting
point. If you already know what you want, describe it and the assistant will
focus on that task.

The assistant can also use your profile name naturally during later chats.

Inline chat errors stay brief. Click the error or its arrow to expand the full
message; click again to collapse it. You can also use the keyboard to open it.
An unsuccessful approval uses the same disclosure instead of repeating its
error in several places. Check the result and receipts before retrying a write.

You can continue with a new question in the same conversation. Earlier work
provides context, but the answer should address the current request. After a
capability or installation changes, explicitly ask the resident to retry so it
checks the currently available tools instead of relying on an earlier refusal.

The resident uses available capabilities and current permissions. It may need clarification, approval, credentials, or a capability your installation does not expose. A skill describes a procedure; it cannot grant the resident access to restricted data.

If chat needs an AI model, choose **Open AI Models** in the setup notice. It
opens **Settings → AI Models**, where you can connect your provider or choose a
local model. Return to the conversation and send your message again once setup
is complete. Your workspace administrator can help if the connection is managed
for you. The same link is available when an existing connection needs attention.

You can also ask it to take you to the relevant place:

> “Take me to Internal Projects.”

> “Show me this as a list.”

The resident can open an App, collection, record, or existing saved view you can
access, keeping the conversation available beside it. Opening a page does not
change your records. A chat running in the background will not move your page.

To ask about a picture, attach it to your message and say what you want to know,
such as “What does this chart tell us?” Image understanding needs a model that
supports pictures. Native chat accepts up to four PNG, JPEG, WebP or GIF images,
each up to 5 MB. Uploading an image to chat does not file it into a record or
approve any change.

The default resident uses Integral AI through Pydantic AI. A host can configure another supported binding. Provider availability, model choice, and credential policy affect the experience.

### Use live voice

In a workspace with a configured Realtime Voice model, select the waveform
control on Home or in native chat and allow microphone access. The call uses
that workspace and agent profile until you hang up. If local audio setup times out, bring the Integral tab to the foreground and allow microphone access before retrying. A provider connection timeout is separate from microphone setup. The workspace assistant can
list Apps and Tracks, select saved views, look up records by title, and select from the numbered
results. Ask it to repeat a list, hear the next page, or say where you are.

Use **Open full chat** in the sidebar or **Move chat to sidebar** on the
full chat page to change layouts during a call. The same conversation stays
connected, including its current microphone mute setting. **End call** hangs up.

Ask a complete question such as “Which high-priority tasks are due today?”
or “Add a task called Check the delivery, due today.” The assistant checks the
App’s fields and asks for any missing detail. With the default **Ask for
approval** setting, the call offers to discuss eligible changes aloud. The inline review
keeps their full details and decision controls. You can also say “Put this note in our chat” or “Read
the last reply back to me.” A standalone note can be saved after active work
and any pending review in that conversation have settled.

For a supported change, Integral asks a short question about the proposal, such
as “Would you like to add Site inspection to Tasks?” Ask for the full details
if needed. Speak naturally, including a wish to defer or move on. The call
acknowledges your intention; an actual approval or rejection is recorded by
your direct reply to the inline review or its controls. The proposal remains
available if you end the call. No separate dictation model is needed to hear
or discuss the proposal. Hands-free approval is still an acceptance target.

For a correction, describe what should change. An editable proposal can be
revised for a fresh decision; use **View details** and **Edit records** for
structured changes or batches. If a proposal expires or changes, review its
current state before deciding.

You can ask to cancel the current accepted task, hear its status, or continue
reading a saved reply. Interrupting speech does not cancel work. Published agent
profiles use their declared capabilities. See the
[voice conversation contract](../backend/voice-chat-conversation-contract.md)
for current coverage.

## 11. Review proposed changes

In the workspace assistant, open **Permissions**. **Ask for approval** reviews each proposed change and is the default. **Approve for me** allows simple edits in private lists you own, including ordinary text, choice, numeric, boolean and date fields. Complex fields and save hooks may still require review. Choose **Custom** to select lists and Home/dashboard configurations across eligible private apps you own, then **Use Custom** to activate your selection. Selecting an app includes its currently eligible lists and presentation configuration; you can select either separately. Existing list-only grants stay unchanged until you explicitly include Home and dashboards. Switching modes keeps those choices. **Full access** allows the assistant to create or edit records across all apps where you can make that change. Separate actions such as deleting records, sharing or calling a connector still follow their review rules. These modes apply to both typed and spoken requests in this workspace.

Read the proposed scope and change before approving it. Confirm the target resource, important values, and any dependent steps. Human-friendly names should let you understand the proposal without interpreting opaque graph IDs.

The **Approved** and **Rejected** filters also show recent explicitly reviewed proposed changes in the selected workspace. This state-only history covers the past 24 hours (up to 50 decisions); it is not a permanent audit log. Earlier decisions without history metadata remain visible in their original chat receipts.

In native chat, the proposed change appears at the end of the conversation with a highlighted question. Use the usual message box. **Yes, go ahead** approves the single proposal you were reviewing when you began typing. **No** declines it, and **Not yet** leaves it pending. You can ask a question before deciding.

For a proposal with one editable record, a reply such as `Change the Title to "Team follow-up"` prepares a revision for a fresh decision. **View details** expands the full change in the conversation. Use **Edit records** there to choose a record in a batch or edit a structured field. High-impact changes have an additional explicit confirmation beside the details.

When you call Integral, you’re continuing the same conversation you use in chat. Ask a follow-up aloud, or ask for an answer in writing if you want to keep it handy. During a Realtime browser call, Integral can read an eligible change aloud and interpret your reply in context. Use your own words to agree, decline, put the decision off, or drop the question and move on. Dropping the question keeps the proposal available in chat. Integral asks one short question about the staged change. You can ask for the full details. A spoken agreement or refusal gets a short on-screen instruction when a direct decision is needed. A direct chat reply or the inline review controls record the decision; a spoken interpretation alone leaves the proposal pending. The proposal remains available during the call and after hangup.

Approval authorizes its execution path. Completion still depends on current permissions, record revisions, dependencies, and provider outcomes. Check the resulting status and open the affected records after application.

After an ordinary change finishes, a short confirmation includes a link to the
record or the place where you can see it. Rejecting a change gives a brief
confirmation too. The resident only continues when there is more to do, such as
using your answer to a question or completing a setup you approved.

If a result is uncertain, avoid repeating the request immediately when it could duplicate an external effect. Inspect receipts or ask for reconciliation. Rejecting or allowing a proposal does not establish blanket authority over later actions.

A public approval route for general bounded autonomous work is not currently a qualified product feature. Do not treat an ordinary chat approval as a grant for unattended work with an unlimited budget.

## 12. Conversation continuity

Return to a saved thread to revisit its product transcript. Context may include the page or resource from which the interaction started, but current access is checked again as tools operate.

Where durable chat is supported and enabled, accepted work can finish while the
tab is closed, and the conversation can reconnect after reload. Seeing a saved
conversation does not by itself mean an interrupted action finished. Check its
result before trying the action again. Operators must qualify this behavior for
their installation; see the [chat lifecycle](../backend/ai-chat.md).

If a running request appears stuck, inspect the supported status and cancellation controls. Reloading the page is not evidence that the backend canceled the work. Use the actual result or work status before deciding whether to retry.

## 13. Models, credentials, and speech

Your host may provide a model key, permit your own key, or use a hybrid policy. Use the model-credential settings offered by the installation. Server-side storage and provider validation apply; never paste a secret into an ordinary record or shared conversation as a configuration shortcut.

Where speech input is enabled, transcription turns speech into editable text. Inspect the text before submitting important instructions. Streaming and upload transcription have provider and configuration requirements; speech input is not a promise of an autonomous voice operator.

### Connect external channels

Open **Settings → Connectors → Connector Library** in the intended workspace. Web Chat and WhatsApp (JV Connect) are workspace-scoped channels: switch from personal Home into a collaborative workspace you administer to see their eligible definitions. The available definitions depend on the installed packages, host readiness and your role. Choose **Add** for a new connection or **Configure** for an existing one. Saving settings is not the same as enabling the connection. A disabled connection retains its configuration; enabling requires the current prerequisites.

- **Web Chat**: choose an eligible published public assistant profile. A management-only installation allows configuration but does not admit visitor traffic; the serving host must be approved and ready before public sharing. Private model testing is separate from publishing a visitor link or embed.
- **WhatsApp (JV Connect)**: configure the workspace line using the supported JV Connect service. Verified personal-number pairing and the workspace line are separate. Calling requires its specific approved configuration and provider readiness. Saving a public profile does not enable the line.

If a channel is missing or unavailable, have the operator check installed packages and host readiness rather than entering credentials in chat. Use [connector setup](../backend/connectors.md) and [package discovery](../platform/connector-extension-v1.md). Only test delivery with a designated test recipient or host. Live provider calls and delivery must be accepted separately from successful UI configuration.

Usage information can include provider-reported values, calculated estimates, or unavailable cost. These should remain distinguishable. An unavailable price does not mean a request was free.

## 14. Evolve an App safely

Explain the change you need in terms of work: a new record type, missing relation, state transition, or useful view. Review the proposed model and its effects on existing records.

Drafts preserve a place to inspect structure before publication. Breaking changes need supported migration operations. During an active migration, writes may be blocked to keep the schema transition coherent. Review migration status and failed-item diagnostics instead of forcing a repeat publish.

A library update does not automatically rewrite every installed instance. Upgrades and merges need their own review. A forced publish is a destructive escape that can leave existing records requiring manual repair; it is not a general fix for a validation error.

## 15. When something needs attention

- **Cannot sign in:** check the correct installation and account, then use password recovery if configured. Email verification itself does not gate login.
- **Cannot see a record:** check workspace, filters, and current resource access.
- **Cannot edit structure:** an inherited role may permit record editing but not schema curation; request a direct admin grant where appropriate.
- **AI cannot run a tool:** inspect capability availability, provider setup, policy, and current access.
- **A widget is unavailable:** inspect its data source; do not interpret the failure as an empty result.
- **A save or approval is uncertain:** inspect the resulting record, status, and receipts before repeating it.
- **A migration failed:** review diagnostics and retry the supported failed operations through the migration controls.

For operators, continue with [deployment](../ops/DEPLOY.md) and [qualification](../ops/QUALIFICATION.md). For builders, use the [App quickstart](../developer/quickstart.md). For the complete architectural argument, read the [white paper](../product/WHITE_PAPER.md).
