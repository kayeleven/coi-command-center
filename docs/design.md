# How Command Center investigates an island

The first question is whether the island can deliver a service. Consider a player who reports an empty maintenance reserve while the island still holds electronics and mechanical parts. An inventory total tells us how much exists across the island. It cannot tell us whether either input reached a particular maintenance building.

## What a useful answer looks like

| Evidence | What it supports | What to inspect next |
| --- | --- | --- |
| Player reports 0% reserve at capture | The player observed a depleted reserve at that time | Check current maintenance demand and building status |
| Both inputs are in stock now | The island has materials at the capture tick | Check local input buffers and delivery access |
| No maintenance use last complete month | The recorded flow was zero for that period | Check whether the inputs arrived later and whether the process was running |
| No copper production last complete month | Local replenishment may be at risk | Check existing copper stock, imports and electronics production |

If an old snapshot lacks the maintenance series, report **unknown**. If the player provides no reserve reading, leave it unknown too. Neither gap justifies diagnosing a broken route. The [offline report](../README.md#offline-maintenance-check) implements this first investigation.

## Interpreting service history

For maintenance, settlement and fuel use, count consecutive measured zeros back from the last completed month. Stop at missing data or positive use. Ignore the partial current month. After three consecutive zeros, report at least the observed streak length and look back up to twelve months **before** that streak. Count known and active months separately. Missing months never count as inactivity.

| Earlier evidence | Interpretation |
| --- | --- |
| Six or more months with positive use | Established interruption |
| Three to five months with positive use | Possible interruption |
| Fewer than three active months, all twelve known and a prior return to use after an idle period | Intermittent demand |
| Other sparse or incomplete evidence | Limited history |

The classification describes a gap in recorded use. It cannot establish the cause or whether the service has failed. A truncated capture can lose the baseline entirely. Keep showing the observed streak even then. General alerts skip service and product combinations with no evidence of use anywhere in the available counters or history. The maintenance view always examines both named inputs.

The dashboard and CLI show the latest three completed months in chronological order. Short histories are padded with unknowns on the left. The last column matches the maintenance figure in Material Flow. An isolated zero can reflect intermittent demand.

A reserve observation describes the capture date. At zero, check the maintenance buildings and input buffers immediately. A full reserve can explain reduced demand. Without a reading, verify the reserve in game. A sustained gap warrants inspecting demand and deliveries but cannot identify a failed route.

## Decisions for future features

- **Preserve the evidence.** Keep live collection read-only and retain ZIP replay, including older formats. Identify the capture, game date, tick and period behind each result. Keep player observations dated and separate from API readings.
- **Calculate once.** Share calculations across exports, the dashboard and chat. Separate partial months from completed months, account for dumped material and check flows against observed inventory changes. Explain discrepancies instead of silently adjusting totals.
- **Make warnings actionable.** Rank incidents by their impact on services. Group related symptoms and suggest a check that could distinguish competing explanations. A paused tick should never generate a fresh incident on its own.
- **Keep the desktop usable offline.** The planned native dashboard should make live and archived data easy to distinguish. Preserve the existing reports and let players drill into an alert without starting a model.
- **Bound the assistant's role.** Give local chat a small set of read-only queries tied to one capture. Use calculated results for arithmetic. Label hypotheses, cite observations and ask for missing information. A recipe seen in history proves only that it ran at some point.
- **Keep plans separate from history.** A proposed factory expansion is a scenario until a later capture shows what happened. Compare before and after within the same save and flag reloads or discontinuities.

## Review a new diagnostic

Test a real zero, an absent field and a partial period. Replay the same capture with the model offline. Check that each conclusion still follows from the available evidence and that a player can tell what to inspect next. Use synthetic examples in public tests and keep personal captures local.
