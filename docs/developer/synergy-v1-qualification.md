# Synergy V1 qualification

Use this with [the product vision and design test](../product/SYNERGY.md#design-test). Start with an Outcome that could change a decision. Give it one or more Guardrails and select its Context. Never mix a real workspace with synthetic write or recovery tests.

## Reproduce the checks

Use the pinned Core development environment. Run the server tests only in a clean test shell with no provider configuration, live flags, application URL or persistent data. Set `INTEGRAL_TEST_POSTGRES_DSN` to a dedicated, disposable local PostgreSQL cluster. The tests create and reset databases. Use loopback or a private, owner-only Unix socket. Never point this at the deployment that someone uses.

In `backend`, run these checks without an HTTP listener or outbound network access. The optional browser test starts its own server and is excluded here. Test signers and inference responses are synthetic.

```bash
unset BASE_URL RUN SYNERGY_LIVE_SYNTHETIC
export TESTING=1 TEST_LOCAL_ONLY=1 INTEGRAL_TEST_DB=postgres
export INTEGRAL_ENV_FILE=/dev/null LITELLM_LOCAL_MODEL_COST_MAP=True
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 EMBEDDING_MODEL_EAGER_LOAD=0
export EMBEDDING_STORE_DRIVER=null JVSPATIAL_AUTO_CREATE_INDEXES=false
: "${INTEGRAL_TEST_POSTGRES_DSN:?Set an isolated test DSN}"
.venv/bin/python -m pytest -o addopts= -q -rs --tb=short \
  tests/test_synergy_*.py --deselect tests/test_synergy_browser.py \
  tests/test_workspace_observer.py tests/test_native_notice.py \
  tests/test_workspace_feature.py tests/test_chat_committed_delivery.py \
  tests/contract/test_synergy_signed_optional_install.py
```

In `frontend`, using Bash, run the native view, form and reading tests.

```bash
VITE_WORKSPACE_SYNERGY=1 node node_modules/vitest/vitest.mjs run --maxWorkers=2 \
  src/components/workspace src/components/feed src/components/tracks/detail \
  src/api/__tests__/feed.rate-limit.test.ts \
  src/pages/__tests__/{AppDetailPage.access,TrackDetailPage.count,FeedPage.coverage}.test.tsx \
  src/components/layout/__tests__/AppMenuPanel.test.tsx \
  src/features/ai-chat/components/NativeAppNotice.test.tsx \
  src/components/entries/__tests__/{EntryComposer*,entryFormDefaultType*,SeamlessField*,EntryMetaFields*,EntryDetail*,PostToFeedDialog.test.tsx}
node node_modules/typescript/bin/tsc --noEmit
VITE_WORKSPACE_SYNERGY=1 node node_modules/vite/bin/vite.js build
```

## What must hold

| Area | Check | Failure condition |
| --- | --- | --- |
| Installation | Verify real signatures and install with the module off. Check the job queue. | Observation starts before authorisation. |
| Outcomes | Use the authenticated entry API to create a Draft and activate another Outcome with a single source and Guardrail. Assign a second independent Outcome to the same source. | Draft enters the prompt, Guardrails mix, or the assistant assigns both results to the same Outcome. |
| Discovery | Add ordinary entries to another private app. Exercise reviewed, near-miss, changed, unavailable and delayed evidence. | A rejected candidate is published, or a question uses unapproved data. |
| Concurrent edits | Suspend the model boundary during its second pass. Pause the Outcome. Run once with an edited reactivation before release and once after release. | An obsolete result, message, notification, or pending job survives. |
| Archive | Rotate four distinct examples past the original result. Restart and retrieve it by name. Withdraw either source or revoke access. | Search loses legitimate history or reveals any revoked record. |
| Runtime | Interrupt before and after a worker commit. Wait for the lease, restart, and replay. Test an older newly visible source behind the cursor. | A duplicate effect occurs, another workspace can read it, or the backlog fails to progress. |
| Delivery | In isolated tests only, exercise channel off, recipient access, revocation, duplicate routing, rollback and delivery to two owner sessions. | A second principal sees an unauthorised message or an interruption is delivered twice. |

The dedicated reproduction for the concurrent edit and shared evidence cases is `tests/test_synergy_outcome_lifecycle.py`. It uses a signed synthetic installation, Core's scheduler, worker, native entry endpoint, Field projection and assistant tool. It does not need a model API key.

## Review memory and decision quality

A native review concerns one Outcome revision at a time. Search includes the exact scoped title, up to 180 characters. Results include per-Outcome paths. A query is a read, never a request for a new inference. Search returns at most four hits from the current review and a bounded archive of up to 24 prior batches or 48 links per position. It is possible to miss an older connection.

An unrelated winner can coexist with earlier findings. An explicit rejection, a direct challenge, a competing pair or a changed source must not be confused with simple omission. Earlier findings are identified on display. Every reuse checks the underlying snapshot and current permissions. Neither a successful recheck of permissions nor the age of a record establishes factual accuracy.

For each real inference, inspect the original sources, exact excerpts, what would overturn the conclusion, and which choice it would affect. Check ordering of dates, shared references, quantities, uncertainty and alternate explanations. A selected excerpt alone cannot establish a cause. Compare the decision with what eventually happened before claiming impact.

## Browser walkthrough

Use an existing authorised session. Exercise both themes, normal and reduced motion, desktop Hybrid and narrow screens including 320 pixels and short landscape. Do not save a new record in a review workspace.

1. Open Outcomes. In New Outcome, choose one source, add three Guardrails and remove the middle one. Check focus, the remaining values and the actual hit target after rotating the viewport. An input behind a sticky footer fails even if its coordinates are on screen.
2. Enter the Field. Cycle the keyboard through each insight and check both links. Inspect each Outcome's Context and Guardrails. Filter the List by Explanation, Outcome and evidence. A nonexistent term should return nothing.
3. Open a source. Go Back and verify focus and selection. In Hybrid, check linked items in both directions and verify that scrolling past the end of Field details does not scroll the Feed. Test Feed, Field and Hybrid, including the narrow-screen fallback.
4. Open an entry cited for two Outcomes from a Track and then from the Feed. Select the second insight with the keyboard. Expand **View evidence**. Open the other source and return. Choose **Explore in Field**, check that the same connection is selected and go Back. Check the selected insight, evidence, scroll position and keyboard focus. An uncited entry should have no extra section.
5. In an isolated browser profile, simulate network loss and deny a projection response. Check both the entry and the Field. An unavailable insight must leave no count, placeholder or excerpt behind. Clear the existing explanation and links immediately. Reconnect and require a fresh authorised read.

These checks do not qualify hosted infrastructure, all browsers, assistive technology, production workload capacity or decision quality across industries. See [the independent examples](synergy-guyana.md) for additional scenarios.
