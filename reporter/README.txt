ISLAND REPORTS   /   Captain of Industry   /   2.2

Extract the entire ZIP. On Windows, double-click Start.cmd.
Requires Python 3.9+ with Tcl/Tk (included in standard python.org Windows installs).
No pip packages, web server of your own, or game mod required. Leave the launcher
window open while using the app. Keep your previous script separately if desired.

Load your save and run web_api_start in the game console. Click Summary.
Auto-copy is on initially. Paste into chat with Ctrl+V. Disable Auto-copy
to inspect reports without changing the clipboard. Only read-only GET requests
are made to http://127.0.0.1:3073. Leave cross-origin permissions disabled.
When finished, web_api_stop stops the game's API.

Summary    Ranked diagnostics and active material table.
Full       All tracked products plus monthly series and partial totals.
Alerts     Ranked diagnostics and compact system indicators.
Changes    Inventory, storage and lifetime flow changes since the preceding live report.
Detail     Enter comma-separated names like Iron, Iron ore, Coal, Slag.
           Exact names/IDs take precedence over partial name matches.
           Shows supplier/consumer shares for last and current partial month.
Open ZIP   Preview a legacy seven-file or new nine-file snapshot. Live switches back and captures.
Save ZIP   Write the collected API responses for later review or sharing.
Screenshot Save the game's current camera view as JPEG, live only.
Folder     Open %LOCALAPPDATA%\COI-Reports for exports and history.sqlite3.

Each live text report, including Changes, records one compressed snapshot per
game/session/tick in SQLite. Use Changes FIRST after playing to compare against
your last report. Repeating a report while paused does not advance the baseline.
Reloading starts a fresh baseline so separate timelines do not mix. Older sessions
remain in SQLite. ZIP previews and file saves do not advance the baseline.
There is no automatic cleanup. Close the app before backing up or moving the DB.
The database is local. Exports include game and session IDs.

Reading the reports
Observed describes API readings. Calculated describes arithmetic and pattern
rules. Possible suggests an inspection target. The summary and alerts show
up to eight ranked exceptions plus system indicators. Full lists all findings.
At zero with use ranks first, followed by critical reserve and shared-output
risks, then other supply, disposal, activity and storage observations.

Live captures request 120 days of quantity/stored and 24 months of flows.
Flows include disposal, production origins and specific uses. Sources cover
last month, this month, this year and lifetime. Category counters are subsets
of totals. Never add them to the totals. Full and Detail show nonzero category
totals for the last completed month. Old snapshots retain their original data.
Missing disposal is marked unavailable and legacy net uses made minus used.
Keep diagnostics.py next to coi.py. No database migration is required.

Made3 and Used3 average up to three completed months. Net3 and Net12 deduct
use and reported dumping over up to three and twelve months. Peak is the
highest observed month in the returned window. Installed capacity is unknown.
The final history entry is partial. Daily Low/High uses up to 30 closes.
Chg uses up to 31 closes for 30 intervals. Today compares now to the last close.
Gross mo divides quantity by Used3 assuming supply stops. Draw mo divides
quantity by the magnitude of a negative Net3. A dash indicates unavailable
or inapplicable data. Both estimates assume historical rates continue.
An intermittent product has at least two active months, at most half the
window active and at least one intervening inactive month. Check Detail for
gaps between active months. These do not predict a specific harvest date.
Crop attribution and recorded settlement use do not establish food eligibility.

Gross cover of at most three months with falling stock or a recent deficit
triggers a reserve check. Net draw under twelve months is a secondary warning
for regular production. Maintenance, fuel, water and settlement materials get
higher reserve priority. A category active in at least six of the last twelve
months and unused in the last three prompts a demand and delivery check.
All thresholds are heuristics. An idle recipe may have been paused deliberately.

Accounting and API limits
Monthly quantity and stored matched daily maxima in the captured save.
The application uses the start dates and 30-day game months to find the two
daily closes bounding each completed month. The last month's residual is
actual quantity change minus (made - used - dumped). Missing boundaries
disable that calculation. Pollution is excluded from the physical summary.
Water and some other products still show unexplained residuals. Farm water
may be local. Its availability to the wider network is unknown. Source rows
can include disposal even with zero reported use, or disagree by small amounts.
Detail suppresses percentages when attributed rows disagree with the total.

Stored/Cap describes the API storage measure only. Some products have more
quantity than capacity. Mixed mined material even showed 220 stored with zero
quantity. Historical capacity is unavailable except in recorded snapshots.
A full reading alone cannot establish blockage. Shared-output checks require
a declining, deficit product and an accumulating recipe co-product at reported
capacity or with interrupted dumping. The evidence can span different periods.
Recipe links describe observed activity by machine type. Historical equipment
may have changed. A process absent from all source windows cannot be mapped.
Entity types like farms are aggregated and do not establish recipe links.

The API lacks building pause reasons, buffers, routing, maintenance reserves,
grid status, workforce and settlement health. Check these in game. Brief
interruptions between samples may be missed. Pause for tick-aligned captures.
Changes uses lifetime counter differences within a session, even with unchanged
stock. Reset counters and missing dumping counters prevent residual checks.

Regression fixtures
fixtures/paused-26-7-10.zip and fixtures/legacy-26-7-10.zip contain live API
responses from tick 183782 with game/session IDs replaced. The expanded
fixture includes monthly levels to verify their aggregation. Normal captures
need only monthly flows. Run python -m unittest for offline validation.

Optional CLI from this folder
  python coi.py
  python coi.py alerts
  python coi.py full
  python coi.py diff
  python coi.py product Iron "Iron ore" Coal Slag
  python coi.py Diesel
  python coi.py export
  python coi.py screenshot
  python coi.py --zip "coi-snapshot.zip" --no-copy
  python -m unittest
