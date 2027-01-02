# Testing the Guyana Field in Integral

The scenario uses fictional entries and people. Its purpose is to test whether a team can spot an opportunity, change the plan and record what actually happened. It makes no claim about conditions in Guyana.

Use the [Synergy design test](../product/SYNERGY.md#design-test) for each run. Record the goal, the connection, the permitted source revisions and the decision that could improve. Include a near miss and a case that loses access. Mark any real-world result as unknown unless you have separate evidence for it.

## Test ongoing observation

Use the local prerequisites below and run
`bash scripts/synergy-local-check.sh 3 --check-sources`. The two signed
PostgreSQL scenarios use real permissions, worker steps, Insights, Field
projection and native Chat. Only inference is deterministic. Each starts
with an incomplete record set. Insert matching text under an unauthorized
type, then add a previously unknown authorized entry without a reference.
Expect one private suggestion and one interruption, no Inbox duplicate and
no second alert on replay. In the historical fixture the owner narrows the
grant to one source. A match in the excluded Track must stay out of that review. Both tests cover correction, withdrawal and resumption
after daily exhaustion with the original settings version. The Guyana test
also moves the retry clock past a temporary failure. The archive test
resumes beyond a full page of ineligible entries after rehydration.

To isolate the source lifecycle tests, run
`bash scripts/synergy-local-check.sh 3 --check-lifecycle`. This includes a
Chromium session in each fictional workspace, with deterministic inference
and no provider credentials. From **Feed → Hybrid**, inspect the supporting
excerpts, then open the native Chat notice. The test excludes the observer
from the original Guyana entry or the arriving archive entry. Check that
the link stops opening, the explanation disappears and a fresh worker
process cannot recover it while denied. Reinstating access to the same
unchanged pair should recover the reviewed connection without an extra
review or alert. An edit requires a new review. The old link must stay
unavailable even if a revised suggestion is useful. The phone-width Field
must also clear after deletion. Each replay checks for a single neutral
Chat envelope and no Inbox duplicate. Finally a distinct replacement
arrives. Exclude its observer during discovery. No audit or suggestion
should follow that result. Restore access, advance only the retry clock
and expect one new review and one notice for the new pair.

With [separate source authorization](../platform/app-settings-ui.md#watch-selected-sources-continuously)
and the configured Ollama Cloud route, `bash scripts/synergy-local-check.sh 3 --live-sources`
runs the two fictional arrival, replay and withdrawal cases with real
DeepSeek. It skips the deterministic budget and correction scenarios.
For a manual check with a disposable authorized installation, open
**Workspace Settings → Synergy**. Review the [Goal and input bindings](../platform/app-settings-ui.md#give-synergy-a-goal).
The historical fixture keeps its original source IDs for replay. New
installations need only the four native Tracks. Save the purpose and
consent for the exact source, then open the approved private Track in
its original App. Choose the signed entry type and publish one short
fictional entry that complements an older record. Close the browser before
the next worker cycle. Reopen **Feed → Hybrid** to inspect the original
excerpts if a useful connection was found. Compare the settings version and
notice count before and after another idle sweep. Change one input to a
withdrawal. The earlier explanation must become inaccessible even before
the next model call. No provider key belongs in a fixture or browser.

## Challenge a connection offline

From `backend` use the normal test environment with
`INTEGRAL_TEST_DB_TYPE=json python -m pytest -o addopts= -q tests/test_synergy_inquiry.py tests/test_synergy_four_tracks.py`.
No model key or external source is required. The fictional dispatch and
software reliability cases exercise the same search, review, history and
replay paths with controlled responses. In each case the reviewer sees
an older observation that can overturn its first suggestion. Withhold
access to that observation and confirm the worker omits it. Verify that
an invalidated finding disappears from both current and earlier results,
even if another link survives.

These tests exercise the worker functions with controlled data and
inference. They do not establish live model quality, scheduling under
load or provider availability. The read-only dispatch example in the
Field is a separate demonstration of sensitivity to a clock offset.

## Recover an earlier observation

Use the offline `--check-sources` command above. The two additional signed
cases `watch-delayed-guyana` and `watch-delayed-archive` substitute inference
and advance only the daily budget clock. They use Core’s actual schedule,
worker, typed Entries, Integral Insights checks, native Chat and assistant
tool dispatch. No model key is needed. The fixtures test selection, review
and safety. They cannot measure a model’s accuracy.

1. Insert a workshop request or a historical journal. Offer withdrawn equipment
   or a survey on the wrong coast. The independent review must withhold it.
2. Check that at least twelve intervening records displace the original from
   the review. Add the visiting developers’ availability or the historical
   plan. The journal also sits beyond its Track’s oldest page. The worker
   must see both sources again and deliver one private notice.
3. In the archive case, add four other pairs. The first suggestion should
   leave the recent Field. Search for `shoreline baseline` through
   `synergy_insights`. Its original Chat notice should still resolve. No new
   model review, repeated notification or second Inbox interruption is needed.
4. Exclude the observer from the journal. Confirm the assistant cannot retrieve
   that suggestion and the message no longer opens its sources. Restore the
   same revision, then correct the plan. Its earlier explanation must disappear.

In `watch-goals`, use **Apps → Synergy → Home**. The fictional owner’s
**Practical web skills** goal has a target and guidance for weekend tutors.
Check **How discovery works**, open the suggestion and use Escape to return
to the centre of the Field. Follow the goal link and use Back to restore
keyboard focus. The Inbox-only configuration should create one neutral
notice for the owner and none for the other user. A paused goal must stop
discovery. With browser checks enabled, inspect `watch-goals.png`.

The separate `--check-lifecycle` browser cases write `watch-life-*.png`
to the printed private output directory. They cover deletion, process
restart and permission changes. Compare the desktop Hybrid view and the
narrow Field. Check the scope disclosure and open both excerpts. Follow
the Chat link using the keyboard. After revocation the notice must have no
source controls or decision text. All fixtures are fictional.

## Run the purpose-only comparison

Start with the locked Core backend and frontend dependencies and local
PostgreSQL tools used by `scripts/synergy-local-check.sh`. The ordinary
`bash scripts/synergy-local-check.sh 3` run substitutes only inference for
these two scenarios. To run actual DeepSeek with separately approved
fictional text, follow [the cloud review requirements](../platform/app-settings-ui.md#discover-connections-from-a-purpose)
and explicitly run `bash scripts/synergy-local-check.sh 3 --live-discovery`.
The latter exercises the two signed installations with up to eight cloud
calls total. It requires an authorized local Ollama Cloud session. No API
keys belong in the test files. Human-authored expected pairs stay in the
assertions and are never sent as instructions.

| Purpose | Expected result on the synthetic evidence |
| --- | --- |
| Help young people and early technology companies gain experience in Guyana | Linden learners and visiting developers, Berbice app trial and volunteer retailers. Withhold the withdrawn loan. |
| Document historical northern shoreline changes | Compare the 1925 beach journal and the 1890 survey. Exclude the different coast, withdrawn map and unrelated census. |
| Identify past seasonal bird observations | Same six archive records. Switch to the marsh observation and the census. |
| Repair school buses | No suggestions and no new notice. |

Inspect a suggested point in **Feed → Hybrid**. Expand **Supporting excerpts**,
follow both source links and check **Open in Chat** when Chat is authorized.
A suggestion does not establish availability, consent or any observed result.
To repeat the purpose switch without modifying records, open **Workspace
Settings → Synergy** and edit only the purpose. Confirm disclosure again and
save. Verify older Chat notices no longer open stale evidence. Use the separate
scenario below for the deterministic quantity and follow-through controls.

## Try the rule-based workspace

Open the workspace Feed and select **Hybrid**. On a narrow screen switch between **Feed** and **Field**. Synergy Home uses the same authorized Field. The five needs and three offers share one goal.

| Community initiative | Need | Available in this example | Evidence to look for later |
| --- | --- | --- | --- |
| Linden coding lab | Two web mentors | Three offered | Volunteers who led a session |
| Linden coding lab | Six laptops | Eight offered | Devices actually used by learners |
| Linden coding lab | One mobile hotspot | Open | A working connection or a tested offline lesson |
| Berbice first customers | Two pilot shops | Three interested | Shops that return a trial report |
| Georgetown investor clinic | One pitch reviewer | Open | A completed feedback session |

1. Select **Web mentors**. The request and offer can be opened separately. In Hybrid, **Focus feed** narrows the loaded feed to the related entries. **Show all entries** restores the full set.
2. Open the suggestion in Chat. With **Revise need**, set a private target of four. The shortfall should become one. The original request stays at two.
3. Choose **I’ll coordinate**, then **Record result**. Enter one with a brief fictional observation. The Field should show a report and a remaining need of three. This measures an individual report. Verifying the workshop, attendance or longer-term ecosystem growth requires separate evidence.
4. Refresh, inspect the same suggestion from the Field, then **Reopen** and reset the target to two. **Pass** is also available. No step contacts an outside party. A private hold, if offered by the signed grant, has its own approval and release controls.
5. Select an unmatched need, then the center of the graph. Inspect **List** using the keyboard. Opening a source and going Back should restore the position. The introduction line follows the active title and first metadata row in Hybrid.

## Reproduce the automated check

Use the repository's locked backend and frontend dependencies. The local runner needs PostgreSQL tools on PATH, a non-root user and Python with Playwright and Chromium available. Set CHROMIUM_BIN if the browser lives outside Playwright's default location.

```sh
SYNERGY_PROOF_CHAT=1 bash scripts/synergy-local-check.sh 3
cd frontend
npm run build
npm run test:run
```

The command creates a disposable loopback PostgreSQL cluster and stops it on exit. The signed optional-install case named `guyana` uses the seed and assertions in `backend/tests/fixtures/synergy_guyana.py`. It creates four needs before activation, then three offers and one previously unknown need. Check for three native App notices, two open needs, zero duplicate Inbox messages, a rejected outsider, conflict on stale revision, replay without a second write, and disappearance of the private observation after offer withdrawal. The browser tests in the same runner cover other workspaces. The Guyana fixture itself is a signed API and worker check.

## Change the subject without changing the engine

The same command also runs `network.v1` and `archives.v1`. Both create private
Tracks directly from [the two JSON definitions](../../backend/tests/fixtures/synergy_profiles.json)
and sign the same kinds of installation and scope. Neither needs a new
identifier in the engine or a branch in Field rendering.

- `network.v1` reproduces all five Guyana requests, including quantity checks,
  three proposals, two open needs and private follow-through.
- `archives.v1` relates the text of a coastal observation to an archive title
  in the same area. A different area, an unlinked draft and a cancelled
  survey produce no suggestion. A new 1890 survey produces one Chat notice,
  one suggested reference and one unrelated observation still unpaired.
  Removing that survey withdraws the live suggestion and Chat detail.
- To reproduce a negative control, change the region of the new 1890 survey
  to South in a disposable fixture. The positive assertion must fail because
  the journal belongs to North. Restore the fixture before running the suite.
  The pure evaluator tests also include a finding and a policy tied only by
  their common objective and mapped field values.

See [the operator contract](../platform/app-settings-ui.md#configure-another-purpose).
This is a reviewed, bounded two-input system. The private vocabulary and
workspace authority stay separate from the matching rules.

## Boundaries of the rule-based workspace

- Discovery is off by default. A signed `resources.v1` or `network.v1` scope must explicitly include `linked_requests` and the reviewed objective revision. Both the reader and service identity need access. The pilot considers up to eight requests within a bounded neighborhood of 25 linked entries. A missing suggestion means no current match can be shown in that window.
- Matching uses typed goals, resource names, quantities and authorized shared context through Integral Insights. These rule-based scenarios use no hosted model. The separate purpose-only comparison above uses DeepSeek when explicitly requested. A private owner decision can update guidance without changing either original entry. The review history is keyed to the exact proposal and principal.
- The Field projects one qualifying offer per need. Do not infer that offered stock is allocated. Recheck common capacity before coordinating across several requests. Revisions and loss of access invalidate the live explanation. A previously delivered neutral Chat notice may remain.
- This is a local qualification fixture. It grants no public posting, external communication or release authority.
