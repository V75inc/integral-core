# Run and deploy Integral

Choose a source checkout, a locally built wheel, or a container image deliberately. Record its revision and artifact identity. The repository's package version does not prove publication or production qualification.

## Single-command local installation

`integral up` manages a private PostgreSQL database, Core API and packaged UI on loopback. `integral status`, `logs`, `stop`, `backup`, `restore` and `upgrade` manage its lifecycle. See the [local installation guide](LOCAL_INSTALLATION.md) for source preview, persistent storage, recovery and client contract. This launcher is for a personal local installation; hosted deployment follows the production setup below.

## Local container stack

The root Compose file starts a Core-only API, web UI, PostgreSQL, and persistent file storage. It is a local/demo configuration: database credentials and published ports must be changed before wider exposure.

From the repository root:

```bash
./scripts/bootstrap_env.sh .env .env.example
docker compose up --build -d
docker compose ps
```

Both local Compose files run `storage-init` before starting the API. This
one-time maintenance process provisions the release-reviewed catalog on an
empty database and retains the initial plan in a named volume. On later
starts it verifies the existing catalog and serving login. The API uses
`integral_runtime`, a restricted PostgreSQL role, with
`JVSPATIAL_POSTGRES_INDEX_CREATION=managed` and
`JVSPATIAL_AUTO_CREATE_INDEXES=false`. These settings are pinned in the
local Compose files. Automatic index creation is also disabled by the native
launcher. Required integrity is verified independently before serving.
Re-run bootstrap on an older environment file to generate the missing
`INTEGRAL_LOCAL_POSTGRES_RUNTIME_PASSWORD`; existing secrets remain intact.

### Existing local databases without a catalog

If setup reports `Managed index catalog is not provisioned` or the init
container reports that existing storage needs review, retain the PostgreSQL
and file volumes and all original encryption keys. The init service refuses
to automatically migrate populated databases.

Stop the local API and web containers, verify a restorable database and
attachment backup, and build the exact intended API and maintenance images:

```bash
./scripts/bootstrap_env.sh .env .env.example
docker compose stop api web
docker compose up -d db
docker compose build api storage-init
```

Use the maintenance container to plan the catalog transition. Choose explicit
budgets appropriate to this database from the
[governed index procedure](../backend/governed-indexes.md#operator-commands).
For a small local development database, an example plan is:

```bash
docker compose run --rm storage-init python -m app.cli indexes plan \
  --output /data/reviewed-index-plan.json --runtime-role integral_runtime \
  --max-indexes 600 --max-index-bytes 2000000000 --max-build-bytes 3000000000
```

Inspect the saved artifact with
`docker compose run --rm storage-init cat /data/reviewed-index-plan.json`
and qualify it on a disposable restored copy. No removal is requested by this
command. Before applying an approved plan, connect to the local PostgreSQL
owner using `docker compose exec db psql -U integral -d integral`. If the
restricted serving role does not already exist, create it:

```sql
CREATE ROLE integral_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
\password integral_runtime
```

At PostgreSQL's private password prompt, use the generated
`INTEGRAL_LOCAL_POSTGRES_RUNTIME_PASSWORD` from the local environment file.
If the role already exists, retain its matching original credential. Exit psql
with `\q`. Supply the exact independently reviewed plan hash to the maintenance
command and then recreate the serving containers:

```bash
docker compose run --rm storage-init python -m app.cli indexes apply \
  --plan /data/reviewed-index-plan.json --approved-hash REVIEWED_SHA256
docker compose up -d --force-recreate api web
```

The same sequence applies to `docker-compose.local.yml` by adding
`-f docker-compose.local.yml` to each Compose invocation and using
`.env.docker.example` on initial bootstrap. A failed plan, mismatched
credential or missing catalog keeps the API unavailable. Resolve the
specific maintenance error before serving. Existing indexes are preserved;
retirement requires separate measured evidence and approval.

The bootstrap creates the missing environment file and replaces recognized secret placeholders. Keep generated keys private and stable for the deployment. Review non-secret model, origin, and storage settings separately. Compose requires an operator-provided JWT signing key and OAuth encryption key; it supplies no JWT fallback.

Default host ports are web 9006, API 4000, and PostgreSQL 5433. Use loopback bindings or a reviewed override for local-only access. The file has a fixed database container name, so use a separate override when operating multiple installations on one host.

```bash
curl --fail http://localhost:4000/health
```

A healthy API is only the first check. Sign up or sign in, create a record, reload it, inspect a relation or file, and exercise the provider configuration you intend to use. A configured chat model does not qualify browser voice or channel delivery; verify the intended provider, microphone, authorized visitor host and designated test destination separately. The [Core source checkpoint](RELEASE_QUALIFICATION.md) records the merged developer preview, not a hosted deployment. See [qualification](QUALIFICATION.md).

## Source development

```bash
cd backend
uv sync --frozen --extra dev --extra test
.venv/bin/python -m app.main
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Use Python 3.11.5 or later. The frontend toolchain's Node engine requirement applies. Source development normally uses Vite's proxy to port 4000. Configure the appropriate development environment explicitly; `DEBUG` is false by default.

## Packaged distribution

A Core wheel contains the web interface and CLI. Install the exact reviewed wheel, use `integral init` to create a distribution directory, and inspect `integral web --help` for supported serving options. An initialization without `--slug` leaves `integral-apps/` empty. An App package root is configured with `INTEGRAL_PACKAGE_PATHS`.

Do not replace the frozen source lock with an unrestricted extra package index. Runtime dependencies resolve from PyPI, including the built-in native harness. Choose release artifacts from the reviewed release lane rather than inferring a publication from source metadata.

### API image dependency verification

The image builder syncs production dependencies from the hashed backend lock
and installs the local SDK and Core without resolving dependencies again.
Registry qualification compares both installed package versions with the
manifests at the source revision. Run package consistency checks in the image
with `/opt/venv/bin/uv pip check --python /opt/venv/bin/python`.

## Production setup

Provision a qualified PostgreSQL deployment and persistent file storage. Keep `DEBUG=false`, `TESTING` unset, and rate limiting active. Start with one worker until the intended shared-state and browser journeys are qualified.

Session-mode graph connections default to PostgreSQL custom prepared plans via
the standard DSN startup `options` setting. This avoids the repeated-read latency
cliff observed on the 100K fixture, at the cost of planning each execution.
Qualify CPU and latency on the intended workload. Use
`INTEGRAL_POSTGRES_PLAN_CACHE_MODE=auto` for PostgreSQL's adaptive choice.
Explicit DSN `options` or `plan_cache_mode` remain authoritative; transaction
poolers receive no new session option. See the backend's governed-read
performance qualification instructions for the isolated scale gate.

The optional exact-count projection covers one configured Track per PostgreSQL
schema. Use a Core build with projection support in its jvspatial dependency.
Set `ENTRY_COUNT_PROJECTION_TRACK_ID` to the target Track ID. In a maintenance
window, run the following inside the configured Core environment. Backfill
holds a write fence on the source tables until publication commits.

```bash
python - <<'PY'
import asyncio
import app.main
from app.config import settings
from app.services.entry_access_projection import configure_entry_count_projection

async def main():
    track_id = settings.ENTRY_COUNT_PROJECTION_TRACK_ID.strip()
    if not track_id or not await configure_entry_count_projection(track_id, rebuild=True):
        raise SystemExit("Configure a Track and a PostgreSQL adapter with projection support")

asyncio.run(main())
PY
```

Workers attach on startup. Core still evaluates live access before and after
counting. Other Tracks, unsupported filters, and invalidated projections use
the native count path. To roll back, call
`await get_default_context().database.invalidate_graph_binding_projection()`
from the configured Core environment. This unpublishes the projection across
workers and stops its maintenance. Remove the environment setting on the next
restart.

Set `ENTRY_SHARED_CREATE_ENABLED=true` for a controlled PostgreSQL rollout of
shared authorization admission for ordinary Entry creates on standalone Tracks.
The create transaction locks the current Track, EntryType, and attached schema
rows. It retries with exclusive admission if the current Track has an App
parent, needs schema materialization, has custom fields, or has save hooks.
Leave the setting unset for the default exclusive create path.

Provide JWT, OAuth, and model-credential encryption keys through a secret manager. Configure public URL, allowed origins, reverse proxy, TLS, CSP, email delivery, provider policy, retention, and a real attachment scanner as required. Core-only boot does not disable the resident or agentive layer.

Mailbox verification and password recovery use the platform's `EMAIL_PROVIDER`,
not an individual workspace's email credentials. Configure `resend` with
`RESEND_API_KEY` or `sendgrid` with `SENDGRID_API_KEY`, plus the verified sender
in `EMAIL_FROM`. Console mail is an explicit `DEBUG=true` preview only; a
production console or unknown provider reports delivery failure rather than
claiming mail was sent or logging a verification code. Confirm provider
acceptance and actual mailbox arrival separately during deployment smoke.
Authenticated verification resend has a 60-second cooldown. A failed resend
retains a previous unexpired code and reports a safe delivery error; it does
not return a success notice merely because a code already exists.

The durable work runtime fails closed when required transaction/CAS APIs or indexes are unavailable. Mongo is not a qualified production work store; JSON/SQLite are development stores with single-worker limitations. Native chat uses durable WorkItems by default and requires PostgreSQL transaction/CAS support. `INTEGRAL_NATIVE_DURABLE_CHAT_ENABLED=false` opts out to legacy request-bound turns, which do not survive browser disconnects or process restarts.

Review App trust tiers and signature policy before loading packages with Python. Configure host extensions deliberately; do not import commercial App logic into Core.

## Search rollout and recovery

For pgvector retrieval, provision the `vector` extension and a deployment role
allowed to create the passage table and profile indexes. Bake or persist the
configured local ONNX model cache; a chat provider credential does not configure
embeddings. Apply the [retrieval settings](CONFIGURATION.md#indexing-and-retrieval)
and restart. Primary writes queue durable work while bounded reconciliation
covers existing records; the legacy single-vector backfill script is not a
passage migration.

For a representative authorized Track, inspect
`GET /api/tracks/{id}/search-index` in its bound workspace. Verify encoder and
store readiness, pending/failed work and current-source coverage. Coverage over
1000 sources/jobs is explicitly truncated; do not treat it as proof of whole-site
completion. Request `POST /api/tracks/{id}/search-index/reindex` to repair or force
a rebuild, then inspect status and retrieve a saved paraphrase plus an exact
identifier. Check the cited record and test revoked access separately.

A model/profile change starts a separate build while queries pin the serving
profile. Activation requires verified source coverage and committed-intent
catch-up. Continuing calls to a previous provider requires explicit consent;
without it, the existing authorized projection can still serve keyword matches.
Use Settings → AI Models → Embeddings to inspect serving/building progress and
cancel a pending change. Cancellation rechecks the current owner, revision and
provider authority; it is not qualified rollback to an arbitrary old snapshot.

Old profile rows are retained and are not vectors for a different model. Track
their storage cost; no automatic old-profile pruning is promised. Semantic
outages retain the independent keyword path where available, with a retry
cooldown. Failed indexing jobs retry;
correct the deployment or source error and inspect coverage again. Keep the
canonical graph and its index intent in backups. Restored or missing derived
passages can be rebuilt from that graph. See the
[indexing guide](../backend/semantic-indexing.md) for lifecycle details and the
[qualification procedure](QUALIFICATION.md#retrieval-qualification) before promotion.

### Upgrading an existing search deployment

Back up the canonical graph, attachment bytes and required encryption keys before
changing the pinned artifact. Preserve existing model selections and identifiers;
do not delete data or reseed a workspace to refresh a derived index. Verify the
installed Core version in Settings → About after upgrading.

Existing attachment-free fingerprints remain compatible. For attachment-enabled
Tracks, inspect the current `search_index.attachments` selection and coverage.
Use a permitted attachment's metadata panel → Reprocess when existing document
text or image observations need regeneration, then verify a file-specific search
and open its cited Entry. A Track reindex rebuilds the selected projection; it
does not substitute for extracting missing file content. Enabling image analysis
does not itself process every existing file or establish complete coverage.

Automatic image analysis requires PostgreSQL passage storage, transactional work
and a configured vision-capable model. Review Settings → AI Models → Images and
documents before processing a populated workspace: analysis can send image
content to its configured provider. Confirm the deployment and workspace policy,
provider budget and [attachment limits](../backend/attachment-agent-contract.md).
No OCR is used; image-only document pages and audio/video content remain outside
the indexed-content coverage. Validate restore and resource/relevance targets
separately before production promotion.

## Backup and restore

Back up the graph database and attachment bytes as one recoverable deployment. Preserve encryption keys securely; database backups alone cannot decrypt records if their keys are lost. Treat session retention, product transcripts, audit records, and commercial usage retention separately.

Restore into an isolated environment first. Verify user access, records, relations, files, App definitions, and any enabled durable work. A volume existing on disk is not evidence that a restore can recover the application.

`scripts/pg_backup.sh` produces a verified logical archive. Use
`scripts/pg_restore.sh ARCHIVE --drill` for an isolated count/identity rehearsal,
or `--into DATABASE` for a separately created copy. Any nonzero `pg_restore`
exit fails the restore immediately, even if counts could match. An explicit
target can contain partial data after an error; successful diagnostics do not
override the failed restore. Drill scratch databases are removed on exit.

The encrypted-state restore contract is an explicit integration gate. Set
`INTEGRAL_TEST_POSTGRES_DSN` to a **disposable PostgreSQL server**: the test
fixtures create/reset their `integral_test` database. With Docker available,
run from `backend/`:

```bash
INTEGRAL_TEST_DB=postgres INTEGRAL_TEST_RESTORE=1 \
  .venv/bin/python -m pytest tests/contract/test_checkpoint_restore_postgres.py
```

The client container must reach that server. Set `INTEGRAL_RESTORE_CLIENT_HOST`
when its host name differs inside Docker, and `PGDUMP_DOCKER_IMAGE` when a
different PostgreSQL client major version is required. This gate backs up
test-only encrypted snapshots, recovery manifests, a synthetic credential,
and a marked mandate reservation. A fresh process reads the restored copy,
rejects foreign scope and wrong keys, and settles the restored hold once when
a synthetic definitive receipt arrives. The source hold remains reserved.
The same gate copies an isolated local attachment store alongside the graph
backup. The restored conversation can read the generated file with the same
digest and media type. A foreign workspace principal is refused, and removing
the file from the restored store leaves the source intact and causes restored
review to fail closed. The scratch drill verifies graph counts and record
identities. Object-store backup, consistency under concurrent writes,
session invalidation, live provider credentials, and automatic continuation
of interrupted production runs require separate qualification.

## Upgrade

Build and identify the candidate, run source and artifact gates, back up, and review migrations and dependency changes. Deploy the exact candidate to a test environment. Check schema transition status and supported recovery before promotion.

For a failed upgrade, inspect the schema and effect state before reverting an image. A schema migration or external effect may make a blind rollback unsafe. Reconcile pending work and use the reviewed restore or compatibility path.

### Concurrent account bootstrap and existing duplicates

On PostgreSQL, Core account creation and configured admin bootstrap share a
transaction-scoped logical lock. Bootstrap commits the AuthUser, rooted graph
profile and personal workspace together. Another serving process must observe
that completed identity rather than create an independent account. A lock wait
is bounded to 30 seconds; unavailable admission fails instead of reporting
readiness. Nontransactional development stores have process-local ordering only;
this is not a multi-process identity guarantee for those adapters.

The pinned framework does not provide atomic admin bootstrap or a unique email
constraint. Core's cooperating creation paths use its public transaction and
advisory-lock facilities; arbitrary direct database writers and restored data
still require validation. No email index or automatic deduplication migration is
introduced. Missing graph registries, exact-email duplicates and ambiguous or
malformed graph profiles for the selected bootstrap principal refuse startup.
Public login refuses an ambiguous email
with the ordinary invalid-credentials response rather than choosing a row.

For an affected store, stop every API and background worker and retain a verified
cold database/file/key backup before any repair. Record all matching AuthUser
IDs, graph profile/workspace IDs, current authority and owned record/attachment
evidence. The operator must identify the intended principal from trusted
pre-incident identity or ownership evidence; query order or creation time alone
is insufficient. Never delete one identity, reassign its graph edges, or merge
its workspaces to make login succeed.

An explicitly reviewed offline repair may retain the chosen account's existing
ID, credentials and graph, and quarantine a confirmed duplicate by its exact ID:
assign a distinct non-deliverable recovery email and set that account inactive.
Use the current-state conditional authentication context inside
`account_creation_scope`; do not issue a whole-object stale save or bypass
authentication through an HTTP endpoint. Retain both principals and all graph,
record, attachment and credential rows. The inactive account's tokens must be
refused. This is a deliberate operator recovery action, not an automatic
startup operation or a general-purpose merge command. Preserve the original
backup for rollback; do not apply a guessed identity choice to live data.

Before resuming service, repeat bootstrap and login using a fresh process,
verify that the chosen principal/profile/workspace IDs remain stable, confirm
record access and attachment hashes, and verify that the quarantined principal
cannot authenticate. The PostgreSQL bootstrap regression covers a synthetic
reviewed quarantine and unchanged graphs; each affected deployed store still
needs its own reviewed identity choice and recovery acceptance.

## jvspatial compatibility release gate

Current metadata pins `jvspatial==0.2.10` and `pydantic-ai-harness[skills]==0.59.0`. Use `uv sync --frozen --extra dev --extra test`. Run `make verify`, the clean wheel gate, Core-only checks, and relevant PostgreSQL contracts.

jvspatial 0.2.4 keeps shallow node deletion within the selected node and its incident edges. Qualify App deletion with nested comments and linked content through both the manual dialog and chat approval. Verify atomic graph cleanup and execution receipts, retained shared resources, rollback on failure, and refusal of malformed discussion graphs.

When repairing duplicate UserModelCredential records, query through `GraphContext.find` before creating a unique index. Test with actual duplicates, then verify the repaired index rejects another duplicate. Production OAuth requires `JVSPATIAL_OAUTH_KEY_ENCRYPTION_KEY`. `RATE_LIMIT_DISABLED=1` bypass is restricted to pytest or DEBUG; it does not justify removing the production auth cap.

Continue with [configuration](CONFIGURATION.md), [security](SECURITY.md), [signing](OPERATIONAL_MODEL_SIGNING.md), and [qualification](QUALIFICATION.md).

## Session renewal policy

The web SPA keeps its access token in tab memory and renews through a host-only
Secure, HttpOnly, SameSite=Strict cookie. Serve the SPA and API over HTTPS on
the same site, or proxy the API through the SPA origin. For split origins,
configure the exact frontend origin and enable credentialed CORS for the
browser-session header. Browsers upgrading from persistent tokens sign in once.
A reload of an active renewable session performs a normal refresh exchange.
An access-only session requires sign-in after a reload. Desktop host sessions
and native API clients retain their existing authentication contracts.

See [Session policy](SESSION_POLICY.md) for deployment timeout settings, longer
defaults, renewal behavior, and the distinction between the browser idle lock and
server token validity.

### Chat concurrency and model profile ceilings

`INTEGRAL_CHAT_WORKERS` controls the bounded durable chat worker pool (default 4,
range 1–16 per API process). Independent conversations can execute concurrently;
per-thread admission and work leases still serialize a conversation. Account for
replica count, provider rate limits and local-model capacity when setting this.

Platform administrators can lower installation-wide native chat limits in **Settings → AI Models → Deployment Limits** without restarting workers. Model profiles can tighten them further. Keep the same host ceilings on every API server and worker. The tool-call ceiling is 32. The other host ceilings come from `INTEGRAL_NATIVE_TURN_REQUEST_LIMIT`,
`INTEGRAL_NATIVE_TURN_TOKEN_LIMIT`, `INTEGRAL_HARNESS_CHAT_TURN_TIMEOUT_SECONDS`,
`INTEGRAL_NATIVE_MODEL_REQUEST_TIMEOUT_SECONDS` and
`INTEGRAL_NATIVE_MODEL_IDLE_TIMEOUT_SECONDS`. Unset profile values inherit defaults.
See [AI model configuration](../backend/model-credentials-byok.md)
for migration, routing, metrics and measurement limits.

### Optional native light/heavy model roles

Single-model execution remains the default. Workspace owners can opt into Automatic
routing in **Settings → AI Models → Configure routing**, selecting an owned Light
profile and the default Main/heavy profile. Providers and reasoning settings remain
independent; both models share the effective turn limits and existing approval policy.

For deployment-managed models, set `INTEGRAL_NATIVE_ROUTING_MODE=light_heavy` and
`INTEGRAL_NATIVE_LIGHT_MODEL=provider/model`; `INTEGRAL_NATIVE_MODEL` remains Main/heavy.
Optional `INTEGRAL_NATIVE_LIGHT_MODEL_SETTINGS` and
`INTEGRAL_NATIVE_HEAVY_MODEL_SETTINGS` are typed JSON objects using the same bounded
settings contract as profiles. Reasoning controls must be supported by that model.
Update `INTEGRAL_NATIVE_CREDENTIAL_REF` when rotating operator credentials. Strict BYOK
never falls back to deployment models. See the [routing contract](../backend/model-credentials-byok.md#single-or-automatic-routing)
for admission, recovery, measurement limitations and rollback to Single model.

The AI Models page shows deployment roles and their validated tuning as read-only
server-managed settings. ENV keys are not copied into personal Providers. Under
`hybrid`, a usable owner BYOK profile takes precedence; `byo_strict` requires it.

### Entry-read mandate canary

Leave Entry-read mandate execution disabled until the canary workspace and reviewed model route are ready. Set `INTEGRAL_MANDATE_ENTRY_EXECUTION_ENABLED=true` and set `INTEGRAL_MANDATE_ENTRY_WORKSPACE_ALLOWLIST` to a JSON array of exact workspace IDs. Apply the same configuration on all API replicas. An empty array admits no work.

During an upgrade from a release that only recognizes the deployment switch,
keep that switch off on every API replica until all replicas support the
workspace allowlist. Turn it off before rolling back to such a release.
Older replicas can otherwise admit work in an excluded workspace. Keep
receipt recovery running while the replicas change.

Check the following on the release candidate before expanding the allowlist.

1. Open an owned native conversation in the canary workspace. Use a disposable Entry to propose, approve, and run a mandate. Verify the review pins the Entry revision and the result appears in the same private conversation.
2. In an excluded workspace, verify the structured proposal form is absent and direct proposal and Run requests are refused. Existing reviews remain readable by their owners.
3. Exercise Stop on queued work and during execution. Verify that a stop accepted before publication prevents a private result. Restart an isolated worker with an outstanding dispatch intent and verify that recovery does not repeat the request.
4. Verify accounting separately from work status. An undispatched terminal reservation can be released. A marked request with unknown provider cost retains its reservation until definitive evidence arrives.

To stop new admissions, remove the workspace from the allowlist or turn off the deployment switch across all API replicas. An admitted mandate may still run. Use the review's Stop control for specific queued or running work, and leave recovery enabled so it can finish cancellation and reconcile receipts. Keep ordinary chat available and preserve the work and accounting records during rollback.

See the [work mandate contract](../backend/work-mandate-contract.md) for the review and accounting boundaries.

### Workspace email providers

Native workspace SMTP/Resend/SendGrid setup, platform environment variables,
public signed webhooks, queue behavior and the explicit legacy migration are
specified in [workspace email](../platform/workspace-email.md). Configure a real
platform provider for account recovery; console delivery is DEBUG-only. Run the
migration before upgrading existing Business Email Log configuration surfaces.

## Independent event delivery

Deploy the same Core artifact as `integral worker events` beside the API. Configure the same prime/logging PostgreSQL stores and monitor heartbeat, pending age and dead letters. See [the event-worker contract](../backend/event-worker.md); audit/feed visibility is eventual after record saves.

## Governed physical storage

PostgreSQL API and ordinary workers use verify-only managed storage with a
versioned catalog, reviewed provisioning artifacts and separate runtime roles.
See [governed index lifecycle](../backend/governed-indexes.md) for commands, ownership, recovery and
qualification. Transitional `constraints` configuration is not the final boundary.

Existing native desktop homes use the separate
[offline native storage upgrade](NATIVE-STORAGE-UPGRADES.md) command with an
exact wheel, whole-file approval and retained cold snapshot. Ordinary startup
does not migrate a populated legacy database automatically.

### Request logging

The packaged API, local web proxy, and nginx access logs omit URL queries.
Configure any external ingress and telemetry exporters to omit query parameters
and referrers before recording requests. Signed attachment URLs grant access
until expiry.
