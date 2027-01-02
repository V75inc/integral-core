# Synergy on Integral

## Guiding vision

Eldon Marks approved this wording on 1 January 2027. The [Synergy README](https://github.com/V75inc/synergy/blob/main/README.md#synergy) is the canonical source. This guide reproduces the paragraph for readers working in Integral.

I believe one of the most powerful things we can do with intelligence is connect the dots. Our ability to make informed decisions, optimise resources, and accomplish our goals is fundamentally tied to recognising meaningful relationships between seemingly unrelated things. Synergy is an autonomous insights engine built around that premise. Give it a goal, define your intentions, and it continually examines the information available to it, independently seeking additional context within the boundaries you set, to uncover relationships, opportunities and possibilities that might otherwise go unnoticed. Regardless of the industry, cause or scale of the problem, Synergy puts intelligence to work in pursuit of an outcome, surfacing insights you may never have thought to ask for.

## Design test

**Which goal? What meaningful connection? What permitted evidence? What better decision or outcome?**

| Ask | Example from a fictional learning programme |
| --- | --- |
| Which goal? | Ten learners in Linden independently publish a working web page by 31 March. |
| What meaningful connection? | A workshop needs support on Saturdays. A developer has offered to teach HTML and CSS on weekends. The overlap is worth checking. |
| What permitted evidence? | Use the current request and offer only if both fall within the approved sources and the reader can inspect both. Withhold the suggestion if either becomes inaccessible. |
| What better decision or outcome? | Ask whether the developer is available on those dates before reserving a room. Later, count working pages demonstrated by learners. Attendance alone cannot answer that question. |

A social network can use the same idea to connect people working toward a shared goal. In a business, two teams might discover that one trial can answer both their questions about supplier delays. The purpose, source grants and evidence change with the workspace.

## Start with a decision

Open **Synergy → Outcomes → New Outcome**. Describe the change you want. An optional measure tells Synergy how to recognise progress. Select **Context** from the permitted sources and add one or more **Guardrails**. Each Guardrail belongs to this Outcome alone. Save a Draft when you are still working out the scope. Active Outcomes enter the review rotation when the workspace has approved ongoing observation and a model.

**Field** opens first. The bullseye identifies Synergy throughout Integral. Numbered nodes represent Outcomes and document icons identify sources. Its centre joins the active Outcomes. Select a numbered node to focus on one Outcome. Expand its name to inspect the sources and Guardrails. Select a connection to read the explanation, inspect the references and consider what might change the advice. Select **All outcomes** to return. A shared source appears once, even when it informs several Outcomes. The map switches to a top-down layout if the nodes cannot fit around the centre.

### Compare insights in a list

Choose **List** in the Synergy Field or in the workspace Feed’s **Hybrid** view. Each insight shows its title, a short explanation and the corresponding Outcome number when several Outcomes are active. **View evidence** opens the Outcome, source links and any supporting excerpts. You can keep several results open to compare them.

Search includes the permitted excerpts. A match inside a collapsed detail opens that detail. After reading a source, use **Back** to return to the same result. **Show on map** selects the connection in the Field.

### Read an insight on its source entry

Open a cited entry from a Track or the workspace Feed. **Synergy** appears below its content when an insight in your current Field cites that exact entry. Use the arrows to read other connections, including those for different Outcomes. If an insight simply compares two quotes and suggests a check, you’ll see the check first. **View evidence** shows the Outcome and the original excerpts, starting with this entry. Select the linked excerpt to read the other source. Choose **Explore in Field** to inspect the connection on the map. **Back to entry** returns to the same insight while you still have access.

In the Field, the number beside the Outcome matches its node on the map. Choose **View evidence** below the insight. The two linked entries appear together, each with its own excerpt when available. Select either one to inspect the original.

The entry uses the same permission checks as the Field. A record that Synergy merely considered gets no label or count. Opening an entry starts no analysis and creates no comment or notification.

### Try live discovery in a private Field

In **Settings**, the workspace owner checks the signed source permissions, model consent and review budget. Each Outcome can narrow that scope. Guardrails guide the model and its independent challenge. They cannot grant access, enforce a database permission, send a message or execute work. Configuration entries stay out of the workspace Feed.

For example, in a fictional dispatch workspace, choose **Dispatch log** only. Ask to trace delayed vehicles and require the same date and depot. An exception sheet could show manifest 449 as late while a scanner log stops before identifying its vehicle. An older log may assign 449 to a vehicle on a different day. A good response preserves that uncertainty, points to both relevant records and identifies what would resolve it. Treat it as a hypothesis until the new evidence arrives.

## What this version can do

**Choose a direction.** An owner can activate multiple Outcomes. Each has an independent review position. Editing its scope or Guardrails starts a new revision. Pausing an Outcome removes it from active review and the Field.

**Look for a useful connection.** In the continuous discovery configuration, the worker considers new and edited human entries in selected, approved Tracks. Each review covers up to twelve eligible records. The owner can set a daily budget if the signed configuration permits it. A candidate has to survive a separate check against the evidence. The Field lets a reader inspect the connection. Chat and Inbox can alert an authorized recipient. The resident can [ask Synergy about current insights](../platform/app-settings-ui.md#ask-the-workspace-assistant-about-synergy) without starting another scan.

**Recall an earlier insight.** Ask the resident assistant to look for the words in the Outcome or the finding. Each result identifies the Outcome it serves. When several Outcomes are active, check the review status and link for each one. “From an earlier review” means the references are still accessible and unchanged, but the latest review did not reaffirm that suggestion. Treat the wording as a hypothesis. A change to any record used in that review can hide the whole finding. The [V1 qualification guide](../developer/synergy-v1-qualification.md) describes the limits of recall and how to test them.

**Challenge a finding.** A second pass checks the proposed explanation against the observations in the review. Newly reviewed connections include a condition that could change the advice. With separate consent, continuous discovery can use that condition to look for contrary evidence between arrivals. This search is bounded. No result means the review has not established an alternative.

**Follow the decision.** Record observations in ordinary work sources. A suggestion cannot commit a person, verify an outcome or grant permission to act. See [Outcome configuration and older signed installations](../platform/app-settings-ui.md#configure-outcomes-and-guardrails).

## What changes a decision

An earlier dock closure could make a revised arrival time expensive. A retry interval that matches a proxy reset could increase deployment failures. The same engine can surface either possibility using approved records. Check actual timestamps before changing schedules or retry policies. If a source changes, recheck the conclusion. These are fictional test cases.

A workshop and a coastal archive pose different questions. A visitor’s availability may change whether to hold a class. An old plan and a diary can point to the same footpath, but different reference levels could invalidate a shoreline comparison. In both cases a person can inspect the sources, challenge the connection and decide what to check. Neither insight establishes an outcome.

| Earlier constraint | Current behaviour | How to check it |
| --- | --- | --- |
| A new entry could only meet the twelve texts still in the worker’s window. Repeated sweeps found changes but rarely brought back an unchanged entry. | On arrival the worker can look for earlier evidence in the same approved Tracks. It combines a bounded search with an oldest-first sample. The Feed only determines what the reader sees on screen. | Compare the two [delayed connections](../developer/synergy-guyana.md#recover-an-earlier-observation). |
| The assistant could answer only from the Field’s recent suggestions. An older notice could lose its target just because newer reviews arrived. | A topical question or the original Chat reference can reach an earlier reviewed connection under the same activation. Each read checks the full evidence and both permissions again. | Ask about the first insight after four more reviews. Remove access to an input and ask again. |
| The review assumed one item helped another. A short reason could hide decisive uncertainty. | Independent observations can reveal a dependency, constraint or risk. New proposals must identify why the evidence matters, what remains uncertain and the next human decision. Both passes receive the approved goal. | Open the Field, inspect both excerpts and follow their links from Chat. Reject a plausible lead with incompatible evidence. |
| An older review could mask a failed check or a daily limit. | The Field reports the latest interruption even when an earlier suggestion is still readable. | Test a provider outage and an exhausted budget separately. |

The implementation uses Integral’s signed observation job, JVSpatial permissions and the existing Integral Insights workflow. It keeps receipt references separate from raw evidence. The Field and Chat render authorized details. Inbox gets only a neutral notice when selected and permitted. Discovery cannot acquire an execution grant. A separately approved operation must still satisfy its own policy.

## What still needs proof

A bounded search can miss a useful connection, especially in a busy workspace or when sources use different language. The current worker searches only the signed, selected sources. A signed installation currently allows at most two Tracks, regardless of the goal. Enabling it gives no general permission to search the web, read other workspaces or contact anyone. Qualify each connector, audience and operation separately.

Start with the [two fictional scenarios](../developer/synergy-guyana.md#test-ongoing-observation). Identify which results came from deterministic inference and which used a configured provider. Check denial, correction, replay and withdrawal alongside the useful suggestion. The [roadmap](ROADMAP.md#qualify-synergy-insights) defines the next tests. A local run establishes behaviour for that setup only.
