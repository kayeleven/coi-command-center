# COI Command Center

A native Windows companion for Captain of Industry. Development starts with the working Island Reports 2.2 collector in [reporter](reporter/README.txt). Double-click `reporter/Start.cmd` to use the existing reporter. Live reports share the existing local history database.

## First milestone

Investigate a maintenance outage from a saved capture, even with the game and model offline. The player can report a 0% reserve. Show that reading with its date and source alongside electronics and mechanical parts inventories, their actual maintenance use last complete month, and copper production. Without a reading, show reserve as unknown. Explain what to inspect next without guessing which building or route failed.

## Build order

1. Preserve ZIP import and read-only live collection. Give every calculated value a capture, period and source. Test missing values, dumping, partial months, paused ticks and save reloads.
2. Build a PySide6 second-monitor view with live and archive modes, capture age, ranked incidents, changes, product history and dated player observations. Reuse the same calculations for reports and drill-downs.
3. Start or connect to a local model. Pin each investigation to one capture. Expose only bounded read tools for overview, products, history, attribution and dependencies. Show evidence beside answers. Keep the dashboard usable when inference stops.
4. Replay the maintenance case and other diagnostic scenarios. Reject invented service readings or machine states. Measure latency, VRAM and gameplay impact before picking a model.
5. Add project notes, session resume and before/after comparisons. Add optional local spoken summaries, personality, mute and briefing hotkeys. Suppress repeated alerts while paused.

## Regression tests

From this directory run `python -m unittest discover -s reporter`. Private snapshot tests skip unless both paused-26-7-10.zip and legacy-26-7-10.zip are available in reporter/fixtures. Keep captures, personal history and model weights local.

See [Contributing](CONTRIBUTING.md) for the issue and PR workflow.

## Offline maintenance check

From the project root, substitute your snapshot path and the reserve you observed in game at that capture.

```sh
python reporter/maintenance.py "reporter/fixtures/paused-26-7-10.zip" --reserve 0
```

Omit `--reserve` if you have no reading. The observation applies only to this run. Legacy captures may lack maintenance usage, which appears as unknown.
