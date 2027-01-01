# Contributing to Integral

Thank you for contributing. This repo is a monorepo (React frontend, Python/jvspatial backend, and the built-in Integral AI resident).

For Synergy work, use the [guiding vision and design test](docs/product/SYNERGY.md#design-test) and the [fictional scenarios](docs/developer/synergy-guyana.md). Explain the decision a person could make and when the engine should stay quiet.

## Getting started

1. Clone the repo and copy `.env.example` to `.env`.
2. Enable git hooks (one-time per clone):

   ```bash
   git config core.hooksPath .githooks
   ```

3. Follow [README.md](README.md) for backend and frontend setup.

**Runtime dependencies:** `backend/pyproject.toml` and `backend/uv.lock`
define the single supported runtime. Install with
`uv sync --frozen --extra dev --extra test`. Integral AI is built in and always
active; no harness selection or activation environment variable is required.
Configure a model through Settings → AI Models.

## Development workflow

1. Create a feature branch from the current integration branch.
2. Make changes following [AGENTS.md](AGENTS.md) (jvspatial conventions, `@endpoint`, graph contiguousness).
3. Run tests and linters before opening a PR.
4. Pre-commit hooks must pass. Use `--no-verify` only for documented exceptions (see [.githooks/README.md](.githooks/README.md)).

## Branch model & protection policy

- **`dev`** — active development; all work lands here first.
- **`prod`** — current production trunk, fed by `dev` → `prod` pull requests.
- **`main`** — being promoted to the canonical production trunk (transition in
  progress); until then, treat it as the release target being stood up.

**Only Eldon Marks (`@eldonm`) and Asa Brouet (`@abrouet`) may merge or push
to `main` / `prod`.** Everyone else branches off `dev` and opens a PR. Never
force-push to `main` or `prod`.

CI checks and human reviews are separate. Require a current independent
human approval (not an author or CI bot approval), green exact-head CI,
and resolved conversations before promoting `dev` to `main`. Repository
administrators must verify that active GitHub branch rules enforce these
requirements; written intent alone does not enforce them. Apply a reviewed
branch-protection configuration only with administrator approval, and audit
collaborator access separately.

## Substrate-touching changes

If your change affects the graph model, permissions, or Operational Model runtime, read:

- [docs/INVARIANTS.md](docs/INVARIANTS.md) — I-GRAPH-01, I-GRAPH-02, edge naming
- [docs/product/ARCHITECTURE.md](docs/product/ARCHITECTURE.md) §9 — access model

Plan-checker / review should enumerate which invariants your change preserves.

## Testing

### Backend

```bash
cd backend
pytest
pytest --cov=app
mypy app/
black app/ && isort app/
flake8 app/
```

### Frontend

```bash
cd frontend
npm run test:run
npm run lint:types
```

## Documentation

- **Product / strategy:** [docs/product/](docs/product/) — CONCEPT, PRD, ARCHITECTURE, ROADMAP, BYOA
- **Technical reference:** [docs/README.md](docs/README.md)
- **Breaking API/graph changes:** [CHANGELOG.md](CHANGELOG.md)

Update docs in the same PR when you change behavior users or integrators rely on.

## Pull requests

- Keep PRs focused; link to phase or issue when applicable.
- Include a short test plan in the PR description.
- Do not commit `.env` or secrets.
- Require independent human approval; CI status is evidence, not a review.
  Use stacked PRs (`base` = prior feature branch) for sequential merges.

## License

The repository currently declares Apache License 2.0 for Integral Core. Do not treat this statement as a retroactive assignment or as changing terms that applied when earlier contributions were submitted. Future contribution terms must be reviewed and published before they take effect; until then, contributors should submit only work they are authorized to contribute and clearly identify any third-party material and its license.

## Developer and App ecosystem

Core remains public Apache-2.0. See [developers and Apps](docs/community/DEVELOPERS-AND-APPS.md)
for repository ownership, reference App onboarding, contribution expectations and
the planned marketplace path. No account is required to clone/build or contribute
to Core or independently author Apps. One's official signup/service flow does not
change those Apache source rights.
