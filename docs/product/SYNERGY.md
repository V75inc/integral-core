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

## What this version can do

**Choose a direction.** Synergy is an optional workspace feature. With an eligible installation, the owner can keep the broad purpose or prescribe a narrower mission. A reviewed Goal focuses discovery on a measurable change. The owner still decides which sources and channels are permitted. [Configure Synergy](../platform/app-settings-ui.md#synergy-on-integral).

**Look for a useful connection.** In the continuous discovery configuration, the worker considers new and edited human entries in selected, approved Tracks. The review window and daily budget are bounded. A candidate has to survive a separate check against the evidence. The Field lets a reader inspect the connection. Chat and Inbox can alert an authorized recipient. The resident can [ask Synergy about current insights](../platform/app-settings-ui.md#ask-the-workspace-assistant-about-synergy) without starting another scan.

**Follow the decision.** [Goals, Strategies, Actions and Evidence](../platform/app-settings-ui.md#give-synergy-a-goal) keep a target, a chosen approach, an accepted task and an observed effect distinct. A proposed connection cannot commit a person, verify an outcome or grant permission to act.

## What changes a decision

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
