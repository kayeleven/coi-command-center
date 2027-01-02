# COI Command Center — Product Vision

## Purpose

COI Command Center is a persistent, state-aware engineering companion for Captain of Industry. It helps the player understand, troubleshoot, design and improve their island by combining game telemetry, historical analysis, game knowledge, player observations and natural conversation.

The goal is to enrich the experience of playing the game, not to automate the game or replace the player's judgment. The player remains the engineer: deciding what to build, how to organize the island, which tradeoffs to accept and when to act. Command Center helps the player see the system more clearly, reason through decisions and learn from the results.

Success is a better gameplay experience, not a larger collection of statistics.

## Why this product exists

Command Center grew out of an existing way of playing. The player would share reports and screenshots with an external AI assistant, explain what they were trying to accomplish, investigate problems together, implement changes and return to discuss the results.

The original reporter reduced the effort required to communicate the island's state. As the reports improved, they also exposed the limitations of treating an island as a collection of material balances. More detailed reports did not eliminate the need for dialogue, player knowledge or direct observation.

Command Center brings that collaborative experience into a local application alongside the game. Instead of repeatedly exporting reports, reconstructing context and describing past decisions, the player should be able to return to an ongoing investigation or design discussion with access to the pertinent evidence.

The dashboard, historical store, diagnostic engine, game knowledge and local Assistant serve this purpose. They are complementary capabilities, not separate products competing for priority.

## The intended experience

The player can begin with a question, an observation, a chart, a production problem or an idea for a new district. An interaction need not begin with a dashboard or a warning.

Command Center should support these recurring activities:

| Activity | Representative question |
| --- | --- |
| Situational awareness | Is anything deteriorating that I haven't noticed? |
| Troubleshooting | Why has this production chain stopped when I appear to have enough inputs? |
| Engineering analysis | What additional production would stabilize this supply, and what would rebuild my reserve? |
| Design collaboration | How should I organize the sorting and material distribution system so that one blocked output doesn't stall everything? |
| Game knowledge | How does this mechanic work, and how does it affect the design I'm considering? |
| Planning | What constraints should I resolve before expanding research or commissioning a new district? |
| Progress assessment | Did the change I made improve the situation, and what is still unresolved? |
| Continuity | What was I working on the last time I played, and what should I check before unpausing? |

These are related parts of an ongoing activity. A troubleshooting discussion can become a design conversation; a design can become a project; a project can become a before-and-after investigation.

The experience should accommodate both brief questions during play and longer, iterative engineering conversations. The player should be able to move naturally between conversation and visual exploration without manually copying a report or restating facts already available to the application.

The Assistant should be an informed collaborator rather than a report summarizer. It should be able to challenge assumptions, explore alternatives, explain tradeoffs, recognize uncertainty and ask a useful follow-up question when the evidence is insufficient.

Not all interactions require a live island connection. A paused game, a recorded capture or a hypothetical design should also be useful starting points.

## Lessons that shape the product

Previous gameplay investigations establish why evidence, context and conversation need to work together.

| Experience | Product implication |
| --- | --- |
| Maintenance failed while Electronics and Mechanical Parts remained in aggregate inventory. Maintenance consumption had disappeared. | Supply-chain health is not equivalent to stock on hand. A delivered service needs its own evidence; disappearing demand may signal failure. |
| Gravel output stopped despite abundant Rock. The player identified delivery problems and intentionally stopped mining rock to avoid overloading sorting. | Inventory, local delivery and operational intent are distinct. A plausible symptom is not a confirmed cause. |
| Potato stock nearly ran out before a harvest restored it. | Inventory history, minima and replenishment patterns matter alongside rolling average flows. Food products cannot be assumed interchangeable. |
| Construction demand temporarily exhausted material reserves. | Historical consumption is not automatically the steady-state demand that should drive a forecast. |
| A sorting district was built but not yet commissioned. Island-wide figures changed before it was used. | Project intent, implementation and operation are separate states. Timing and correlation do not establish causation. |
| Maintenance recovery was visible in game screenshots, not established by the material report. | Player observations and visual evidence can supply information that telemetry cannot. |
| Similar maintenance problems recurred later. | The application should learn from prior investigations without assuming the same symptom always has the same cause. |

The central lesson is that understanding the island requires knowing both what the island is doing and what the player is trying to achieve. Neither source is independently sufficient.

## The roles of the application and the Assistant

Command Center is an integrated companion with two equally legitimate ways of interacting: direct analytical exploration and conversational collaboration.

### Analytical application

The application collects and preserves evidence, performs validated calculations, exposes useful visualizations and supports independent investigation. It should provide useful answers without a model, including when the player chooses not to load one.

The dashboard should help the player understand the current state, important changes, supply margins, potential service risks and historical context. It should allow detail to be explored on demand rather than presenting every metric as equally important.

### Assistant

The local Assistant is central to the intended product experience but optional at runtime.

Its purpose is not merely to describe dashboards in prose. It should bring evidence together, investigate questions, reason about the player's intentions, help compare possible designs and carry useful context across interactions. It should use shared analytical capabilities rather than recalculate or re-create the application in conversation.

The Assistant should be able to make useful progress when evidence is incomplete. Knowing which explanation remains plausible, which assumption matters and what the player could check next is valuable even when no definitive diagnosis is possible.

A question should drive retrieval of relevant measurements, history, knowledge and observations. Large raw reports should not need to be inserted into every prompt. The player should be able to inspect the evidence behind a substantive claim and move to the relevant view or investigation.

The distinction matters: **inference is a runtime dependency the player can choose to use; conversational engineering collaboration is part of what this product is intended to deliver.**

## Evidence, intent and memory

Different forms of information should retain their identity and provenance:

- **Game observations:** measurements and original captures, scoped to the relevant island and game time.
- **Derived analysis:** reproducible calculations, trends and diagnostics with visible inputs, periods and assumptions.
- **Game knowledge:** mechanics, recipes, machine rates and other reference information, with version and applicability where relevant.
- **Player observations:** actual in-game conditions, explanations, corrections and deliberately captured screenshots.
- **Player intent:** goals, planned architecture, deliberate pauses, reserve policies, priorities and decisions.
- **Investigations and projects:** open questions, hypotheses, interventions, rejected explanations and recovery criteria.
- **Scenarios:** hypothetical rates, future layouts and proposed changes, clearly separated from the observed island.

Persistent memory should help the player resume work, not simply accumulate chat transcripts. A prior discussion may establish that a plan changed, a building was intentionally idle or a transfer route was suspected but never verified. That context should remain accessible with its original scope and date.

Observations can become stale. A player correction should inform subsequent interactions without being treated as a timeless fact. Different saves and reloads must not silently share incompatible operational state or create false trends.

Conversation continuity should survive ordinary use of the application, including returning after a break and changing or unloading a model. How much history is retained, summarized or retrieved is an implementation decision; the important outcome is that the player does not repeatedly have to reconstruct relevant context.

## Engineering collaboration and planning

Command Center should support prospective design as well as retrospective diagnosis.

The player may want to discuss an entirely new production district, evaluate a change in logistics, find a sustainable production rate, design for resilience or prepare for a new technology. The Assistant should be able to engage in that discussion even before there is telemetry for the proposed system.

It should:

- Explore alternatives and their tradeoffs, rather than prescribe one universal build order.
- Distinguish current demand, target demand and hypothetical demand.
- Calculate material balances, supply margins, reserve recovery and other reproducible quantities through reliable analytical tools.
- Use verified game mechanics and recipe information where exact conclusions depend on them.
- Make assumptions explicit, identify unresolved design questions and allow the player to refine them.
- Help establish a baseline, identify indicators of successful implementation and revisit the results.

More detailed simulations, machine counts or topology analysis may become useful as reliable data becomes available. They are not prerequisites for useful engineering discussions.

Visual collaboration can complement this workflow. A deliberately shared image of an in-game layout and the player's explanation can add spatial context to a discussion. Images should be associated with the relevant island, time or project when useful, and their limitations should remain clear. Command Center should not pretend to see a game state it has not actually observed.

## Operating principles

### Evidence before certainty

Island-wide stock is not proof of local availability. Historical source attribution is not proof of current machine configuration. Correlation is not proof of causation. Missing data is not zero.

Distinguish observed facts, calculations, player reports, verified game knowledge, inferences and hypotheses. Make the limits of aggregate telemetry visible. Ask for a discriminating observation when the current evidence cannot resolve an important question.

### Reliable analysis, useful reasoning

Use validated application calculations for arithmetic, calendar alignment, comparisons, projections and other repeatable analysis. Share calculations across reports, visualizations and conversational tools.

Use the model for interpretation, investigation, communication and collaboration. A fluent answer is not a substitute for a correct result or a useful next step.

### Attention is a limited resource

Prioritize meaningful changes and plausible service risks over exhaustive warning lists. An intentional pause, temporary construction campaign or full buffer can be entirely appropriate. Repeated notifications should not disrupt play or create false urgency.

An alert disappearing does not establish that the underlying problem was resolved.

### Local-first and unobtrusive

Run alongside the game without making the normal gameplay experience materially worse. Model selection, resource consumption, context management and responsiveness should be evaluated against realistic interactions and measured on the target hardware.

Avoid coupling the product vision to a specific inference runtime, model, user-interface framework or tool schema. Local gameplay data and history remain under player control; do not silently transmit them to external services.

A player focused on the game should be able to request a short briefing without switching windows. A consistent Assistant personality can make the conversation feel familiar while keeping the evidence and uncertainty clear. Speech should be optional, generated locally and easy to silence at any time. The same information should remain available as text.

### Player authority

Keep game integration read-only. Command Center helps the player decide and understand; it does not autonomously manipulate the island.

No model-generated recommendation should silently become a confirmed observation, project decision or game action.

## What this product is not

- An autonomous factory controller or AI that plays Captain of Industry for the player.
- A generalized local AI platform whose success is measured by model support or inference benchmarks.
- A comprehensive replacement for the game's own interface.
- A statistics dashboard with a chat box added only to paraphrase the numbers.
- A mandatory build-order guide or factory blueprint optimizer that removes the design decisions the player enjoys.
- A system that must collect every possible telemetry field before it can be useful.

Useful reporting, robust dashboards and model infrastructure are important foundations. They should not become independent ends that displace the experience described here.

## What success looks like

The following examples are product-level acceptance narratives, not prescribed feature implementations or requirements for the next milestone.

### Return to the island

After a break, the player opens Command Center before unpausing. They recover the intended sorting-district design, its commissioning status, the unresolved maintenance issue and what they planned to inspect next. They can investigate changed conditions using the dashboard or ask the Assistant for a concise assessment. Relevant context survives an application restart.

### Investigate and learn

The player reports zero maintenance despite abundant parts. The application supplies the relevant flows and history; the Assistant distinguishes apparent stock from service delivery, identifies missing evidence and helps narrow the next inspection. The player confirms the actual local delivery problem. Later, Command Center helps evaluate recovery and retains the incident as context if similar symptoms recur.

### Design, build and evaluate

The player wants to expand research while reorganizing ore sorting. They discuss alternate approaches, game mechanics, expected demand and the island's constraints. They select an approach and retain its assumptions or baseline. After commissioning, they compare measured changes with expectations, using images or direct observations when necessary, without automatically treating correlation as proof of success.

Success is the ability to sustain these interactions with minimal friction, accurate evidence, useful reasoning and enough continuity to make the next conversation better than the last.

## Relationship to the roadmap

This vision describes the intended product and the experiences that justify its development. The roadmap describes the current implementation, proposed milestones and the most useful next increments. It may evolve as technical constraints, gameplay experience and evidence change.

A milestone can deliver useful infrastructure without completing the companion experience. However, the roadmap should make clear how that infrastructure contributes to a coherent player interaction, and should regularly deliver end-to-end improvements that can be exercised during real play.

Evaluate progress by the quality, reliability and continuity of those interactions—not merely by the number of views, tools, metrics, supported models or completed milestones.

When prioritizing proposed work, ask:

1. Which player interaction does this improve?
2. What information, friction or failure currently limits that interaction?
3. What is the smallest useful improvement that can be evaluated in context?
4. Does it preserve the product's evidence, player-control and local-first principles?

The vision is not a promise that every capability will exist immediately. It is the direction against which implementation and roadmap decisions should be judged.
