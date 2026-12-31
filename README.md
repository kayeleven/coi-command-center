# COI Command Center

COI Command Center is a Windows companion for Captain of Industry. See [Design decisions](docs/design.md) for how we interpret game data and what the planned dashboard and local assistant should do.

## What runs today

- **Desktop:** Double-click `reporter/Start.cmd` to open [Island Reports 2.2](reporter/README.txt). Its interface is unchanged. Opening a ZIP here shows the existing reports. Live reports share the existing local history database.
- **Command line:** The new [offline maintenance check](#offline-maintenance-check) reads a saved ZIP directly. It has no desktop button yet.

The native Command Center dashboard and local chat are planned. The optional `archive/` folder holds local legacy files and is excluded from Git.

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

Open PowerShell in the project root. Replace the example path with your saved ZIP. The ZIP can stay anywhere on disk.

```powershell
py -3 reporter/maintenance.py "C:\path\to\snapshot.zip"
```

If you observed an empty reserve at the time of capture, append `--reserve 0`. For example, with a local test capture and Python on your PATH:

```sh
python reporter/maintenance.py "reporter/fixtures/paused-26-7-10.zip" --reserve 0
```

Omit `--reserve` if you have no reading. The observation applies only to this run. Legacy captures may lack maintenance usage, which appears as unknown.

## License

COI Command Center is an unofficial companion for Captain of Industry. The project's source code is available under the [MIT License](LICENSE).
