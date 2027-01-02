# COI Command Center roadmap

Command Center should help a player return to an island, understand which services are at risk, investigate failures and judge whether a change helped. The dashboard and offline reports should answer those questions from recorded history, player observations and shared calculations. The optional local Assistant helps the player explore that same evidence.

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

## Later in Milestone 4 — player context and evaluation

**Dated observations.** Extend the maintenance reserve example to intentional pauses, delivery problems and commissioning status. For the current session, let the player associate a note with a save, capture and affected product or service. Check that an intentional mining pause changes the suggested inspection while the measured draw remains visible. Repeat with the note absent, expired or contradicted by a newer observation.

**Diagnostic evaluation.** Replay synthetic cases through the dashboard with the model offline, then ask Assistant about the same evidence. Check the figures, periods, uncertainty and next inspection. Include these cases as the relevant capabilities land.

- With parts in stock and maintenance use at zero, leave the reserve unknown until the player supplies a reading. Disappearing demand alone cannot establish recovery.
- After a harvest, show the previous stock low and keep foods separate unless substitution is supported.
- Compare a construction spike with the last completed month before projecting a shortage.
- When slag storage fills and iron output stops, suggest checking the outlet while leaving the cause open.

**Model management.** Compare configurations on the same investigations. Measure time to a visible answer, usable context, cache reuse, GPU memory and impact on a running simulation. Check tool selection and recall across unloads. [Cache investigation #25](https://github.com/kayeleven/coi-command-center/issues/25) tracks longer conversations.

## Milestone 5 — persistent island history and project memory

**Capture history.** Retain original captures locally and let the player select two readings after a restart. Show elapsed game time, gaps and the source of each calculation. Repeated paused reads should preserve one comparison point. Test a reload and an unrelated save to ensure neither creates a false production gain or carries observations into the wrong timeline.

**Incident history.** Group related symptoms around the threatened service. Follow a maintenance interruption from first warning through a player-confirmed cause, intervention and measured recovery. If the symptoms return, link the earlier incident and reassess the cause. A warning dropping off the list cannot establish recovery.

**Session resume.** Before unpausing, the player should be able to see the last project decision, open incidents, what changed and what to check next, even with the model offline. Reopen a project after changing its plan and verify that the original decision, dated observations and current status remain distinguishable.

## After Milestone 5

**Visual collaboration depends on persistent memory.** Once the player can reopen a project with its dated evidence, explore deliberate game-window captures. Attach two views and the player’s explanation to the relevant save and project. After a restart, compare the layout before and after commissioning. Flag obscured connections and conflicts with telemetry. Test capture cost and keep the investigation usable without images.

**Engineering and planning.** Let the player pin a baseline and compare no supply, recent flows and proposed rates. Show assumptions separately from measurements. For a product making 36 and using 59 units per completed game month with no dumping, verify that 23 extra units per month stabilizes stock. Calculate the additional surplus needed to rebuild a chosen reserve by a target date. Require verified rates and configuration before estimating machine counts.

**Longer-term options.** Investigate whether additional read-only telemetry can establish service reserves, machine state or local delivery. Consider optional spoken briefings, mute and hotkeys. Keep notifications quiet while paused and preserve player control over decisions.

## A rehearsal across phases

A player builds a sorting district, leaves it idle and starts a second research facility. In Milestone 4, record that context and ask which supplies are under pressure. Check that the assessment avoids crediting the idle district for an improvement. In Milestone 5, reopen the project, mark commissioning and compare a fresh capture with the saved baseline. Later, use dated images to inspect the intended route and compare actual flows with the planned rates. Identify what still needs checking in game.
