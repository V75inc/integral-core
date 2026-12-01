# Release qualification

Qualification applies to an exact source, artifact and configuration. Read the
package version from `backend/pyproject.toml`; verify publication and deployment
independently. Merged source, a healthy preview and green CI are separate facts.

## Candidate evidence

The active candidate is identified by its assembled source revision, package
metadata and built artifact, not by a historical PR number. Keep its exact-head
CI, local aggregate, installed-wheel smoke, migration/recovery and downstream
acceptance results in the release's CI/review evidence. Do not carry a previous
candidate's passing status forward after source or dependency changes.

The [context lifecycle evidence](qualification/harness-context-lifecycle.md)
remains scoped to that feature's tested revision; it is not the current release
record. Apply the [documentation acceptance checklist](../../RELEASING.md#documentation-acceptance-checklist)
before promoting any candidate.

## Core `dev` source checkpoint — 2026-11-30

This checkpoint identifies the merged Core implementation, **not** a published
release or a production deployment. Package metadata remained `0.1.1rc66`.
Core source and release promotion are tracked independently; no downstream
product acceptance is inferred from this record.

- Source: [`b0312f3a67377da0c9f8ffb5c93b057ee47866c1`](https://github.com/V75inc/integral-core/commit/b0312f3a67377da0c9f8ffb5c93b057ee47866c1), merged [PR #294](https://github.com/V75inc/integral-core/pull/294). The merge tree was verified identical to reviewed candidate `0cf4fb7a010d5835c1df037f05c2b78465fe7d21`.
- Base: `f9f0e51a4fd1b8c885065c2576dd5eaeb5458280`, which includes the README film link. The installed runtime dependencies remain locked (`jvspatial==0.2.10`, `pydantic-ai-harness[skills]==0.59.0`).
- Lockfile SHA-256: backend `uv.lock` `960950860e42b0d95c8cdbc36c7e57f5452eac061b9459c5c252dce9b75a7407`; frontend `package-lock.json` `444baf254f7567b38174ae8c20ffc7df17d604744b09c3539fb5f74398b55b06`.
- Local artifact: the reproducible Core wheel build/import gate passed on the candidate tree; SHA-256 `07db028c71a6ac5eb6d9e07cf5cac33638f2f45b7c057d3de1fb9226ac07eb43`. This is local artifact evidence, not package-index publication or a clean-platform dependency-resolution matrix.

| Gate | Observed outcome |
|---|---|
| Local `make verify` | 12,245 backend cases reported, 1,491 skipped, zero failures/errors; 3,352 frontend tests passed. |
| Exact-candidate `make verify-ci` | 3,032 reported, 34 skipped, zero failures/errors. |
| Hosted [PR CI](https://github.com/V75inc/integral-core/actions/runs/46384562036) | Applicable guards, contracts, smoke, frontend, PostgreSQL and independent artifact checks passed; aggregate backend passed. Contributor attribution passed separately. Docker build verification skipped. |
| PostgreSQL approval history | Ordinary approved operation and state-only recent-decision readback passed on disposable PostgreSQL. |
| Post-merge source preview | Managed launcher on macOS, disposable PostgreSQL and Chrome, exact merged tree; browser sign-in, App/Track creation, record creation/edit/reload, dashboard, transfer/export preview, protected-package restore-readiness preview, connector library/filter, default approval mode, native chat shell, and authenticated Approved-history API passed. No browser, console or HTTP errors. |
| Live providers and external delivery | Not qualified on this merged revision. Disposable browser had no provider credentials. Earlier configured-instance text chat and human-reviewed App/record/dashboard work passed on `942e89ff`; browser voice did not connect in that session. New startup lifecycle regressions passed, but real microphone/provider acceptance must be repeated. No live Web Chat visitor delivery or WhatsApp handset calls were performed. |

The candidate addresses missing record titles in generated default tables,
completion receipt correlation, bounded human-decision history, and browser
voice startup diagnostics. The state-only decision history covers 24 hours
and up to 50 recent decisions; it does not reconstruct older history. Protected
App-owned state remains gated on its destination validation contract. This
qualification did not reset or upgrade the configured user installation.

### Later local voice candidate

Local candidate `3ac4e41651dc317b55f6ebea840fb7bc923ecc95` builds on the
merged checkpoint. It keeps the canonical approval decision and adds ordered
composition of existing exact voice-review projections, per-child execution
fences and result readback. The two- and three-task PostgreSQL regressions
verified each proposed title and `Status = Open`, saved each result after
independently simulated spoken confirmation, and checked unrelated state.
The existing create and record-plus-reminder cases also passed.
`make verify` reported 12,250 backend cases, 1,493 skipped, zero failures/errors;
all 3,352 frontend tests passed. The packaged UI build passed. The configured
macOS test installation was backed up and restarted on this candidate without
resetting its home or provider configuration. **Actual live microphone/provider
acceptance and external channel delivery remain unverified.** This local
candidate is not a published Core version or a downstream acceptance result.

### Inline review and conversational voice candidate

The later local browser build (source tree `e5836524fd5c37b44cf381d5e705c17a8ef76a7d`,
package metadata `0.1.1rc66`) qualified the short navigation and review flow
using synthetic caller audio with the configured Realtime provider on macOS.
Actual provider playback was captured and inspected. App and Track navigation,
creation of a pending synthetic record proposal, conversational dismissal,
and direct authenticated rejection were checked without creating the proposed
record. Earlier local runs checked affirmative and negative observations,
inline typed decisions, greeting completion and note receipt. The final
local targeted gate reported 464 passing tests.

These are local source-preview observations for the stated workflows. They
do not establish hands-free approvals, real microphone reliability across
devices, Live adapter acceptance, external connector delivery, a published
artifact or downstream Integral One/Business qualification. The browser
retains the direct inline review, including during voice calls. The exact
candidate PR must run its own full qualification gates.

### Published rc67 candidate

Core `0.1.1rc67` is published on
[TestPyPI](https://test.pypi.org/project/integral-core/0.1.1rc67/).
The release tag identifies main commit
`1c658b00ab6679a796bf045c5a0dbccbd5d9d0a9`.
The published wheel SHA-256 is
`6e70b8d60cd89e977bbc730bf7c8dcd209ce9a6706a5bdc25e191c71b2325136`.

The exact published wheel passed fresh installation and ordinary browser
App, Track, record and dashboard smoke checks. The integrated source candidate
passed the full local gate (12,281 backend cases, 1,495 skipped, zero failures
or errors; 3,361 frontend tests), independent artifacts, dependency audit,
and hosted PostgreSQL and Docker checks. A disposable managed installation
also passed checkpoint-reviewed backup and restore with persisted record
readback. Integral One's separate
[0.1.15 candidate PR](https://github.com/V75inc/integral-one/pull/26)
pins this published wheel and passed the native Mac and Windows development
qualification workflows, including upgrade from rc66. These installers are
unsigned development artifacts, not public release candidates.

A fresh audit after rc67 publication identified newly listed blocking frontend
dependency advisories. Treat rc67 and its matching installers as development
candidates. The repaired rc68 candidate updates the affected packages and passed the full
local gate, independent artifacts, fresh dependency audit, local PostgreSQL
serial rerun (1,738 cases, seven skipped, zero failures), and hosted source
qualification including Docker. The earlier parallel local run had one
recovery test failure; the complete serial rerun and both hosted PR PostgreSQL
lanes passed without a code or policy change.

### Published rc68 candidate

Core `0.1.1rc68` is published on
[TestPyPI](https://test.pypi.org/project/integral-core/0.1.1rc68/).
The release tag identifies main commit
`db3a3103cf61c446bb22814316fe835c19664118`.
The published wheel SHA-256 is
`8425c63ce73c3d84733e52f513ee516944d438241347393601966ab0f5e03bdf`.
The production package index does not contain this prerelease.
The exact published wheel passed an independent fresh macOS managed install
with disposable PostgreSQL, browser sign-in, App and Track creation, record
creation/edit/reload and dashboard creation with no browser errors. A
checkpoint, backup, restore, explicit recovery review and apply, and restart
retained the original sign-in, App, Track, edited record, and dashboard.
The matching Integral One candidate requires separate native qualification;
publication and source CI do not establish downstream signing or live provider
acceptance.

### Post-rc68 dev source checkpoint

PR #304 reconciled the previously local source-read grounding work into dev
commit `5e0709fd2126ead028f1b38cd6b2ae355288138a` (tree
`b6014864112e26d307a717fe6d58cc7f1dfd4159`). The new authenticated-resident
read preparation retains current policy filtering, the ordinary governed-query
broker and durable execution authority checks. It is not in the published rc68
wheel or the One rc68 installers.

The exact dev tree passed the full local gate (12,291 backend cases, 1,495
skipped, zero failures/errors; 3,361 frontend tests), Core-only and extension
contracts, 1,738 PostgreSQL cases with seven skips and zero failures, and all
applicable hosted PR checks. An independently built local source-preview wheel
passed ordinary managed browser sign-in, App/Track/record creation and edit,
persisted readback, and dashboard creation with zero browser errors. Its
unpublished metadata version is not a new package-index release. Exact live
model behavior and external connector acceptance are not established by that
browser fixture.

The rc69 prerelease candidate includes this source checkpoint. PR #305 was
approved after all applicable hosted CI passed and merged into dev commit
`ef52ef5ebf12c1190db62ecd89f876e132526d3d`. Its exact local full verification,
clean managed browser installation, checkpoint-reviewed recovery and One local
development compatibility passed. The owner accepted local WhatsApp tests.

The proposed final version has the same runtime source as rc69 apart from
package identity. Requalify the exact published prerelease and downstream
consumer before final promotion. Do not assume the currently signed One rc68
installer contains these changes.

The final-version policy routes pre-releases to TestPyPI and final versions to
PyPI. The final Core artifact needs independent verification of its own
identity, and signed downstream release approval remains separate.

**Remaining promotion requirements:** repeat provider/connector acceptance with
authorized test destinations; qualify the exact installable release on each
advertised platform, including backup/upgrade/restore; qualify required hosted
and downstream environments separately; publish only through the versioned
release process. A documentation-only change does not claim a new runtime
qualification. Revalidate the affected gates when the source or lock changes.

## Promotion record

Follow [qualification](QUALIFICATION.md) and [releasing](../../RELEASING.md).
Record source/lock identity, artifact digest and install provenance, database
adapter, non-secret provider configuration, test/browser outcomes, limits and
recovery. Keep raw logs and screenshots in CI/review artifacts. Preserve
unresolved acceptance work in [hardening follow-up](../product/HARDENING_FOLLOW_UP.md).

Older release reports and completed implementation plans remain in Git history;
they are not live instructions or current release acceptance.
