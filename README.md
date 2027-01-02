# COI Command Center

COI Command Center is a Windows companion for Captain of Industry. See [Design decisions](docs/design.md) for how we interpret game data, how the dashboard works and the scope of the local assistant.

## Local assistant (optional)

Open **Assistant** in the Windows dashboard before or after loading a capture. Set up the [local model and server](docs/inference-trial.md) first. The first message loads the model. Press Enter to send or Shift+Enter for a new line. Replies render as Markdown while streaming. Formatting may change as a table or code block fills in. Chat requests direct answers with thinking disabled in the Gemma template. The standalone trial keeps its separate reasoning budget. User messages remain literal. Single line breaks in prose stay visible. Hover over a link to inspect its address. Links do not open automatically. The viewer disables raw HTML and external resource loading.

### Investigate a capture

1. Choose **Capture live** or **Open snapshot**, then **Assistant → View evidence**. Inspect the brief without starting a model. Without a capture, chat uses only the conversation.
2. Each question uses the latest capture displayed when you send it. Its B number identifies the evidence beside your message. The brief includes the source, game date and tick (capture start for live reads), up to six Island priorities, inventory and three completed months of electronics, mechanical parts and copper flows, maintenance use, up to four research inputs with recent positive use, and Changes counts and up to three inspection examples when comparable. A reserve entered on Maintenance is a player observation.
3. Refresh the dashboard before asking about a change. Once the refresh finishes, your next question automatically uses the new evidence. A refresh or reserve edit during an answer leaves that answer tied to its original brief. Sending a message makes no game request. Use **View evidence** to revisit earlier briefs used in the conversation. Each brief appears once per active discussion.
4. **New chat** clears the conversation and its pins. The dashboard capture remains available. This detaches the active discussion note without deleting it. Closing Command Center ends the chat session.

Click **Send** or press Enter. Direct stock questions such as “How much concrete do I have?” look up the matching product before the model answers. “Concrete” matches “Concrete slab” when the catalog has no separate “Concrete” entry.

With a capture loaded, the model can call the local `inspect_products` tool, read the results and request more detail. A turn allows two calls covering up to three products in total. The second call can pick up named products the first missed. For planning questions with more than three matches, the Assistant lists the names left out in the chat panel and **View evidence**. General conversation can finish without a lookup. For planning questions that mention a recognized product, the Assistant requires a lookup first. It can recognize a unique adjacent-letter swap such as “deisel” for “Diesel”. If a tool call fails, a warning appears and the Assistant retries once with available evidence, including directly matched planning products. An interrupted answer stays marked incomplete and the question returns to the message box for you to resend.

Try “Will my diesel support a major expansion, and which products look tight?” The tool measures current stock and recent flows. An expansion forecast also needs the planned increase in demand and supply. Check the model’s conclusions against the figures.

Open **View evidence** and select the investigation by turn to check the exact results. They include total and stored quantities and up to three completed months of production, consumption and dumping. Coverage uses the displayed completed months even when Island shows no warning. Without supply, stock is divided by average consumption. At recent net draw, stock is divided by average consumption plus dumping minus production. Missing inputs leave the affected estimate unknown. Zero consumption and no net draw are labelled separately. The tool lists the capture’s display names. The Assistant rejects out-of-catalog calls and marks ambiguous names unknown. The model can select the wrong product or misread figures. Completed results stay in chat history until **New chat**. The model receives selected evidence only and cannot see screenshots. Island stock alone cannot establish delivery.

### Resume an engineering discussion

Open **Assistant → Discussion note** to inspect one local note without loading the model. With a capture displayed, write a goal, decision and next check in up to 1,500 characters. **Save & use** replaces the previous note and dates it to the capture shown in the dialog. For example, “The sorter is built but idle. Test the east route first and check the overflow.” Only text you enter is saved.

After restarting, load the island and choose **Use saved note** to confirm the plan still applies. Compare the dates and ticks, especially after a session change or when IDs are missing. On an earlier timeline, **Carry over plan** keeps the text editable. Remove observations from the later save and choose **Save & use** to date the plan to this capture. On a different known island, **Start new note** opens a blank editor. Saving replaces the single note across all islands.

**Note active** means each question includes that dated player context alongside the latest brief. Open the note to correct it or choose **Discard saved** to delete it. First saving or attaching a note keeps the current discussion. Discarding an inactive note also preserves it. Replacing or discarding an active note starts fresh context. Opening a ZIP, switching between live and archived data, or a live refresh with changed or missing game/session identity or a backwards timeline starts fresh context too. A notice tells you when the note detaches. If the save changes while editing, copy the draft before closing. A failed write leaves the editor open for retry. Earlier turns remain visible until **New chat** but are excluded from subsequent requests. An answer already underway keeps its original evidence.

The note, source, game and session identifiers, date and tick are stored in plain text in `%USERPROFILE%\.coi-command-center\discussion.json`. No transcript or capture is saved there. The local model receives the active note with its source, date and tick. Game and session IDs stay out of the prompt.

### Model controls

- **Unload model** releases the local server and keeps completed turns for the next request. The default idle timeout is 15 minutes. Choose 5, 15, 30 or 60 minutes, or **Manual only** for this session.
- **Stop and unload** cancels a pending turn. Interrupted or truncated answers stay marked incomplete and are excluded from later prompts. Edit or resend the restored message.
- Chat uses one 32,768-token slot and sends the active discussion each turn. If it fills up, shorten your message or start a new chat. Context and reply limits keep the model loaded until the idle timeout or manual unload. If the server exits unexpectedly, the dashboard reports the exit code and reloads on your next message. There is no automatic summary or persistent conversation storage.

## Local inference trial (optional)

[Measure a local llama-server session](docs/inference-trial.md) with synthetic data using **Inference Trial.cmd**. This standalone experiment runs separately from the dashboard.

## Start Command Center on Windows

Install 64-bit Python 3.11 or 3.12 with the Windows Python launcher. Double-click **Command Center.cmd** in the project root. First launch creates a local `.venv` and downloads PySide6 Essentials from PyPI. Once installed, the dashboard runs offline.

1. For a live reading, load your island, run `web_api_start` in the game console and choose **Capture live** (F5). Alternatively, choose **Open snapshot** (Ctrl+O) or drop a current or legacy Island Reports ZIP onto the window.
2. Compare island totals and stored quantities at capture with flows for the last complete game month. The bars show the fraction in storage. Dates use month-first game time (Jul 10, Year 26). Month headings such as Jun Y26 mean June of game year 26. A dash in the history table marks a month before the game began. Below the inventory figures, compare [three completed months of maintenance use](docs/design.md#interpreting-service-history). A dash means the share cannot be calculated.
3. Type the reserve percentage observed at capture or click − and + for single points. Hold either button to jump to the next multiple of five and keep stepping by five. Scroll over the field for one point per wheel notch. Leave the field empty for an unknown reading. From blank, + sets the reading to zero. **Reset** returns it to unknown. Opening another snapshot clears the reading. The app never edits the ZIP.
4. Use **Copy report** to copy the text investigation to your clipboard.

![Offline maintenance dashboard with synthetic data](docs/dashboard.png)

### Explore the island

Select **Island** after loading an archive or a live capture. Inspect the reporter's ranked findings, search for a product by name or ID, and click column headers to sort. **Copy report** copies the capture label and inspection list.

The resource list includes inactive products with statistics. Catalog entries without statistics are excluded. Select a row and choose **History** to compare production, consumption and dumping across up to six completed game months. Missing readings appear as unknown. Some older archives lack disposal history. Live refresh retains your tab, detail view, search and selected product when available.

![Island explorer with synthetic data](docs/island.png)

### Investigate a resource

On **Island**, choose **Production** or **Consumption** beside History. Select a resource to see which recipes, machines or other contributors the game recorded for the last completed month and the current partial month. Switch products to compare them in the same view. Both live readings and saved ZIPs use the source reports in that capture.

For a recipe that names the selected product, **Consumption** shows the outputs and **Production** shows the inputs. Hover over the recipe for the full equation. Outputs keep the game's order. Bold marks the first output, which may be one of several useful products. The smaller label identifies the machine type. The API groups activity by type and cannot tell you how many individual machines or vehicles contributed.

Each share is a contributor’s quantity divided by the reported total for that period. When quantities are incomplete or their sum differs from the total, the panel explains why shares are omitted. For consumption, the panel flags an exact match between the excess and the recorded dumping for that period. A dash means no share can be calculated. Missing attribution is unknown. A reported zero remains zero. The records do not establish delivery to a specific building or whether a machine is running now.

![Consumption by contributor for two periods using synthetic data](docs/consumption.png)

### Compare live captures

Select **Changes** after a live read. Let the game advance and press **F5**. The dashboard compares the two most recent distinct live ticks in memory. The interval counts game date boundaries. Inventory differences cover that interval and can include part of a month. The largest drops in island totals appear first. Click any column heading to sort, then click again to reverse the order. Unknowns stay last. Refresh keeps your sort order and **Copy report** uses it too. Unchanged rows are hidden unless a value is unknown.

**Continuing** lists current details for findings where the same rule applies to the same product in both captures. **No longer listed** shows the earlier finding and does not establish recovery. Check **Island** for current evidence. The dashboard withholds finding comparisons when product coverage changes, ranked checks fail or disposal history is missing. It also skips this comparison if only one capture has completed service readings for a product, attributed activity for last month or lifetime, or a current month or year source report. An empty current month or year report still counts as available. Inventory differences remain available.

Repeated reads at the same tick keep the prior comparison point. Failed reads and archive previews leave live history alone. A new game or session, a backwards tick or date, or closing the app resets the comparison.

![Changes between two synthetic live captures](docs/changes.png)

### Monitor the running island

Start with **Capture live**. In the **Auto refresh off** menu beside the tabs, choose **Every 15 seconds**, **Every 30 seconds** or **Every 60 seconds**. Each wait starts when the previous read finishes. **F5** requests an earlier read when idle. Only one capture runs at a time. A failed read leaves the previous view in place and schedules a retry. Automatic reads wait while you adjust the maintenance reserve. As with manual reads, the reserve applies only to the observed capture.

A dated **Inspection changes** banner shows the latest group of new and no-longer-listed findings. Choose **Details** to read them without leaving your tab. **Dismiss** clears the notice. A quiet refresh keeps the last notice available, even after the Changes tab moves on. A newer group replaces it. Inspect the current Island list before acting on an older notice.

Monitoring keeps checking while the game is paused. Another read of the same tick cannot raise a fresh notice. The same evidence checks as **Changes** apply. Loading another save or moving backwards in time clears the notice. Select **Auto refresh off** to stop. Opening a ZIP or closing the window also stops monitoring. Notices are silent, in-app only and kept in memory.

![Live monitoring with a synthetic inspection notice](docs/monitoring.png)

### Windows setup details

The launcher checks for 64-bit Python in order of preference (3.12, 3.11, 3.13, 3.10, 3.9). If an existing `.venv` is incompatible or incomplete, close the app, rename that directory to an unused name such as `.venv-backup` and run the launcher again. The launcher leaves the old environment intact.

For manual setup, run these commands in PowerShell from the project root. Substitute `-3.11` if using Python 3.11. For dependency updates in a working environment, run just the pip command.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe reporter\dashboard.py
```

### Refresh the running island

**Refresh live** (F5) reads the local game API once in the background. The age counter measures time since the last successful read. Pause the game for a more consistent snapshot. A manual reserve reading carries over only when the game, session, date and tick all match the previous live capture.

If a read fails, the previous view stays available. Check that the API is running, pause and press F5 to retry. Opening a ZIP takes priority over a pending live request. Press F5 after switching to queue one fresh read. Live data comes from several requests within one game day, so only archives display an exact tick. When finished, run `web_api_stop` in the game console. The dashboard makes read-only requests to `127.0.0.1:3073` and keeps captures in memory.

![Live maintenance view with synthetic data](docs/live.png)

For ZIP export and persistent report history, use [Island Reports 2.2](reporter/README.txt) via `reporter/Start.cmd`. The [command-line report](#offline-maintenance-check) shares the dashboard's maintenance analysis. Both older tools still work without Qt. Local chat is available in the Windows dashboard’s **Assistant** tab.

## First investigation

Investigate a maintenance outage from a saved capture, even with the game and model offline. The player can report a 0% reserve. Show that reading with its date and source alongside electronics and mechanical parts inventories, their actual maintenance use last complete month, and copper production. Without a reading, show reserve as unknown. Explain what to inspect next without guessing which building or route failed.

## Build order

See the [project roadmap](docs/roadmap.md) for shipped milestones, the proposed next design discussion, evaluation during play and longer-term plans for history and visual collaboration.

## Regression tests

Run `.venv\Scripts\python.exe -m unittest discover -s reporter -v` from the project root. Without PySide6 the dashboard suite skips. Private snapshot tests skip unless both paused-26-7-10.zip and legacy-26-7-10.zip are available in reporter/fixtures. Keep captures, personal history and model weights local.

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
