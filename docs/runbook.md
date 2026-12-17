# Runbook

The live automation is not in this repo. Per venue it lives in three places:

| Piece | Where it lives | What it does |
| --- | --- | --- |
| Weekly scheduled task | The owner's Claude account (cloud scheduled task) | Fires Thursday 1 PM Central, scans Dropbox, writes the snapshot, drafts alerts |
| Auto-formatter | A Google Apps Script in the owner's Google account, own weekly trigger | Freezes the header and red-highlights expiring or lapsed rows |
| Connectors | The owner's Claude account (Dropbox, Google Drive, Gmail) | Read HR scans; write Drive sheets; create Gmail drafts |

This repo is the master copy you edit from. After editing here, apply the change to
the live pieces. The two venues are fully independent: separate Dropbox, Drive home
folder, scheduled task, and Apps Script project. A change to one never affects the
other.

## Verify a weekly run happened

1. Open the venue's Drive home folder.
2. Confirm a new `YYYY-MM-DD` subfolder for this week's Thursday exists with
   `Employees` and `Contractors`.
3. Open `Employees`. In the Run Log side table, `Completion Status` = `Complete` and
   `Run Date` matches.
4. If any cert was within 30 days or lapsed, check Gmail **Drafts**. The job drafts;
   a human reviews and sends.

If the newest subfolder is older than the most recent Thursday, the run did not
happen. See "Missed run" below.

## Change the schedule

- Current: cron `0 18 * * 4` (UTC) = Thursday 1:00 PM CDT.
- Cron is evaluated in UTC and does not follow daylight saving: during CST the same
  expression fires at 12:00 PM Central. Adjust if you want clock time pinned year-round.
- Update the scheduled task's cron expression (in a Claude session, say the day and
  time you want; under the hood this is an update to the task).

## Change alert recipients

Recipients are written into the scheduled task's prompt (Step 7), never into this
repo. Edit the live task's prompt. For a venue where recipients are not yet set, the
prompt's guard skips draft creation and says so in the run summary; the snapshot still
runs.

## Add or remove a monitored folder or column

1. Edit the venue's `config/venue-*.yaml`: `dropbox.folders`, `flag_columns`,
   `docs_missing_checks`, `roster_folders`.
2. Run `python -m pytest` and rebuild the sample snapshot to see the new layout.
3. Mirror the change in the live task prompt (Steps 2, 4, 6).
4. The `Complete` formula and the Apps Script highlight range both derive from header
   positions, so neither needs a manual cell-reference edit. This was the one place the
   original hand-maintained version could quietly break.

## Re-install or update the auto-formatter

1. Open script.google.com and the venue's formatter project (create one per venue).
2. Paste `apps-script/AutoFormat.gs`.
3. Project Settings > Script Properties: set `HOME_FOLDER_ID` to the venue's Drive home
   folder id. Optional overrides: `SHEET_NAME`, `TRIGGER_COLUMN`, `TRIGGER_VALUE`,
   `LAST_COLUMN`.
4. Add a time-driven weekly trigger on `formatLatestEmployees`, an hour or two after the
   snapshot run.

Why a separate script: the Drive connector can create sheets but cannot format them.

## Missed run or disconnected connector

The most common cause of a silently missed run is a connector losing authorization.

1. Re-authorize Dropbox, Google Drive, and Gmail in the owner's Claude account.
2. Fire the venue's scheduled task once by hand to catch up.
3. Confirm via "Verify a weekly run" above.

## Reproduce a snapshot locally

```bash
python -m src.build_snapshot --config config/venue-a.yaml --roster path/to/roster.json --out out/
python -m src.alerts --config config/venue-a.yaml --roster path/to/roster.json
```

The CSVs land in `out/<run date>/<venue>/` (for example `out/2026-09-03/venue-a/`).
Upload each CSV to Drive as a Google Sheet (convert on). The roster JSON is a
point-in-time capture; the live job rebuilds it each week from the scheduling export
(who gets a row) and Dropbox (what is on file), so the newest dated folder in Drive is
always authoritative.
