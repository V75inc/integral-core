# Workspace voice and embedding models

The [semantic search improvement contract](../platform/knowledge-retrieval-v1.md)
distinguishes the initial hardening delivery from remaining resource, migration
and integration gates. This guide describes the implemented configuration.

In **Settings → AI Models**, choose a provider in **Quick Configuration**.
Integral registers its recommended model profiles in **Advanced Configuration →
Providers & Models**, then assigns the applicable defaults. Use **Add provider**
or **Add a model** in that catalog to extend the choices. Each assignment
shows the eligible saved profiles. A settings or preferences link appears under
the dropdown, aligned on the right, when there are additional controls.

| Assignment | Automatic selection and overrides |
| --- | --- |
| Language & multimodal | A new provider selects its main chat profile. Choose single-model or Light + Heavy routing and edit the selected profile’s settings. |
| Images and documents | Automatic follows the main connection’s saved vision profile, with compatible chat fallback. A saved explicit override or Off survives provider changes. |
| Speech to Text | OpenAI setup assigns transcription when dictation has no existing choice or effective model. Voice input preferences control dictation behavior. |
| Realtime Voice | OpenAI setup selects the supported realtime profile for an unconfigured workspace. Existing settings, including an explicit Off, are retained. |
| Embeddings | When provider encoders are supported and no choice has been saved, the dropdown preselects the main connection’s registered recommendation for review. The active label names the serving model. Provider processing starts only after consent and index verification as described below. |

## Embedding choice

Local/deployment defaults remain unchanged, including existing profile IDs and
local capability-search embeddings. Register the encoder on an owned OpenAI, Google (Gemini), OpenRouter, Ollama or custom OpenAI-compatible connection. For a custom model ID, select **Use as an embedding encoder** in the catalog. Choose the registered profile in **Embeddings** and review its 16–2,000 output dimensions under **Dimensions and consent**. Anthropic is excluded because it offers no native
embedding API. Model availability is provider-specific: Test model verifies a
synthetic phrase, never workspace content, and does not activate the selection.

Provider overrides require the PostgreSQL passage store. Atlas and graph-only
installations accurately expose their existing deployment configuration and do
not offer an incompatible vector override. `platform_only` disallows personal
provider changes. No new ENV keys are required; existing local embedding model,
revision, dimensions and passage settings remain the deployment defaults.

A provider selection requires explicit consent for indexed workspace text and
search queries to reach that provider. There is no ambient provider-key fallback;
keyless local/custom services omit Authorization. Keys remain encrypted in the
owner's private provider record and are resolved afresh before requests. Fixed
providers use fixed hosts; custom endpoints are validated and redirects refused.
Custom endpoints reuse the harness’s DNS-pinned outbound-request guard; proxy
ENV and redirects cannot move a request to another authority. Requests have a
1-second interactive query deadline (configurable) and a 40-second background limit, an 8 MiB identity-encoded response budget, and at most 32
passages with connect/read timeouts. They validate response
indexes, dimensions, finite numeric values and nonzero finite norms, and expose sanitized failures. Status polling performs no inference. See the [operating limits](../ops/CONFIGURATION.md#indexing-and-retrieval).

Changing a choice commits the desired model, durable build request and audit intent
together. The serving model is pinned separately: saving does not make an empty
new space active. A resumable Walker follows the workspace's rooted Track registry
and Entries with bounded keyset pages. A second pass verifies actual lexical/vector
manifests. Activation checks committed intent epochs, outstanding work, owner,
configuration revision, profile and the worker lease in one graph transaction.
Enumeration and queue exhaustion alone never mean ready. Progress is resumable
beyond 1,000 records; detailed counts are restricted to the owner.

New and edited content maintains both currently authorized serving/building spaces.
Continuing calls to a previous provider requires the explicit checkbox on each
changed selection; it is off by default. Revoked/removed keys, changed owner and
host policy stop further encoding. Existing authorized lexical projections remain
readable without funding the former model. A provider outage affects its workspace,
not the global semantic capability. Requests already dispatched cannot be recalled.

`POST /api/users/me/embedding-configuration/cancel` takes the current `revision`.
It restores the serving choice through the same owner/revision/audit transaction
and fences the superseded build. A removed or no-longer-owned provider must be
replaced with a working choice; cancellation cannot revive its authority.
Search readiness is a verified point in time, not a promise of zero lag for future
writes. The existing Track status API remains a bounded diagnostic. The remaining
schema/restore/lifecycle invalidation audit and production qualification are recorded
in [the implementation contract](../platform/knowledge-retrieval-v1.md).

Remote spaces use the pinned local tokenizer for **passage composition**, recorded
in profile format v3; this is not a claim that providers share its tokenization.
Provider context limits are enforced by the provider. Ollama truncation is
explicitly disabled; unsupported/oversized input fails rather than silently
publishing partial text. Old local format-v2 identities remain stable. Retained
old spaces are derived data; this change does not add a vector-retention cleanup
policy.

## Images and documents

The workspace owner controls automatic image processing under Images and
documents. The deployment setting `ATTACHMENT_IMAGE_DESCRIPTIONS_ENABLED` must
also permit it; unsupported stores expose the feature as unavailable. Native
document text extraction remains separate from this image setting.

Choose a registered profile in the inline **Vision model** dropdown, then
choose **Save vision model**. Choices come from **Providers & Models** and
include saved multimodal chat profiles with supported image input. A saved
provider connection alone contributes no model choices. **Image processing
preferences**, directly below the selector on the right, controls
automatic processing separately. The default model choice is **Automatic**. The automatic choice
follows the recommended vision profile on the main model’s saved connection.
Without that profile, older configurations continue to try compatible Heavy
and Light chat routes. An explicit selection is independent of the chat
default. It uses its own saved connection and stops serving if the profile
becomes unavailable. Off retains the choice. Model setup can be prepared on
a deployment where automatic processing is unavailable. See the
[provider recommendations](model-credentials-byok.md#provider-presets). With no compatible route, images retain file details
without generated descriptions. Automatic processing sends a resized image to
that provider and can incur usage charges; turning it off prevents new admitted
analysis, but cannot recall a request already dispatched. Analysis has no chat
history or tools. See the [attachment contract](attachment-agent-contract.md)
for access checks, source identity, format limits and reprocessing behavior.

## Voice choice

The workspace owner can inherit the existing legacy/deployment voice selection,
select an eligible registered OpenAI transcription model, or choose browser-only
recognition. Realtime Voice similarly offers Off or an eligible registered
OpenAI model. A voice model uses the saved provider connection from its catalog
entry. Voice is independent of chat setup: no chat model or duplicate API
key entry is required. Existing settings continue working until explicitly changed.
The Realtime session adapter accepts the documented conversational IDs
`gpt-realtime-2.1-mini`, `gpt-realtime-2.1`, `gpt-realtime-2`,
`gpt-realtime-1.5` and the existing legacy Realtime IDs. A custom registration
using one of those exact IDs can be assigned without treating arbitrary model
names as compatible. Translation and transcription are distinct roles.
`gpt-live-1` and `gpt-live-1.1` are selectable through the distinct Live
wire adapter after local qualification. The browser uses a Live-specific playout
lead for paced audio, without changing the Realtime path. Adapter availability
and simulated lifecycle tests do not qualify a live provider call on a named
release; see the [current qualification record](../ops/RELEASE_QUALIFICATION.md).
For Live task continuations, say "After that" for separate work or "Correction
to the current task" for a refinement. When intent is unclear or two commands
arrive together, the host asks for clarification rather than merging them. See the
[OpenAI GPT-Live migration guide](https://developers.openai.com/api/docs/guides/live-migration).
Only OpenAI streaming transcription is currently supported; other provider
connections are not offered as voice choices. Live resolution follows provider
key rotation and owner changes. An unavailable explicit provider falls back to
browser recognition, rather than silently substituting a different provider key.
Removing a connection referenced by an actively owned workspace is refused until
its model is reassigned. After ownership transfer, a former owner can still
remove their private provider; stale foreign-workspace references cannot block
revocation and cannot fund model requests.

### LiteLLM transport qualification

Core resolves the current workspace owner's saved voice credential before
opening a call and revalidates workspace membership, the profile binding and
the selected credential during the call. The relay owns readiness, playback
interruption, transcript handling, and handoff to the resident harness. It
also owns review and approval. Voice-provider events carry speech and
proposals. Core's existing admission rules decide which actions can run.

The [LiteLLM voice guide](https://docs.litellm.ai/docs/voice) describes a
Gateway that authenticates clients with virtual keys and resolves provider
credentials from configured deployments. Core's existing in-process LiteLLM
SDK dependency does not provide a documented drop-in WebSocket client for
those Gateway routes. Admitting a Gateway route for Core calls requires an
explicit mapping between each authorized workspace credential and its Gateway
deployment, including rotation and revocation. The fixture uses synthetic
keys for both hops. The serving configuration continues to resolve and use
the owner's existing OpenAI credential directly.

| Voice capability | Gateway route and parity requirements |
| --- | --- |
| OpenAI Realtime | `/v1/realtime`. The loopback fixture uses the existing Core Realtime relay and a mock OpenAI endpoint through the locked LiteLLM Gateway. Qualify the actual provider's turn, metadata, cancellation, and audio semantics before migrating the saved profile. |
| OpenAI GPT-Live | `/v1/live/sessions`. The documented route takes the alias in the initial `session.start` and passes Live events through. Gateway 1.113.1 can relay Core's session start, audio, client delegation and finalization against a loopback provider. Qualify timing, completed turn boundaries and work continuations against a live provider before enabling a Gateway route. [GPT-Live guide](https://docs.litellm.ai/docs/live_sessions) |
| xAI Grok Voice 3.0 | xAI lists `grok-voice-3.0`. Qualify this exact ID and its session update, transcript, interruption and tool results through `/v1/realtime`. The LiteLLM xAI guide lists other IDs and a moving alias. [xAI model reference](https://docs.x.ai/developers/pricing) · [LiteLLM xAI guide](https://docs.litellm.ai/docs/providers/xai_realtime) |
| Gemini Live and Vertex AI | `/v1/realtime` with event translation. Gemini uses a Google AI Studio API key, and Vertex uses Google Cloud credentials, project and location. Gateway tool definitions may need to arrive during initial setup. Vertex ignores later session updates and response creation. Prove audio format, caption boundaries, interruption and tool sequencing before reusing Core's Realtime relay. [Gemini guide](https://docs.litellm.ai/docs/providers/google_ai_studio/realtime) · [Vertex guide](https://docs.litellm.ai/docs/providers/vertex_realtime) |
| Streaming speech-to-text | OpenAI's `gpt-live-transcribe` uses Realtime transcription intent. Core's dictation already mints a short-lived transcription secret and connects the browser over WebRTC. Migration needs equivalent short-lived token scope, safety headers, language parameters and model-specific turn detection. [LiteLLM Realtime guide](https://docs.litellm.ai/docs/realtime) |
| Upload transcription and text-to-speech | `/audio/transcriptions` and `/audio/speech` also have in-process SDK methods. Qualify upload size and type, language and result metadata for batch STT. Qualify output format, data handling, and transcript verification before changing Core's existing spoken review path. [Transcription guide](https://docs.litellm.ai/docs/audio_transcription) · [Speech generation guide](https://docs.litellm.ai/docs/text_to_speech) |

The qualification scripts run the production browser call entry point with a
fresh Core data store, normal sign-in, and loopback-only synthetic voice I/O.
From an isolated checkout, install Core's locked dependencies and install
`litellm[proxy]==1.113.1` in a separate Python environment. Configure the
Gateway to listen on `127.0.0.1:19418` with:

```yaml
model_list:
  - model_name: core-voice-fixture
    litellm_params:
      model: openai/gpt-realtime
      api_base: http://127.0.0.1:19419
      api_key: os.environ/VOICE_QA_PROVIDER_KEY
    model_info:
      mode: realtime
general_settings:
  master_key: os.environ/VOICE_QA_GATEWAY_KEY
```

Set `VOICE_QA_PROVIDER_KEY` and `VOICE_QA_GATEWAY_KEY` to distinct synthetic
`sk-fixture-` values. Start the Gateway with those variables and the config
above. Run the following commands from the checkout in separate shells:

```sh
PYTHONPATH=backend backend/.venv/bin/python scripts/qualify_litellm_realtime.py
INTEGRAL_DEV_API_PROXY_TARGET=http://127.0.0.1:19417 npm --prefix frontend run dev -- --host 127.0.0.1 --port 19416 --strictPort
node scripts/qualify_litellm_realtime.mjs
```

The browser script uses Chrome and Playwright. Set `CHROME_PATH` and
`PLAYWRIGHT_PACKAGE_PATH` if needed. It prints timing from the call gesture to
Core readiness and the first PCM frame. Set `VOICE_QA_TRANSPORT=direct` when
starting the Core fixture to compare against the same mock without a Gateway.
These timings include browser setup and Core readiness and measure a
loopback fixture. Provider audio quality, costs, live latency, and tool
parity require separately authorized provider runs.

## In-app realtime calls

The waveform control on Home or in native chat starts a call in the selected
authenticated workspace and agent profile. Microphone permission and audio
context resume start in the same browser gesture. Local audio preparation and
provider connection each have their own deadline; capture stays muted until
readiness and cancellation releases the microphone. If setup times out, bring
the Integral tab to the foreground and allow microphone access before retrying. Changing either starts a new call. The relay requests one opening after readiness and yields to a
caller who speaks first. Recent activity in that same conversation may guide a
welcome back; this does not load a recap of past conversations. A voice-first
call creates and selects a conversation after provider readiness, and reuses
it on the next call. Delegated work is linked to that conversation. One live
call per person is enforced inside each API process; a deployment that runs
more than one API worker can still host concurrent calls for the same person.
Integral
does not automatically publish an ordinary spoken transcript to chat. To share
regular spoken content in chat, use the composer; the pilot does not post it
on a spoken request.

During a live call, use the microphone button to mute or unmute your input.
Mute disables the local audio track and drops queued capture frames, without
disconnecting the call, muting the assistant, or cancelling delegated work.
A new call starts with the microphone unmuted. Mute does not recall audio that
has already been sent.

Integral can discuss an eligible staged change during a browser call. The
Realtime model uses the live audio interaction to interpret the response.
A spoken interpretation leaves the proposal pending. Approval or rejection
requires a direct authenticated reply in the inline review or its controls.
No separate Speech to Text role is needed to discuss a proposal; that role
serves chat dictation. Ending a call leaves the pending review available.
Independently verified spoken-only approval remains an acceptance target.

Core selects the conversational adapter using the provider on the resolved
workspace credential. Each adapter opens its own supported models and declares
which models have qualified for phone calls. The OpenAI adapter serves the
existing Realtime and GPT-Live profiles. A new provider also needs its own
workspace configuration and browser media qualification before it can be selected.

### Live voice tool boundary

The [shared text and voice conversation contract](voice-chat-conversation-contract.md)
defines how both interfaces use the native harness and how to qualify live delivery.

The realtime model can search the canonical tool catalogue while Heavy is
running. Quick capability discovery is private to the default workspace
assistant. The first reviewed reads are visible apps, visible tracks, and
the caller’s accessible workspace names; workspace output identifies the
current workspace without switching to another one. A direct spoken navigation
tool reuses these reads and the canonical record listing service, holds a
bounded numbered list, including authorized saved views, and passes a revalidated selected location into native
chat. Chat status, saved-reply paging, explicit cancellation, queue and revise
remain separate voice lifecycle tools.

To add a quick capability, review a local, scoped, paginated GET binding and
its data classification, then enroll its one label-only collection in the
canonical manifest with `voice_quick_read` and `display_key`, the string key in
the already-authorized collection's returned row to project for display. This
is separate from the cross-App relation-label resolver. Existing custom
manifests using the older `label_field` spelling in `voice_quick_read` must
be migrated before upgrading: change only that key to `display_key`,
preserving its value and all other metadata. Runtime validation rejects old
or mixed spellings instead of silently changing an override. See the
migration utility below. No per-tool realtime schema is needed. The dispatcher compares the offered manifest row with the
current row, applies normal tool/route policy, and reads one capped page.
The model selects one single-use opaque offer in a correlated text-only
response; it cannot send free tool arguments, target selectors, raw tool
names or a workspace ID. Only projected labels enter the spoken response.
A future argument-bearing enrollment would need an explicit reviewed
per-field schema and binds that never accept identity, scope, URLs, or
permissions from model input. Arbitrary app/connector queries, mutations,
approval tools, and selected profiles are not enabled by this change.
Unmatched or heavier work is still handed off to durable chat.

For a custom manifest configured through `INTEGRAL_TOOL_MANIFEST`, prepare a
new file, preserve the original, and review the semantic diff before pointing
the environment setting at the new file. From the source checkout with
PyYAML installed:

```sh
python backend/scripts/migrate_voice_quick_read_manifest.py old.yaml migrated.yaml
```

The utility rewrites only the nested voice metadata key, rejects mixed
spellings, and refuses to overwrite either file. It serializes YAML, so
comments and formatting are not copied. The runtime still validates the
new manifest with its existing strict schema and reviewed route catalogue;
no access policy or relation-label rule is changed. Review the new file in
a disposable environment before switching the live configuration.

Provider tool summaries record fixed categories and counts only. They do not
record names returned by the tools, requests, transcripts, or identifiers.

### Durable continuation boundary

The server-side continuation adapter supports one explicit next request in the
normal chat follow-up queue, or an explicit refinement of the current, still
steerable voice-origin task. It does not change a typed worker's permissions,
implicitly convert a new request into a refinement, or replay a previous task.
A queued receipt is not a running or completed task. An accepted refinement is
not proof a worker applied it. Following an interrupted task, the normal
review-and-resume rule still governs the queue.

This adapter is for the default workspace assistant. Selected staff profiles use
a different execution path, so continuing work there requires separate profile
revision and steering support. Realtime voice does not advertise those tools or
their legacy aliases for selected profiles; an attempted continuation is
reported as unavailable without starting or editing another task. The default
assistant uses distinct commands for an explicit next task and a correction to
its current voice request. Diagnostics count requests and confirmed dispositions
without recording spoken content. Observer or deployment wiring must explicitly
opt in. Before a rollback to a build without this storage contract, disable
new voice continuation intake and finish or dismiss pending spoken follow-ups
in the supported build. Older workers reject the encrypted voice-marked queue
instead of stripping its no-voice-approval provenance.

## Invariants preserved

- I-GRAPH-01/02: choices live in a singleton WorkspaceModelConfiguration node
  attached to Workspace by HAS_MODEL_CONFIGURATION; scalar rebuild cursors are
  Object work records. Root validation, transactional creation and workspace
  deletion cleanup preserve graph reachability. Ordinary Workspace saves cannot
  restore stale model selections, and general workspace exports carry no private
  provider references.
- I-CRUD-01 and I-SUBSTRATE-01/I-EXT-01: service-layer mutations, domain-neutral
  configuration and existing authenticated, backend-authoritative scope resolution.
- I-RET-01..05: existing audience, query boundary, source, deletion and tag-only
  rules remain authoritative; provider embedding does not grant data access.
- I-RET-06/07: isolated spaces, durable intent, fenced publication, revision-bound
  owner configuration, transactional audit intent and truthful coverage.

## Native protocol references

- [OpenAI embeddings](https://developers.openai.com/api/reference/resources/embeddings/methods/create)
- [OpenRouter embeddings](https://openrouter.ai/docs/api_reference/embeddings)
- [Ollama embeddings](https://docs.ollama.com/api/embed)
