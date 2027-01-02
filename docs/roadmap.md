# COI Command Center roadmap

## Start here

Milestone 4D is in progress. The latest milestone covered here is [PR #34](https://github.com/kayeleven/coi-command-center/pull/34), merged as `a5712db`. **The recommended next task is to let Assistant explain which contributors produced or consumed a product.** This is proposed work. Check current issues and recent commits before choosing a scope.

Read the [user guide](../README.md) for the current controls, [design principles](design.md) for interpreting evidence and [working agreements](../AGENTS.md) for the development workflow. This roadmap stands on its own in a fresh checkout.

## What has shipped

| Milestone | Available today |
| --- | --- |
| 1–3 | Read-only game collection, ZIP replay, offline reports and the Windows dashboard. Maintenance, Island and Changes expose diagnostics without loading a model. |
| 4A | The standalone [inference trial](inference-trial.md) measures local startup, context use and streaming latency. |
| 4B | Assistant streams local text chat. Unloading the model retains completed turns in the running app. |
| 4C | Assistant attaches a dated island brief. **View evidence** lets the player inspect it without inference. |
| 4D so far | [Product investigation](https://github.com/kayeleven/coi-command-center/pull/32) and [native tool calls](https://github.com/kayeleven/coi-command-center/pull/34) expose total stock, stored quantities, up to three completed months of flows and calculated coverage. |

**Send** and Enter use the latest displayed capture. Each answer keeps that capture through refreshes. A direct inventory question can bypass model selection. Other questions can use `inspect_products` twice for up to three products total. Switching saves keeps conversation history, so use **New chat** to isolate saves. Closing the app ends the conversation.

## Next in 4D — production and consumption attribution

A player asks whether diesel can support an expansion. Assistant can already describe recent draw. **Island → Consumption** can also show what used the diesel. Bringing that evidence into chat would let the player ask whether a particular use accounts for the draw and what to inspect next.

### Proposed acceptance checks

1. Ask “What consumed diesel last month?” on a synthetic capture. Compare the reported total, contributor names, quantities and shares in **View evidence** with **Island → Consumption**. Repeat for production.
2. Show the last completed month separately from the unfinished month. Preserve a measured zero and identify missing attribution in an older archive as unknown.
3. When contributor rows fail to reconcile, omit shares and explain the difference. If the excess matches dumping, state the numerical match without assuming its cause.
4. Keep results bounded. Disclose omitted contributors. Reuse the dashboard calculations in [coi.py](../reporter/coi.py) and the interpretation in [island.py](../reporter/island.py). Keep raw captures out of prompts.
5. Refresh during a lookup, then unload and reload the model. The completed turn must retain its original evidence. A follow-up uses the latest displayed capture. Opening evidence makes no game request.
6. A contributor type does not establish a machine count, current operation or local delivery. For an expansion forecast, ask for material gaps such as expected additional fuel demand and planned production.

### Further investigations

| Proposed capability | Example and evidence required |
| --- | --- |
| Production chains and competing uses | Trace iron from ore through smelting to downstream demand. Bound traversal, handle cycles and distinguish observed recipes from possible recipes. Revisit [offline recipe reference #19](https://github.com/kayeleven/coi-command-center/issues/19) when alternatives are needed. |
| Trends and changes | Compare dated readings around commissioning. Reuse validated timeline checks. Flag reloads, gaps and partial periods. A change after construction alone cannot establish causation. |
| Services | Investigate zero maintenance reserve with inputs in stock. Separate the player’s observation from measured use and identify which local buffers or operating conditions to check. |
| Island-wide assessment | Prioritize a few service risks, show supporting evidence and identify what could change the assessment. A product with short coverage is a candidate constraint until expansion demand is known. |

## Later in Milestone 4

**Visual collaboration.** Explore deliberate capture of the game window. Test whether two views and the player’s explanation can clarify a layout. Date each view, flag obscured connections and surface conflicts with telemetry. Keep text and offline diagnostics usable without vision. Evaluate capture cost before choosing controls.

**Model management and evaluation.** Compare configurations on the same engineering questions. Measure time to a visible answer, usable context, cache reuse, GPU memory and impact on a running simulation. Check correct tool selection, arithmetic, uncertainty and recall across unloads. [Cache investigation #25](https://github.com/kayeleven/coi-command-center/issues/25) tracks longer conversations. A single synthetic measurement cannot predict gameplay performance.

## Milestone 5 and beyond

**Persistent project memory.** Explore local project notes and session resume. A player returning after an app restart should be able to recover a prior decision, identify the save and evidence behind it, and distinguish an old plan from current observations. Test changed plans and unrelated saves before relying on automatic recall.

**Longer-term options.** Consider before-and-after project reviews, optional spoken briefings, mute and hotkeys. Keep notifications quiet while paused and preserve player control over decisions.

## A rehearsal across phases

A player finishes building a sorting district, leaves it idle and adds a research facility. Ask for an island assessment. The assistant should check recorded manufacturing and research activity, identify constraints and avoid crediting an idle district for an improvement. After commissioning, repeat with fresh evidence. Check whether the explanation changes and whether it says what remains uncertain.
