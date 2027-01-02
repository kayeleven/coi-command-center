# COI Command Center roadmap

Read the [product vision](vision.md) for the intended experience. This roadmap tracks how far a player can carry one engineering question through conversation, inspection, a design decision and a return to the island. The local Assistant is central to that collaboration. Players can also investigate evidence and use shared calculations with inference off.

## Start here

Milestone 4D is in progress. [PR #34](https://github.com/kayeleven/coi-command-center/pull/34) (`a5712db`) is the latest application change covered here. **Next recommendation — let the player resume one engineering discussion on the right save.** Everything below the shipped section is proposed. Check recent commits and open issues before choosing the next increment.

See the [user guide](../README.md) for controls, [design principles](design.md) for evidence rules and [working agreements](../AGENTS.md) for development and review.

## What has shipped

| Milestone | Available today |
| --- | --- |
| 1–3 | Read-only game collection, ZIP replay, offline reports and the Windows dashboard. Maintenance, Island and Changes expose diagnostics without loading a model. |
| 4A | The standalone [inference trial](inference-trial.md) measures local startup, context use and streaming latency. |
| 4B | Assistant streams local text chat. Unloading the model retains completed turns in the running app. |
| 4C | Assistant attaches a dated island brief. When available, its validated Changes section compares the two latest distinct live ticks, showing the earlier date and tick, finding counts when comparable and up to five of the largest inventory changes. **View evidence** lets the player inspect it without inference. |
| 4D so far | [Product investigation](https://github.com/kayeleven/coi-command-center/pull/32) and [native tool calls](https://github.com/kayeleven/coi-command-center/pull/34) expose total stock, stored quantities, up to three completed months of flows and calculated coverage. |

**Send** and Enter use the latest displayed capture. Each answer keeps that capture through refreshes. A direct inventory question can bypass model selection. Other questions can use `inspect_products` twice for up to three products total. Switching saves keeps conversation history, so use **New chat** to isolate saves. Closing the app ends the conversation.

The **Production** and **Consumption** views in **Island** already show contributors for the last complete and current partial months. **Changes** compares the two most recent distinct live ticks in memory and resets on session or timeline changes. Live monitoring avoids duplicate notices while paused. Island Reports 2.2 still provides ZIP export and report history. None of these restores a dashboard conversation after restart.

## Next in 4D — “Where did we leave off?”

A player tells Assistant the sorting district is built but idle and research has expanded. They debate which route to test first. Tomorrow they want to ask “Does that still make sense?” Current chat survives a model unload, but the player must reconstruct the decision after quitting and manually separate saves. Another contributor lookup would help explain a flow, yet the player can already inspect it in Island. Losing the question behind that lookup affects every investigation.

Start with one short, player-approved local note that can carry a discussion across a restart. It might preserve a goal, a decision and its rationale, a dated observation and an unresolved question. Full transcripts, automatic summaries, capture storage and incident tracking can wait.

Keep the note’s source (live or archive), game ID, session ID, game date and tick when available. Compare those details with the opened capture before using the note in chat. [Changes](../reporter/changes.py) only tracks live readings in memory. Its baseline cannot identify a returning save after restart or validate a ZIP.

### Acceptance checks

1. Discuss two routes. Keep the chosen first test and why, identify the save and capture date, and leave a suspected blockage unconfirmed. Let the player inspect, correct or discard the note. An Assistant suggestion alone never records a decision.
2. Unload the model, quit and reopen. Before loading a model, recover the note. Reopen the same island at a later tick in a new session. Offer the matching game’s note for confirmation because a new session alone cannot establish continuity. Once confirmed, continue without retyping the plan. Show which context informed the answer. Use the latest displayed capture for current claims. A remembered reading remains dated even if its original capture is unavailable.
3. After restarting, load an earlier save of the same island. If the date or tick went backwards, flag the mismatch. Leave later decisions out of the discussion unless the player explicitly carries a plan over. Never import later observations as current facts.
4. Open an unrelated ZIP or switch islands mid-chat. Exclude the other island’s notes, turns and evidence. If identifiers are missing or the timeline is ambiguous, require player confirmation before attaching any context.
5. Mark the district commissioned. The next answer should revisit the original test against fresh evidence and stop treating the old idle status as current. Without a comparable baseline, say what still needs measuring.

## Continue Milestone 4 — work through a decision together

### Design before building

Start with an idea, even without a capture. “Should I keep primary sorting local or send everything through a central district?” Compare alternatives against a player priority such as keeping ore moving when one output backs up. Ask which outlets share a route, revise the tradeoff when the player changes a constraint, and agree on a small commissioning test and a sign of success. Carry that choice into the next session.

When the answer depends on sorter behavior, identify the mechanic to verify or propose an in-game test. Use version-matched knowledge where available. [Offline recipe reference #19](https://github.com/kayeleven/coi-command-center/issues/19) could help compare recipes. A historical recipe establishes past activity only. Exact machine counts need verified rates and configuration.

### Test the plan against supply

“Can I expand research and still rebuild my parts reserve?” Start from a selected product in Island or a question in chat. Move between the answer and its dated figures without copying a report. Compare no supply, recent flows and a proposed rate with the same deterministic calculation available without inference.

For 36 made, 59 used and zero dumped per completed game month, 23 extra units per month balances demand. Rebuilding 60 units over six months requires 33 extra per month at unchanged demand. Change the proposed demand and check that the result updates while the measured baseline stays intact. Check for a temporary construction spike before adopting recent use as the forecast.

### Investigate competing uses when they affect the choice

“Could I fuel the new haul route? What used the diesel?” Bring attribution into the conversation here. Success means the player can identify the main recorded draw, inspect it and decide which assumption to revise or measure before expanding. A correct tool call alone leaves that question open.

1. Ask “What consumed diesel last month?” on a synthetic capture. Compare the reported total, contributor names, quantities and shares in **View evidence** with **Island → Consumption**. Repeat for production.
2. Show the last completed month separately from the unfinished month. Preserve a measured zero and identify missing attribution in an older archive as unknown.
3. When contributor rows fail to reconcile, omit shares and explain the difference. If the excess matches dumping, state the numerical match without assuming its cause.
4. Keep results bounded. Disclose omitted contributors. Reuse the dashboard calculations in [coi.py](../reporter/coi.py) and the interpretation in [island.py](../reporter/island.py). Keep raw captures out of prompts.
5. Refresh during a lookup, then unload and reload the model. The completed turn must retain its original evidence. A follow-up uses the latest displayed capture. Opening evidence makes no game request.
6. A contributor type does not establish a machine count, current operation or local delivery. For an expansion forecast, ask for material gaps such as expected additional fuel demand and planned production.

### Follow a change from warning to inspection

Before unpausing, ask what is deteriorating relative to the current project. Prioritize a few service risks and explain what could change the assessment. Follow one into Maintenance or Island and back. With parts in stock and recorded maintenance use at zero, leave reserve unknown until observed. If the player reports an empty reserve, distinguish that report from measured use and suggest a local buffer check. Trace upstream only as needed, bounding traversal and handling recipe cycles.

Repeat with an intentional mining pause, then an expired or corrected note. Advice should change while measured draw stays visible. After a harvest, check the earlier stock low and avoid assuming foods are interchangeable. Full slag storage and stopped iron output warrant an outlet inspection without proving a blockage.

## Milestone 5 — did the intervention help?

- **Compare against expectations.** Retain original captures locally. Reopen a pre-commissioning baseline and a later reading. Show elapsed game time, gaps, partial periods and calculation sources. Test repeated paused ticks, reloads and unrelated saves. Reject false gains and avoid crediting the sorter for changes while it was idle. Compare actual flows with the target and ask what still needs local verification.
- **Follow recurring problems.** Group symptoms around a threatened service. Revisit a player-confirmed delivery problem, intervention and measured recovery. A vanished warning or disappearing demand cannot establish recovery. On recurrence, surface the previous explanation and check it afresh. Include unresolved incidents alongside project decisions when resuming.

**Comparison scope.** The pinned brief already carries validated live Changes when available. Keep [ordinary lookups](design.md#decisions-for-future-features) tied to one capture and treat notes as context. The open decision is how to extend validated comparisons beyond the latest two distinct live ticks to retained or player-selected captures while identifying both sources and keeping the result pinned.

## After Milestone 5 — add spatial evidence

Once persistent project history is usable, explore deliberate sharing of two game views with the player’s explanation. Reopen them with the correct island, dates and project. Flag obscured connections and conflicts with telemetry. Check capture cost and keep text investigations usable without images. Machine state, service reserves and actual local delivery still require appropriate observations or verified additional read-only telemetry.

## Unscheduled — spoken briefings

Try a local briefing in the Assistant’s usual voice and style. Verify that the briefing hotkey works while the game has focus without sending input to the game, mute stops speech immediately, the text remains available and a paused game never triggers an unsolicited repeat.

## How to evaluate each increment

Use public synthetic cases for repeatable checks. During real play, try one decision before unpausing, revisit it after a change and resume after a break. Record where the player had to restate context, copy figures or correct an unsupported claim, and whether the exchange changed the next inspection or design choice. Use that friction to reorder the next increment. Keep captures and personal history local.

Check the same evidence with inference off. Keep game access read-only and local model use under player control. During longer conversations measure time to a visible reply, usable context, memory use and impact on the running game. Check cancellation, unload and recall. [Cache investigation #25](https://github.com/kayeleven/coi-command-center/issues/25) can help explain delays across turns.
