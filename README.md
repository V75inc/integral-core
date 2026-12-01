# Integral

**Give people and AI a shared place to understand work, shape software, and act together.**

A decision lives in a conversation. Its supporting facts live in a spreadsheet. The work it creates lives in another application. An AI assistant can help with each piece, yet still struggle to carry the whole thing forward.

Integral brings those pieces into one connected operational environment. People and AI work with the same records, relationships, application definitions, and permissions. A team can start with a few notes, give its work a structure, and develop that structure into an App with views, tools, skills, and governed actions.

The result is software that can grow around the work it serves.

## Start here

- [Watch Integral in action](https://onintegral.ai/#launch-film) (1 min 36 sec). See project folders become applications and a team use connected records to choose its next projects.
- [Meet Integral](docs/product/INTRODUCTION.md): a plain-language introduction to the experience and its possibilities.
- [The Integral white paper](docs/product/WHITE_PAPER.md): the extended guide to the concept, substrate, layers, and architecture of generative software.
- [Use Integral](docs/user-guide/README.md): workspaces, Apps, records, views, sharing, AI, and approvals.
- [Build an App](docs/developer/quickstart.md): from a package manifest to an installed application.
- [App settings UI contract](docs/platform/app-settings-ui.md): all App-specific settings controls use the standard App settings dialog.
- [Explore the architecture](docs/product/ARCHITECTURE.md): implementation boundaries and current contracts.
- [Run Integral locally](docs/ops/LOCAL_INSTALLATION.md): the managed launcher, model setup, backups and upgrades.
- [Deploy Integral](docs/ops/DEPLOY.md): configuration, deployment and qualification.

## What you can do

**Organize connected work.** Apps and Tracks collect typed records, link related information, attach files, and support collaboration without creating a separate data island for every workflow.

**Shape the application.** Operational Models describe record types, fields, relationships, tags, views, and reusable composition. App packages can add declared queries, operations, skills, tools, extensions, and an App Home.

**Work with a resident AI.** Ask questions grounded in accessible information, prepare changes, and review proposed actions. The default resident uses Integral's Pydantic AI harness. Core governs identity, access, execution, approvals, transcripts, and receipts around that harness. Continue the same conversation by voice or text; review proposed changes inline and record decisions through the authenticated review. See the [user guide](docs/user-guide/README.md#11-review-proposed-changes).

**Find relevant knowledge.** PostgreSQL deployments can index selected record fields and retrieve short, cited passages through semantic and keyword search. Current access rules apply to every result. See [indexing and retrieval](docs/backend/semantic-indexing.md) for setup, coverage and limits.

**Connect agents and systems.** External agents use Integral's MCP surface. Connectors provide declared integration paths. Both remain subject to the relevant scope and policy; instructions alone cannot grant access.

**Keep applications separate from the foundation.** Core provides the domain-neutral substrate and extension contracts. Domain Apps, commercial packaging, pricing, checkout, and hosted offerings belong outside Core.

## Run your own Integral

With the launcher installed, run:

```bash
integral up
```

It starts a private PostgreSQL database, the API and the web interface, then opens your browser. Data and keys survive restarts. Use `integral status`, `logs`, `stop`, `backup`, `restore` and `upgrade` to manage it. The [local installation guide](docs/ops/LOCAL_INSTALLATION.md) covers the source preview, supported platforms and the future PyPI discovery command.

## Run from source

Integral is pre-1.0. Read the source version from `backend/pyproject.toml`; a repository version does not establish that a matching package has been published. Use the frozen lock for source development.

Prerequisites: Python 3.11.5 or later, [uv](https://docs.astral.sh/uv/), and Node.js 22.12+ in the 22.x line (or Node 20.19+ in the 20.x line, or 24+), compatible with both the locked Vite and Vitest versions. Use the project lockfiles. Python 3.12 is used for managed PostgreSQL provisioning.

```bash
uv sync --directory backend --frozen --extra dev --extra test
./.ci/bundle_web_assets.sh
backend/.venv/bin/integral up
```

The UI build needs Node only on the source checkout. An installed wheel already contains it. The launcher creates the local database and private keys, uses production-mode auth, and opens the workspace. The [development guide](docs/developer/CONTRIBUTING.md) covers running Vite while editing the frontend.

When the launcher release and its dependencies are published, `pip install integral-core` installs the console command. Until then, use the source preview or exact reviewed wheels as described in the [installation guide](docs/ops/LOCAL_INSTALLATION.md). `integral init` creates an external App distribution; without a slug it leaves `integral-apps/` empty. `integral web` can serve the packaged UI against an independently managed API.

For a local container stack:

```bash
./scripts/bootstrap_env.sh .env .env.example
docker compose up --build -d
```

The local Compose configuration provisions the
[reviewed storage catalog](docs/backend/governed-indexes.md#fresh-installs-and-recovery)
in a separate maintenance container and launches the API with a restricted
serving role and automatic index creation disabled. An existing database
without a catalog needs a reviewed migration before the API starts. See the
deployment runbook for preserving its volume.

The bootstrap generates private keys including `JVSPATIAL_JWT_SECRET_KEY`. Keep `.env` private and retain those keys across upgrades. Review configuration before exposing the installation; the [deployment runbook](docs/ops/DEPLOY.md) covers containers and hosted environments.

## How it fits together

```mermaid
flowchart TB
    People[People: views, records, conversation] --> Core
    Resident[Resident AI: selected harness] --> Core
    External[External agents: MCP] --> Core
    Packages[App packages: models, queries, operations, skills] --> Core
    Core[Core: scope, policy, graph services, execution, receipts] --> Graph[Connected knowledge graph]
    Core --> Stores[Persistence, files, transcripts, usage facts]
```

The backend uses Python, jvspatial, and FastAPI. The frontend uses React and TypeScript. Graph participants use rooted Nodes and explicit Edges; log-shaped records use Object persistence where appropriate. The [white paper](docs/product/WHITE_PAPER.md) explains why those choices matter.

## Development and quality

```bash
make verify
make verify-ci
make verify-core-only
```

`make verify` is the broad local gate. PR CI runs a narrower smoke suite with testing enabled and no developer `.env`; green local tests do not establish green CI. Read the [contributor guide](docs/developer/CONTRIBUTING.md) and [invariants](docs/INVARIANTS.md) before changing Core.

The [qualification guide](docs/ops/QUALIFICATION.md) describes the gates; the [current source qualification record](docs/ops/RELEASE_QUALIFICATION.md) records exact `dev` evidence and remaining release work. Live voice, connector delivery, platform-specific installation and release publication require separate acceptance. Native durable chat is configuration-gated. Bounded work mandates are not a qualified public path to unattended execution.

## License

Integral Core uses [Apache 2.0](LICENSE). App packages and dependencies have their own licensing and trust requirements.

## Desktop and hosted products

[Integral One](https://github.com/V75inc/integral-one) owns the desktop application,
installers and native host package. Core supplies the shared engine and neutral
[local/hosted runtime contract](docs/platform/runtime-composition-v1.md).
Core developer/server use and App development remain available independently.

### Developers and App authors

Integral Core is the Apache-2.0 foundation. Contribute to the engine/UI or build
independent Apps through the public contracts. Start with
[developers and Apps](docs/community/DEVELOPERS-AND-APPS.md) and
[CONTRIBUTING.md](CONTRIBUTING.md). The marketplace is planned; local development
and source contributions do not require a marketplace account or Business plan.
