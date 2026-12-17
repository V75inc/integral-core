# Your own Integral, with one command

Once the release containing this launcher and its dependencies is published to PyPI, the discovery command is:

```bash
uvx --python 3.12 --from integral-core integral up
```

With an installed package, run `integral up`. It prepares a private PostgreSQL database, starts Core, its durable event worker and packaged web interface, waits for them to be ready, and opens your browser. There is no separate Docker, database, Node, or frontend setup. The initial download requires internet access; later launches reuse the installed environments. AI provider access is configured separately in Settings → AI Models.

This checkout implements the launcher. Its version number alone does not establish a public package release. Use a reviewed Core wheel until the stable publication lane is ready. Runtime dependencies resolve from PyPI; no companion agent package is required.

## First launch

Integral AI is built in and selected automatically. No harness flag, agent identifier, companion package, or agent YAML is required. Create your account, open Settings → AI Models, and connect a provider/model. Choose Ollama Cloud and save its key to use the cloud endpoint automatically. Choose Ollama Local for a daemon on the backend machine; no cloud API key is needed. The daemon endpoint comes from the server's `OLLAMA_API_BASE`, defaulting to `http://localhost:11434`. A server can instead supply `INTEGRAL_NATIVE_MODEL=provider/model` and the corresponding provider credentials in `settings.env`. Without a model, Core still starts normally and directs chat users to model setup. It never switches harnesses.

## Try this checkout

Build the UI once, then use the source environment:

```bash
uv sync --directory backend --frozen --extra dev --extra test
./.ci/bundle_web_assets.sh
backend/.venv/bin/integral up
```

Use `Scripts/integral.exe` on Windows. The web interface prefers port 9006 and the API prefers 4000. The selected ports are retained across restarts when available. Occupied ports are handled automatically; `integral status` shows the actual addresses. Services bind to this computer's loopback interface. The API uses real authentication, PostgreSQL transactions and indexes, active rate limits, and `DEBUG=false`.

### Optional first-run administrator

On a **new** managed installation, an operator can provide a private file containing `ADMIN_EMAIL`, `ADMIN_PASSWORD` (at least 12 characters), and optional `ADMIN_NAME`:

```bash
integral up --home /absolute/path/to/new-home --admin-env /private/path/admin.env
```

Use literal values and protect the file. The launcher preserves an existing administrator; this is not a password-reset or data migration mechanism. See [configuration](CONFIGURATION.md#managed-local-installations).

## Everyday commands

| Command | What happens |
| --- | --- |
| `integral up` | Start once, or reopen the existing installation. |
| `integral up --no-open --json` | Start without opening a browser; return a machine-readable descriptor. |
| `integral status` | Show whether the installation is ready, starting, or stopped. |
| `integral logs --follow` | Follow the API log; select `--service events`, `web`, `database`, or `supervisor` when needed. |
| `integral stop` | Stop owned processes and preserve data and keys. |
| `integral backup --output /safe/place/integral.tar.gz` | Stop and write a consistent private backup; leave Integral stopped. |
| `integral restore /safe/place/integral.tar.gz --home /empty/directory` | Restore into an empty installation directory. |
| `integral upgrade --version VERSION` | Install the chosen release separately, make a backup, and start it. |

Run `integral --help` for the command list and `integral COMMAND --help` for options. `--json` is available on every lifecycle command except `logs`. To request a web port, use `integral up --port 9006`; to inspect recent output without following it, use `integral logs --service api --lines 100`.

Every lifecycle command accepts `--home`. `INTEGRAL_HOME` also selects a data directory. Defaults are `~/Library/Application Support/Integral/Core` on macOS, `%LOCALAPPDATA%/Integral/Core` on Windows, and `$XDG_DATA_HOME/integral` (or `~/.local/share/integral`) on Linux. Data lives independently of uv's disposable tool environments. Repeated launches retain the same identity and encryption keys.

Use `integral up --apps /absolute/path/integral-apps` to discover external Apps. Core remembers this path for later launches. App discovery does not grant commercial entitlements or install Apps into a workspace. When an App path is selected, the launcher also includes its sibling `integral-connectors/` directory; additional reviewed connector directories can be configured in private `settings.env` using comma-separated `INTEGRAL_CONNECTOR_PATHS`. See [connector packages](../platform/connector-extension-v1.md) for discovery and admission. A catalogue definition does not start or publish a channel. `integral init` remains the package-authoring command, and `integral web` remains available for connecting a packaged UI to an independently managed API.

Private operator settings may be placed in the installation's `settings.env`. The launcher keeps storage, signing keys, loopback addresses, real auth, and production-mode flags authoritative. It loads this file explicitly rather than importing a source checkout's `.env`. Keep this directory private. Malformed or duplicate assignments in `settings.env` are rejected with their line number before startup; existing keys are preserved. Use one `NAME=value` assignment per setting.

Managed installations also exclude model settings, provider keys, admin bootstrap
credentials and other application settings inherited from a terminal or desktop
process. Configure a model in Settings → AI Models, or place intentional server
settings in this installation's `settings.env`, then stop and restart it. System
paths, locale, proxy and certificate settings remain available. Hosted API and
Docker deployments continue to use their explicit deployment environment.

For `${NAME}` references in `settings.env`, define `NAME` earlier in the same file
or use `${NAME:-default}`. System variables such as `${HOME}` are available;
provider keys from the launching process are not. Missing references produce a
line-numbered setup error rather than silently becoming empty credentials. Test
authentication flags are rejected in managed settings.

## Outbound email on local installations

Managed installations do not send external email by default. For workspace
invitations, notifications and App messages, open **Settings → Workspace →
Email**, save a Resend, SendGrid or SMTP draft, send an intentional test to
an address you control, confirm mailbox arrival, then activate the tested
revision. Delivery history distinguishes queueing, provider acceptance and
delivery when tracking is available.

Account verification and recovery require a separate platform provider in the
installation's private `settings.env`. Set `EMAIL_PROVIDER` to `resend`,
`sendgrid` or `smtp`, `EMAIL_FROM` to a verified sender, and the corresponding
`RESEND_API_KEY`, `SENDGRID_API_KEY` or SMTP settings. The full configuration
reference is [Workspace email](../platform/workspace-email.md). Stop and restart
the installation to load changes. Credentials from the launching terminal or
another installation are deliberately excluded.

An absent or invalid provider is not a successful send. Console remains a
non-delivering default for managed installations: production-mode settings stay
in force. Configuration readiness does not prove that the provider accepted or
delivered a message. For remote recipients, note that local application links
point to the local machine; do not expose a loopback installation just to make
them accessible.

## Authoring and client builds

The managed launcher and App authoring commands serve different stages of development:

| Command | Purpose |
| --- | --- |
| `integral init ./my-distro` | Create a blank distro with `.env`, a README, and an empty `integral-apps/` directory. |
| `integral init ./my-distro --slug my-app --name "My App"` | Also scaffold an App package. |
| `integral up --apps ./my-distro/integral-apps` | Run a managed installation that discovers those App definitions. |
| `integral web ./my-distro --api http://127.0.0.1:4000` | Serve the packaged UI against an API you already operate. |
| `integral export-web --output ./workspace-assets` | Export the packaged UI into a directory that does not yet exist, for a client build. |

`init --force` permits overwriting generated files. `web` accepts `--host` and `--port`; when `--api` is omitted, it reads the distro's `JVSPATIAL_PORT`, falling back to port 4000. Neither `web` nor `export-web` provisions a database or starts an API. Continue with the [App quickstart](../developer/quickstart.md) for package structure and extension contracts.

For independently managed services, run `integral worker events` alongside the
API and web processes, using the same Python environment, database and application
configuration. The generated distro README includes a three-terminal example.
Without the worker, durable events are not delivered and agent writes may not
refresh open views. Managed `integral up` starts this worker automatically; inspect
its output with `integral logs --service events --lines 100`.
Startup checks for a fresh heartbeat from the current worker. `integral worker events --check` also checks delivery health, so a retained dead letter can report degraded health without preventing startup. Inspect and reconcile failed deliveries explicitly; startup does not discard or replay them.

## Backups and upgrades

A backup contains PostgreSQL data, uploaded files, discovered App definitions, operator settings and encryption keys. It excludes disposable Python environments and lifecycle state. The archive contains private credentials and should be stored accordingly. Existing backup files are never overwritten. Symbolic links are refused rather than producing an incomplete portable backup.

These are cold physical PostgreSQL backups for the same operating system, architecture and bundled PostgreSQL version. They are not a cross-platform migration format. Restore into an empty directory with the compatible Core release, run `integral up --home /restored/directory`, and verify records, files and access before using it as your active installation. Restore retains installation identity and keys but does not retain an old machine's Python executable or external App path.

For a local release candidate:

```bash
integral upgrade --wheel /artifacts/integral_core-VERSION-py3-none-any.whl
```

The reviewed Core wheel contains its native harness binding and skills; normal dependencies resolve from PyPI. A successful upgrade selects its isolated interpreter for subsequent launches. A failed candidate leaves the pre-upgrade backup available; use the previous release to restore into a fresh directory. Core does not blindly roll back a database that may have undergone migrations.

For a legacy `desktop_single_user` home without managed serving credentials,
follow the reviewed [offline native storage upgrade](NATIVE-STORAGE-UPGRADES.md)
while the runtime is stopped. Retain the matching previous wheel and a verified
whole-home cold snapshot. This explicit adoption step is not a normal-startup
migration; an already managed home requires a separately reviewed catalog upgrade.
Hosted database operators instead use the `integral indexes` plan/apply workflow.

Track icon choices use an additive `icon_overridden` field; existing records
need no reset or bulk rewrite. The field preserves an explicit Dot choice when
package defaults are reapplied. Older Core versions can read the visible icon,
but their whole-record writes can discard this new marker. A rollback that must
preserve those choices therefore uses the matching pre-upgrade snapshot in a
fresh directory, rather than running old writers against the upgraded store.

## Runtime and client contract

The CLI's JSON descriptor has `contract_version: 1`, installation identity, state, home, API and web URLs, version, supervisor PID and process creation time, database kind, `default_harness_provider_id: integral_native`, and `harness_provider_id` for the running supervisor. It contains no tokens or encryption keys. `up` also returns `started`, determined while holding the installation lock. Clients wait for `state: ready`, consume `web_url`, and claim shutdown ownership only when `started` is true. Pass both `--if-pid` and `--if-created` to `stop` to avoid shutting down a replacement supervisor.

Core owns the database helper, API, durable event worker, workspace and their supervisor. Lifecycle operations are locked per installation. PID checks include process creation time. A private authenticated readiness handshake verifies the served installation rather than trusting any process listening on a port.

Voice review uses an installed local browser voice where available. A macOS
host can synthesize the exact readback offline using its system speech tools.
For Linux wheel installations, install the system eSpeak NG package if the
browser lacks local voices. The Core runtime container includes that package.
No additional cloud text-to-speech credential is needed.

The PostgreSQL helper is pinned to pgserver 0.1.4 in a separate Python 3.12 environment. The helper has native wheels for macOS Intel/Apple Silicon, Linux x86-64, and Windows x86-64; that is not proof that the complete Core dependency set or client installer supports each platform. In particular, the pinned ONNX runtime dependency must be independently resolved and exercised on Intel macOS before advertising that target. Linux ARM and other architectures are not qualified by this launcher. First-launch provisioning and native installers must be tested on each advertised platform before release.

The Integral One desktop host owns Electron and its installers. It calls this public launcher contract and loads the same Core workspace over loopback HTTP; Core contains no Electron or commercial App imports. See [deployment](DEPLOY.md) for hosted environments and [qualification](QUALIFICATION.md) for the separate release gates.

The packaged workspace serves HTML with `Cache-Control: no-store`, so upgrades do not reuse an old interface that names removed JavaScript assets. Desktop hosts must avoid stale HTTP assets when opening an upgraded managed workspace; account settings and saved model configuration remain in the installation.
