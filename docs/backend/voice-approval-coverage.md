# Channel-neutral approval review coverage

Status: implemented inline engagement and bounded spoken presentation, with
hands-free decision acceptance outstanding. The canonical decision service
remains the authority.

## Invariant

A decision is about one canonical proposal, not about its presentation. Its
principal, workspace, conversation, work/run, target, binding, payload,
revision, expiry, authority policy, durable receipt, and executor are identical
regardless of whether it is presented through chat or a live call.

- No live call: offer the normal visual/chat review.
- Live call: offer the exact current review verbally at a quiet boundary when
  it can be safely understood and independently confirmed; show compact status
  instead of an automatically expanded approval card.
- When an effect cannot be fully conveyed or the required independent
  confirmation is unavailable, keep it pending and explain why; offer explicit
  visual inspection, never a weaker or model-generated decision.
- Reject ambiguous consent, stale/replaced proposals, insufficient authority,
  missing exact effect details, interrupted/incomplete playback, or expired
  capture. Never grant new permissions merely because a voice model spoke yes.
- Strong/destructive effects require a deliberate phrase and exact material
  consequence disclosure where a spoken equivalent is independently qualified.
  Existing stronger visual-only policy remains in force until that equivalent
  exists. External delivery, financial effects, permissions and unattended
  writes retain applicable independent approval and scope constraints.

## Shared descriptor target

Use one versioned descriptor from the immutable reviewed proposal with these
typed parts:

1. Decision family: staged write, policy approval, work mandate, design
   approval, or non-authorizing clarification question.
2. Principal/workspace/conversation and work/run binding, exact proposal and
   capability identity, revision and schema/declaration fingerprint, expiry.
3. Effect class and actual impact: recipients, destination, resources, scope
   change, reversibility, affected count, material consequence, future write
   scope and schedule where applicable.
4. Ordered material facts with stable field IDs, typed before/after/defaults,
   labels, units and disambiguators resolved under current authorization.
5. Decision options and required confirmation quality, digest of canonical
   payload and descriptor, permitted channel with explicit reason.
6. Family-specific executor and authoritative readback strategy.

Visual and verbal renderers should consume the same descriptor. A voice
projection must preserve every material fact; incomplete or unbounded facts
cannot be omitted from the decision to make the readout short. Bind the
independent caller confirmation to the exact freshly checked digest and active
call scope, use the canonical executor, verify the persisted result before
claiming success. The model can explain or request review, never establish
authority or decide channel eligibility.

## Current inventory

61 unique declared staging kinds, with a further batch-control alias. The
present implementation has seven kinds with at least one qualified voice
projection, frequently only a bounded subset. This is a coverage gap, not a
permission gap to bypass.

| Review group | Kinds | Next qualification |
|---|---|---|
| Existing bounded verbal projection | create_entry, update_entry, delete_entry, batch, routine_task_create, update_app, update_dashboard | Exact payload, revision/origin, active call and no-call parity. Batch composes ordered, independently reviewable record creations and at most one one-time reminder. Multiple creations require the canonical transactional child journal and exact per-child schema validation. Dashboard update currently metadata only. |
| Ordinary operations | create_app, create_track, update_track, save_view, create_dashboard, delete_view, delete_dashboard, add_entry_tag, remove_entry_tag, create_tag, update_tag, link_entries, transform_entry, add_comment, edit_comment, delete_comment, routine_task_update, routine_task_cancel | Full typed facts and authorized labels; deliberate stronger confirmation for destructive effects. Prioritize demo creation/layout and scheduling. |
| Rich or domain-specific operations | invoke_app_operation, call_workspace_tool, bulk_move_entries, bulk_delete_entries, file_content, attach_file, attach_uploaded_file, attach_uploaded_image, merge_tags, merge_tracks, split_track, configure_search_index, reindex_track, register_track_template, propose_profile_revision, discard_profile_draft, draft_new_profile, author_operational_model, modify_operational_model.*, resolve_conflict, trigger_sync, routine_task_purge, delete_track, delete_app, author_skill, update_skill, delete_skill, publish_profile_draft, apply_library_operational_model | Domain-specific effect facts, artifacts, bounds, stronger gate, explicit visual fallback if exact. Use declared App Operation inputs and declaration/target fingerprints. |
| Access and security | share, remove_collaborator, set_exclusion, remove_exclusion, mint_share_link, revoke_share_link, invite | Identity, audience, role, scope, expiry, exposure and propagation; preserve strong policy until equivalent approved, exact projection is independently qualified. |

Non-staged controls are distinct: focus/navigation, artifact preparation,
batch lifecycle and similar non-authorizing actions must not invent approval
requirements. Clarifying option questions are not authority. The saved
design/build approval path and work-policy/mandate approvals have their own
canonical revision, scope and executor binding and require descriptor adapters,
not a generic staged-token shortcut.

## Confirmation engagement abstraction

**One review lifecycle, modality-specific presentation.** The canonical
approval service owns proposal identity, scope, revision, policy, decision and
saved-outcome receipt. An engagement is a read-only ordered inventory of the
current conversation's pending offers. It is not a new decision source or an
authorization token. The modality adapter chooses how to engage the human,
not which effects the human is allowed to approve.

```mermaid
flowchart TD
    W[Canonical work and staged proposal] --> Q[Confirmation engagement queue]
    Q --> C[Canonical review descriptor]
    C --> M{Active modality}
    M -->|Chat| V[Inline review and direct response]
    M -->|Voice| S[Spoken review and advisory response]
    S --> V
    V --> D[Existing canonical decision service]
    D --> R[Authoritative receipt and saved-state readback]
    R --> Q
```

The modality-neutral engagement contract in
`app/contracts/confirmation.py` represents ordered offer identities and routes
presentation from modality and exact projection availability. Existing voice
coverage remains the authority for whether a projection contains the full
material effect; the engagement planner cannot promote an incomplete
projection. The initial implementation preserves the existing decision and
projection gates, including the current single-offer voice restriction. It is
not evidence that multi-proposal voice confirmation is complete.

The target coordinator owns one **active offer** at a time, including an
immutable canonical descriptor digest, the current work/run, expiry, and
presentation state. Both adapters receive the same current offer. Chat presents an inline review with expandable details and captures an explicit
choice. Browser voice presents a concise question and a read-only interpretation
of the caller’s reply. Independently verified spoken decisions remain a target. The
host advances only after the canonical receipt resolves the exact offer, or if
the user explicitly leaves it pending. An interruption, changed proposal,
replacement, expiry or failed readback stops that offer; it does not authorize
another. A resumed call re-reads the existing canonical state instead of
reconstructing an approval from conversation prose. The adapters never decide
write permissions or bypass the existing family-specific executor.

A canonical batch is one authored proposal and one decision. Independent
proposals remain independently confirmable, in canonical queue order; an
engagement does not silently merge them or interpret one yes as authority for
several tokens. When the user asks for a coordinated change, the resident should
prepare it using the existing canonical batch contract where eligible. The
same coordinator can present multiple independent offers sequentially without
switching modalities when each has an exact supported projection. For
clarification questions, use the questioning adapter without minting write
authority. Rich or strong effects remain governed by their existing review
requirements and a visual fallback when an exact spoken equivalent is absent.

### Live interface verification boundary

**Speech to Text is the chat/dictation modality.** It is the speech equivalent
of typing into chat; it is not the architectural configuration surface for a
full-duplex live call. A live voice adapter owns its presentation, caller
reply capture and verification capability. Its provider-specific input
verification must be independently qualified before being used for a decision;
the conversational model's generated interpretation is not human approval.
The decision service still requires the exact reviewed proposal and a verified
explicit human reply. A missing capability leaves the offer pending and
reports a clear readiness limitation rather than silently substituting a
model or weakening confirmation requirements.

Native chat and browser calls share an inline proposal and an optional **View details** panel. Hanging up keeps the proposal inline. Eligible Realtime readouts recheck the authorized proposal at audio delivery. The alternate Live adapter directs callers to the inline review when it cannot deliver the exact protected readout. OpenAI Realtime identifies the committed caller audio item. Its function arguments come from the model. The Live adapter receives speaker-labelled transcript fragments. Neither event supplies a caller-issued action for the reviewed revision. Browser review therefore uses the shared controls without loading the dictation role. The legacy capture tests qualify their fixture transport only.

For an eligible offered review, the browser relay submits the voice model’s interpretation as a read-only host turn on the existing resident conversation. Admission and the resident worker recheck the sole pending proposal and its fingerprint. Integral acknowledges the interpretation in the shared transcript, without describing internal handoffs. Consecutive identical observations of the same reviewed revision are acknowledged once. A refusal or affirmative intent receives a short direction to the direct inline decision; defer and dismissal leave the proposal available. Only direct decisions enter the approval resolver. A parked continuation keeps its existing review surface.

**Observed gap (30 November):** the live request for two minimal Task records
produced two separate `create_entry` proposals, not the canonical `batch` used
by the prior positive regression. The current voice reader requires exactly
one pending proposal and therefore selected the visual fallback despite both
writes being ordinary. The durable fix is to qualify the shared engagement
coordinator against both proposal shapes, not expand a special-case list or
change the existing decision check. Release acceptance must use actual
microphone confirmation and saved-record readback in the configured browser.

Acceptance cases for the coordinator include single and ordered multiple
ordinary proposals from different App schemas, canonical batches, an ordinary
clarification followed by an offer, mode switching while one review is pending,
and provider interruption/reconnection with the same pending offer. Check
spoken review completion and current receipt/readback separately from mocked
projection tests. Preserve I-APPROVAL-01, I-APPROVAL-02, I-APPROVAL-04,
I-APPROVAL-05, and the existing principal/workspace scope and review fences.

## Composed review standard

The pending proposal is the canonical review surface for chat and voice. Voice
uses the same authored effect and its existing exact leaf projection, then
composes those projections in canonical operation order. The parent batch is
still one approval. Every child must have a complete independently qualified
projection; unprojectable children leave the whole proposal in visual review.
The full exact review includes every material fact. For browser discussion, a short
initial question may name the title or count and destination; full details remain
available on request. Direct review retains all material facts and safeguards.
The current composition is bounded to eight literal effects and the existing
readout length budget; it does not resolve dependent batch references or
implicitly admit new effect kinds.

During canonical batch execution, each child uses its own exact reviewed
projection at the trusted executor position, including its original schema and
payload. The executor's normal permission, revision, transaction and receipt
checks remain in force. A parent projection cannot stand in for an ambiguous
child. Completion readback counts each canonical saved child independently,
including repeated effect kinds; unverified children remain explicitly unknown.

An adapter is qualified once for its exact effect shape, then composed by the
shared surface instead of adding a new special case for each combination.
The existing one-time reminder adapter remains limited to one reminder per
composition until separately qualified. This is not a claim of complete verbal
approval coverage across all App, domain or access-control operations.

## Qualification gate

For each admitted kind and variant verify chat-only card compatibility; live
voice exact review, independent affirmative and negative capture, no effects
before consent; identity/scope/revision/expiry freshness; stale, interrupted,
ambiguous or replayed decisions denied; no hidden permission expansion; and
verified persisted readback. Ensure no automatic expansion of the review in either modality, and access to the same inline proposal throughout the call and after hangup. Manifest drift
must not silently admit new operations. Test actual provider and browser audio
separately from simulated transport, with synthetic fixtures only.
