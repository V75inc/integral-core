---
name: integral-entries
description: 'Handles explicit record requests in an existing Track or list: find records by name, ID, or serial number; answer questions about their status or fields; create, update, delete, tag, comment on, or link entries. Capture explicitly requested tasks into published task-semantic types; batch compatible records supplied together into one review. Use integral-scaffold for a new App; integral-filing for unstructured content with an unknown destination; integral-organize for bulk reorganization.'
allowed-tools: integral_recall_relationships integral_list_tracked_tasks integral_capture_tasks integral_list_views integral_open_view integral_find_workspace_resources integral_list_workspace_tools integral_call_workspace_tool integral_query_entries integral_resolve_entry integral_create_entry integral_update_entry integral_delete_entry integral_add_comment integral_list_comments integral_edit_comment integral_delete_comment integral_get_related integral_list_tags integral_add_entry_tag integral_remove_entry_tag integral_create_tag integral_link_entries integral_transform_entry integral_list_tracks integral_get_track_schema integral_get_page_context integral_begin_batch integral_commit_batch integral_cancel_batch
---

# Integral entries — SOP

## Workflow

### Source-grounded relationship recall

For a question connecting people, projects and commitments across past chats
and current records, call `integral_recall_relationships` with up to three
distinctive subject phrases. For a direct read-only relational question, use
report (default), which renders current evidence and citations without model
paraphrase. Use context for intermediate research or mixed requests. Include
all independently named subjects in the direct call. Use separate person,
project and commitment phrases rather than a single concatenated phrase. Historical quotations are dated and linked to
their original native conversation; current edges are explicitly declared
canonical Entry relations. Keep ambiguous matching names separate. If a quote
introduces another subject needed for the question, recall that subject
separately. Cite the returned conversation or Entry links, distinguish
historical statements from current facts and do not infer missing links or
approval. The result is bounded, not an exhaustive workspace inventory.

### Current task tracking

For outstanding work, use `integral_list_tracked_tasks` in the current workspace;
follow the bounded continuation or scope to an identified Track. It supplies
canonical links, domain status (only where explicitly mapped), owner and project
Entry links, direct dependency state, blocker, and live evidence status. Use
canonical Entry reads/updates for corrections, cancellation and completion claims.
Do not equate archive, an asserted completed status, or a historical statement
with verified completion; inspect the current evidence verdict. Unknown or
restricted relationships never justify a claim. No task tracking grants action
authority.

### Capture tasks for tracking

If the caller explicitly asks to record or track one or more tasks, identify
the intended Track(s) and use `integral_get_track_schema`. Choose a published
EntryType whose `form_schema.task_semantics` declares an outcome. Do not assume
that a name like "Tasks" is a declaration. If no destination is clear, ask one
focused question rather than inventing a schema or assigning work.

Call `integral_capture_tasks` once with all distinct explicit tasks (up to ten).
Supply the current Track and EntryType IDs, a faithful outcome, an explicit
ISO due date only when known, and only user-requested context/qualifiers or
uncertainties in notes. Do not copy the entire conversation. Capture is tracking
only, even if the user names a prospective assignee: record that requested
detail as context, never create an assignment or call a task execution tool.
Review the resulting single pending card; do not claim records exist until
approved and read back. Do not put task capture inside another open batch.

If an exact visible task outcome already exists, use the normal record lookup
to confirm it. Do not create a duplicate or silently change its deadline;
ask whether the caller intends a correction, then use the ordinary reviewed
Entry update. For changes to an unapproved capture, reject that review and
prepare a fresh one. A deferred or rejected proposal creates no tasks.


1. Before a create or change, identify each source and destination. Use current-turn
   verified page context only when it and the user's words clearly identify the
   target. Otherwise use `integral_find_workspace_resources` to find candidates;
   inspect further pages or navigate when incomplete, and clarify ambiguity.
   Metadata suggestions do not authorize a change or replace record reads.
   If the user names a track without
   giving an id, call `integral_list_tracks` (from the
   `integral-workspace` skill) to disambiguate before creating or
   modifying entries. For a known record ID, use `integral_resolve_entry`.
   For named records in an installed App, discover its read tool with
   `integral_list_workspace_tools`, then invoke the exact returned key through
   `integral_call_workspace_tool(tool_key=..., input={...})`, following its
   schema. Registered tool keys are not declared query keys. A refusal or
   `boundary.declared_query_required` means that generic search did not read
   those App records; never treat that as an empty collection or repeat broad
   queries. For other record lookups, use `integral_query_entries` directly.
   Do not list tracks or load another skill just to repeat facts in that result.
2. **View-aware creates** — when the user names a view tab (calendar,
   board, feed, table, …) or the UI has a focused view:
   - Call `integral_get_track_schema` for that track **before** staging.
   - Pass `view_hint` (view name, e.g. "Calendar") or `view_id` from
     the schema's `views` list to `integral_create_entry`.
   - Pass `focused_view_id` when you know the active tab from UI context.
   - **Calendar:** use an entry type that declares the view's mapped date
     field (see `views[].config.calendar_mapping`) and set that field in
     `fields` with an ISO date (`yyyy-mm-dd`) parsed from the user's
     message (e.g. "on 19 June" → `target_date: "2026-06-19"`).
   - **Kanban / board:** set `_kanban_stage` (or the workflow field the
     board groups on) when the user names a column — see Kanban section
     below.
   - Do **not** assume `Post` — use entry-type slugs from the schema
     (`goal`, `content_piece`, etc.).
3. Reads (no confirmation needed):
   - **Answer the question from records, never by giving navigation
     instructions.** For "when", "what is", "which", "how many", or
     similar factual requests, query first and state the returned value. If
     the field is blank or no record matches, say that plainly. "Open the
     track" is only useful after a factual answer, as an optional link.
   - **Resolve natural references before querying.** For "this customer",
     "that car", or "the item I am looking at", call
     `integral_get_page_context(include="all")`. If it supplies a focused
     entry, use that id with `integral_resolve_entry` or its relation fields.
     If it does not, ask one short clarifying question; never substitute a
     generic explanation for the missing reference.
   - `integral_query_entries` — the filtering workhorse. Cross-track by
     default; pass `track_id` (id or NAME) to scope to one. Filter with
     `query` (text), `status`/`statuses`, `tags`, `entry_type`, or exact
     `filters` (for example `{"custom_fields.priority": "High"}`),
     `since`/`until` (ISO dates — compute them yourself for "this week"
     etc.), and order with `sort_by`/`sort_dir` (`updated_at`,
     `created_at`, `title`, or `custom_fields.<key>`); page with
     `limit`/`offset`. Use it for "show me all X" and "open items tagged
     Y". A superlative is one sorted call, not a page you rank: set
     `sort_by` to the field and `limit` to 1. The order is the full match
     set. Note the returned rows
     include each record's `custom_fields` map. For a custom-field request,
     first use `integral_get_track_schema` to get the exact field key, then
     filter or sort with `custom_fields.<key>`. Do
     not describe an unset field as any value, and do not generalize from a
     filtered subset to every record. A successful exact-identifier search with
     no matches is sufficient: report no matching readable record and stop.
     Broaden a search only when the user or returned evidence supplies a
     concrete alternative; do not invent spellings or repeat an empty query.
   - When you mention **any** entry by title in your reply — lists ("last 3
     entries"), singles, or search results — **always** format it as a
     markdown link. Use `action_url` from the tool result when present, or
     build `/tracks/{track_id}?entry={entry_id}`. Plain-text titles alone
     are forbidden. See `integral-navigation`.
   - `integral_query_entries` already returns each matching record's
     title, track, status, tags, type, and `custom_fields`. Answer from
     that result when it contains the requested facts; do not fetch the
     same record again just to repeat those values.
     Use `integral_list_tracks` only when the user asks which Track
     contains a record or the requested workflow needs a track; do not
     call it just to add unrequested track context to an answer. Use the
     returned `action_url` when linking the record.
   - `integral_resolve_entry` — resolve a single entry by `entry_id`
     when the task needs its full body, relations, comments, backlinks,
     or other detail missing from the query result. (If the user named
     the entry by title, resolve the id first via
     `integral_query_entries`.)
4. For multiple compatible records requested together, call
   `integral_begin_batch` **before the first mutation**, stage all requested
   records, then `integral_commit_batch` with one concise itemized summary.
   Until commit, records are only accumulated, not created. If preparation
   fails, cancel the open batch. Never claim a queued operation exists without
   a durable staged result. For a single record, use the mutation directly.
   For related new records, stage their dependencies first. Each queued
   creation returns `result_ref`, such as `{{step_1.id}}`; use that exact
   reference in the later record's schema-declared relation field. You can
   also use `{{entry.id:Exact staged title}}` when that title is unique in
   the batch. These references are resolved to saved IDs during execution;
   do not ask the user to approve or save each dependency separately, invent
   IDs, or query the graph for records that are still only proposed. Read
   each destination's schema, present the complete related set together,
   and wait for one decision. After execution, verify the saved relations
   from the receipt and read back only the information needed to confirm
   the requested result. If a step fails, follow the receipt's progress;
   do not replay completed steps.
   For an installed App's domain changes, prefer its registered command over
   direct field edits. Discover the command's schema once, then call
   `integral_call_workspace_tool(tool_key=..., inputs=[{...}, {...}])` with the
   complete selected set. This produces one itemized approval without separate
   begin/commit calls; different records may have different proposed values.
   For workflows combining different tools, use begin/stage/commit instead.
   Follow all read pages before claiming the whole selection is covered, use
   stable record references and current-value/revision guards exposed by the
   App, and use enum values exactly as the schema declares them. A single
   pending card does not mean the App only supports one record at a time.
   Mutations are **propose** tools: you call a single tool, it
   **stages** a change the user approves in Integral. There is **no
   separate execute step** — when the user blesses the staged change in
   the chat surface, the backend applies it. Present the staged card
   and wait; never apply the change yourself.
   - **Create** — call `integral_create_entry` with `text` (the entry
     content) plus a routing hint: `track_hint` (track name) or
     `focused_track_id` to target a known track, optional `type_hint`,
     `title`, `fields`, and when the user named a view tab,
     `view_hint` / `view_id` / `focused_view_id`. It stages a create the
     user approves in Integral. The result is a staged-change envelope; do
     not claim the entry exists until the user has blessed it (a session
     autonomy grant may auto-approve with an undo button, but that is the
     user's setting, not your call).
- **Update** — call `integral_update_entry` with `entry_id` and an
     `updates` object carrying only the fields the user wants changed.
     When a user names an existing record, query its exact title and resolve
     the returned id first; never use `integral_create_entry` as a substitute
     for an update. A create that shares a name with a row already on that
     track is refused before a card, and the refusal names that entry's id.
     Call `integral_update_entry` with it. A second record is only for a
     request that asks for another one.
     The approval card renders before/after for any changed top-level
  field. It stages an update the user approves in Integral. Put business
  fields, including a profile field named `status`, inside `updates.fields`.
  Top-level `updates.status` is Integral's lifecycle state and is only for a
  deliberate platform-state change.
  For a schema-confirmed `file` field, the value is one existing attachment
  ID string; for `files`, it is a list of attachment ID strings. Do not pass
  file objects, filenames, URLs, or staged tokens. The referenced file must
  already be attached to this Entry before the update is applied. Resolve the
  current Entry and its attachments, preserve existing list values, and do not
  replace a populated single-file value without instruction. If attachment
  approval is still pending, wait for successful application before proposing
  the field update. Read the field back after its own approval; linking an
  attachment alone does not populate a file field.
   - **Delete** — call `integral_delete_entry` with `entry_id`. The
     approval card explicitly states the deletion is irreversible. It
     stages a delete the user approves in Integral. Never narrate a
     delete as done before the user blesses it; even if the user
     deleted similar entries earlier this session, an approval card is
     still surfaced.
   - **Comment** — call `integral_add_comment` with `entry_id` and the
     comment `text` to post a comment on an entry (e.g. when the user
     asks to leave a note or flag something on a record). `@mentions`
     in the text resolve to MENTIONS edges and notifications. It stages
     the comment the user approves in Integral.

### Staging discipline

- A propose tool returns a staged-change envelope; it does **not**
  apply the change. Present it and wait — do not claim the create /
  update / delete / comment succeeded until the user has blessed it.
- The `_kind == "staged_change"` sentinel in the result tells the chat
  surface to render an approval card; if you see that sentinel, your
  job in this turn is **just** to present and wait. Once the user
  blesses it, Integral applies the change (the resident threads the
  originating `interaction_id` so the `[SYSTEM:STAGING-RESOLVED]`
  closure marker fires on the right turn).
- If a propose call returns an error envelope, surface it verbatim —
  never retry blindly or pretend a write happened.
- **Confirmation = act this turn.** When the user confirms a prior plan
  ("go ahead", "yes", "do it", "proceed", "approve"), call the propose
  tool(s) **in this turn**. Do not re-fetch schemas you already have.
  Do not re-announce the plan. Do not ask for another "go ahead". The
  Prompt Sheet card **is** the approval dialog — if you only reply in
  text, no card appears.

### Kanban column moves

Tracks with a **kanban** view place cards using the system field
`_kanban_stage` (values match column keys: `todo`, `in_progress`,
`in_review`, `done`, etc.). Do **not** use `status`, `Status`, or
`stage` in `fields` unless the entry type's profile explicitly defines
that field (most bare `Post` tracks do not).

Example — move a card to In Progress:

```json
{ "fields": { "_kanban_stage": "in_progress" } }
```

### Constraints

- Do not invent `track_id` or `entry_id`. If the user names something
  by title, list-and-confirm before acting.
- Surface error envelopes
  (`{"error": true, "error_code": ..., "message": ...}`) verbatim —
  never claim success on an error response.
- For attachments (associating files with an entry), delegate to
  `integral-attachments`. Tags, comments, and relations are covered here.

## Tags, comments & relations

These three extend an entry beyond its own fields: a **tag** labels it, a
**comment** is discourse on it, and a **relation** wires it to another
entry or track. All are **propose** tools — they stage and the user
blesses; nothing is applied until then.

### When to use → delegate

- **Use here:** tag / untag a known entry, post or read comments on a
  known entry, link one entry to another (or anchor a companion track).
- **Delegate to `integral-workspace`:** sharing / access (who can SEE the
  entry) — a collaborator grant is not a tag.
- **Delegate to `integral-models`:** defining which tags or relation
  fields an entry type *offers* (schema), vs. assigning them on one entry.
- **Delegate to `integral-insights`:** "how many entries tagged X",
  group-by-tag breakdowns — that's analytics, not per-entry tagging.

### Grounding — read the schema first

Tags and relation fields are **profile-defined**: a track's content
profile declares which tags exist and which relation fields an entry type
offers. Never invent a tag name or relation `field_key` from memory.

- `integral_get_track_schema(track_id=…)` — read `tags` (available tag
  names/ids) and each entry type's `form_schema` to find `relation`
  fields and their `field_key`s (and whether the target is an entry or a
  track). Do this **this turn** before tagging or linking.
- `integral_resolve_entry(entry_id=…)` — confirm the entry's current
  tags and relations before adding/removing, so you don't duplicate.

Use `integral_list_tags` to inspect assignable tags, `integral_list_comments`
to read the discussion, and `integral_get_related` to inspect a relation
slice. For "what is this connected to?", call
`integral_get_related(entry_id, direction="both", include_anchors=true)`
and read `related`. Each row has `field_key`, `direction`, `track_id`,
and `app_id`. `direction=out` is an entry this one points at. An
`edge` of `ANCHORS` is a detail track. A `boundary` count means a
packaged hop was omitted; do not tell the user there is no link.
Still read the track schema before a mutation: the schema defines which
relation field key is valid. Never infer a relationship or comment history
from an old turn.

### Procedure — tagging

1. Resolve the entry id (`integral_query_entries` / `integral_resolve_entry`).
2. Resolve the tag id from `integral_get_track_schema`'s `tags`. If the
   user names a tag that doesn't exist yet, you may stage one with
   `integral_create_tag` (`name`, plus a scope — `track_id` or `app_id`,
   optional `parent_tag_id` / `color`) — this is itself a propose.
3. `integral_add_entry_tag(entry_id, tag_id)` to attach the `TAGGED_WITH`
   edge, or `integral_remove_entry_tag(entry_id, tag_id)` to detach it.
   Each stages one card.

### Procedure — comments

- `integral_add_comment(entry_id, text)` posts a comment. `@mentions` in
  the text resolve to MENTIONS edges + notifications. A commenter-level
  role is enough. It stages the comment the user blesses.
- To *read* existing comments, use `integral_list_comments`; a comment count
  from `integral_resolve_entry` does not establish the discussion's contents.

### Procedure — relations (link entries / anchor tracks)

`integral_link_entries` sets a **relation field** on a source entry,
which materializes the graph edge — `REFERENCES` for an entry target,
`ANCHORS` for a track target — carrying the `field_key`. A scalar id in a
plain field is **not** a substitute; the relation edge is the source of
truth (I-GRAPH-01).

1. Read the source entry's type schema (`integral_get_track_schema`) to
   find the relation `field_key` and whether it targets an `entry` or a
   `track`. The field must exist on the source entry type — you cannot
   invent one here (that's a profile change → `integral-models`).
2. Resolve the source entry id and the target id (target entry via
   `integral_query_entries`; target track via `integral_list_tracks`).
3. `integral_link_entries(source_entry_id, field_key, target_id)`. It
   stages the link the user blesses.

Use a **lookup** relation (target: entry — e.g. Project → Contact) or an
**anchor** relation (target: track — e.g. Project → its Project-Details
track), per what the field's schema declares — never both for the same
relationship.

### Staging & forbidden patterns (tags / comments / relations)

- Same staging discipline as above: present the card, wait for bless;
  never narrate "tagged" / "commented" / "linked" until
  `[SYSTEM:STAGING-RESOLVED] … state=consumed`.
- Don't invent tag names or relation `field_key`s — read them from the
  track schema this turn.
- Don't stuff a related entry's id into a plain text field to "link" it —
  use `integral_link_entries` so the edge is real.
- Don't `integral_create_tag` when an equivalent tag already exists in the
  schema — reuse it.

## Attachments

`integral_resolve_entry` returns a summary of an entry's attachments. To list
an entry's files, read a document's extracted text, or deliver a download
link, hand off to **`integral-attachments`** — don't read file content here.

## Scope

This skill is for entries inside a known track. App-level
discovery (apps / tracks themselves) belongs in `integral-workspace`.
For filing freeform content where the track/type is inferred, use
`integral-filing`. For an entry's attached files, use `integral-attachments`.

## Grounding

- When speaking to the user (chat prose, summaries, confirmations), prefer
  entry **titles** and tag **names** over raw node ids (`n.Entry.*`,
  `n.Tag.*`). Reserve ids for disambiguation when two items share the same
  title or name.
- Only cite entry titles and ids the API has actually returned in this
  turn.
- If the active user has no entries (or none matching the query), state
  that plainly rather than fabricating examples.

## Example

> **User:** "Create a goal in Projects called 'Launch v2' due June 30."

1. `integral_list_tracks` → resolve the Projects track id by name.
2. `integral_get_track_schema(track_id=<projects>)` → confirm the `goal`
   entry type exists and read the date field key from the calendar mapping
   (e.g. `target_date`).
3. `integral_create_entry(
     track_hint="Projects",
     type_hint="goal",
     title="Launch v2",
     text="Launch v2 by end of June.",
     fields={target_date: "2026-06-30"}
   )` → stage the create; present the card and **wait**.
4. Only after `[SYSTEM:STAGING-RESOLVED] … state=consumed` may you say
   the goal was created. If the user then asks to move it on the board,
   `integral_update_entry(entry_id=<id>, updates={fields:
   {_kanban_stage: "in_progress"}})` → stage again and wait.

## Exact changes and monetary provenance

When the user explicitly requests inferred proposals, distinguish evidence from
the proposed values and explain their basis in the itemized review. For data
the user explicitly identifies as dummy, sample or synthetic, generate plausible
values when requested; do not demand an exact value for every record or claim
the generated values are real facts. Apply the user's supplied fallback to
unmatched cases and retain it through follow-up turns. Infer values, never
record identities, schema keys, permissions or current stored facts. Prepare
the complete requested batch this turn once scope and instructions are clear;
the normal review card supplies the decision before writes execute.

Update only the fields the user requested. Do not rewrite narrative descriptions
or historical estimates merely to match a changed structured amount. When those
values differ, report which structured field changed and that the historical
wording remains unchanged; offer a separate correction if useful. Preserve an
explicitly stated currency and amount; never infer cents, pounds, dollars or a
conversion from an unlabelled numeric field. Clarify only when the requested
action depends on an unknown unit.

For multiple compatible record writes requested together, use the existing
batch tools to present one itemized review. A batch may partially apply: report
applied, failed and unattempted outcomes from its receipt, and read back the
result before claiming success. Retry only unresolved effects, using the
existing identities. Do not restage a completed record.


When a same-type title already exists, clarify whether the user wants to update it or create a separate record. Different verified entry types and shared body prose are not duplicate identity. For a requested separate record, use `allow_duplicate_title=true` on the create or filing tool; its approval preview retains the existing record unchanged. Do not convert an existing record's type merely to satisfy a duplicate warning.

## Show the relevant place

Use `integral_open_view` when opening the relevant App, collection, record or
saved view helps the user. Resolve actual accessible IDs first; for a specific
saved collection view, discover it with `integral_list_views` rather than guessing.
Keep the reply short. Navigation does not create or change data and needs no
approval. Do not move the user on every answer or claim navigation succeeded when
the tool says no browser or access is available. A successful tool result requests a destination. During live voice, Integral reports arrival only after the originating browser confirms the page rendered. If the browser preserves a draft or the destination is unavailable, report that outcome concisely.
