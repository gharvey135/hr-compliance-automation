# HR Compliance Automation

Weekly HR/TABC compliance tracker for two Austin hospitality venues. Scanned HR
documents in Dropbox become a one-row-per-employee compliance snapshot in Google
Sheets, plus draft email alerts for TABC certifications that are expiring or lapsed.

**Live demo:** [gharvey135.github.io/hr-compliance-automation](https://gharvey135.github.io/hr-compliance-automation/) (both venues' sheets, alerts, and stats, rendered from the synthetic roster) &middot; **Case study:** [docs/case-study.md](docs/case-study.md)
**Run it:** `pip install -r requirements.txt && python -m src.build_snapshot --config config/venue-a.yaml --roster data/sample_roster.json --out out/`
**Test it:** `python -m pytest` (54 tests)  
**Post-mortem:** [the roster missed most of one venue's staff](docs/post-mortem-roster.md): what broke in the first production run, how I found it, and what changed.
**Status:** production system running weekly for two venues since the first production
run on 2026-07-30; this repo
is the generalized, de-identified version. Venue configs and the sample roster are
synthetic; the code, sheet layout, prompt, and Apps Script are the real ones.

## Why

A Texas venue whose bartender serves alcohol on a lapsed TABC certification exposes
its liquor license. Across two venues, about 100 employees and 35 contractors
file W-4s, W-9s, IDs, direct-deposit forms, and TABC certs as phone photos and PDFs
with inconsistent names (`Lastname_Firstname W4.pdf`, `W-4 FIRSTNAME.pdf`,
`firstname w4.png`). Manual tracking in a spreadsheet failed twice: certs expired
unnoticed, and the sheet drifted from the folder. This system rebuilds the sheet from
the folder every week, so the sheet cannot drift, and it turns "expires in 15 days"
into an email draft a manager only has to send.

## Architecture

```mermaid
flowchart LR
    S[Scheduling export<br/>active hourly staff] -->|one row per person| B[Extraction and normalization<br/>name-variant merge, TABC date OCR]
    A[Dropbox HR folders<br/>read-only] -->|list folders, filenames| B
    B --> C[Roster JSON<br/>names + folder membership + flags]
    C --> D[src/build_snapshot.py<br/>status, days-to-expiry, Complete]
    D --> E[Employees.csv / Contractors.csv]
    E -->|Drive connector, CSV import| F[Google Sheets<br/>dated YYYY-MM-DD folder]
    F --> G[apps-script/AutoFormat.gs<br/>freeze header, red rows]
    D --> H[src/alerts.py<br/>urgent / warning tiers]
    H -->|Gmail connector| I[Alert drafts<br/>human reviews and sends]
    Y[(config/venue-*.yaml)] --> D
    Y --> H
```

Steps S, A, and B run inside a Claude scheduled task (`prompts/weekly-audit-prompt.md`)
with Dropbox, Google Drive, and Gmail connectors. Steps D, E, and H are this repo's
Python. Step G is the Apps Script, on its own weekly trigger.

Who gets a row is decided before the Python runs. The scheduled task builds the roster
from the venue's scheduling export of active hourly staff; the Dropbox folders only add
evidence (which documents are on file) to each person's row and can never create or
remove one. `src/build_snapshot.py` writes exactly one row per employee in the roster
JSON it is given and does not decide who is on it. The first production run built the
roster from folder membership instead and missed most of one venue's staff; see the
[post-mortem](docs/post-mortem-roster.md).

## Weekly run sequence

| # | Step | Detail |
| --- | --- | --- |
| 1 | Baseline | Read last week's `Employees` sheet; keep the human-owned `Active` and `Notes` columns and the inactive list |
| 2 | Roster and scan | Roster = newest scheduling export of active hourly staff, minus the inactive list; list the venue's monitored folders (including per-person subfolders), skip excluded folders and template files, and match files to roster rows; W-9 filers = contractors |
| 3 | Diff | New employees get a row; new TABC certs are read once (OCR) for the printed expiration; existing dates carry forward |
| 4 | Recompute | Docs Present, Docs Missing, flag columns, Days Until Expiry, Complete |
| 5 | Carry | Copy `Active` and `Notes` forward by name |
| 6 | Write | New `YYYY-MM-DD` Drive subfolder with `Employees` and `Contractors` as single-tab CSV imports |
| 7 | Alert | Gmail drafts per tier: urgent (15 days or lapsed) and warning (16 to 30 days) |
| 8 | Summarize | Connectors used, rows written, counts per tier, drafts created, or a plain statement that the run did not complete |

Schedule: Thursday 1:00 PM Central (`0 18 * * 4` UTC). Unattended.

## One code path, two venue configs

The venues' Dropbox layouts differ, so each has a YAML config and the code reads
folder keys, flag columns, and thresholds from it. Real structural differences:

| Aspect | Venue A (`config/venue-a.yaml`) | Venue B (`config/venue-b.yaml`) |
| --- | --- | --- |
| HR folders | W4, W9, TABC, **ID AND SSN** (combined), Compensation Structure Agreement | ID, TABC, W4, W9, Direct Deposit, Paychecks |
| Signature folders | none | Employee handbook signature, Payment Terms Signed |
| Handbook column | dropped | `Handbook Signed` |
| ID / SSN flags | both from the combined folder, filename only | `ID on File` from ID folder; `SSN on W-4` from W-4 presence |
| Direct deposit | under `Payroll/Direct Deposit Forms` | under `Human Resource/Direct Deposit` |
| Roster source | scheduling export | scheduling export |
| Payroll register | none | `Paychecks` register; preferred spelling for canonical names |
| Excluded | one-off event-staff folder | blank handbook template file |
| Employee columns | 14 | 15 |
| Alert recipients | not yet configured; prompt guard skips drafts | configured |

Adding a flag column for one venue is a YAML edit. The `Complete` formula and the
Apps Script highlight range both derive from header positions, so nothing else moves.

## Hard rules

1. **Never record an SSN, driver's license number, passport number, or date of birth.**
   Presence only (`Yes`/`No`). No digits. ID and SSN scans are detected from
   filenames; the images are never opened.
2. **Never guess.** Blurry, ambiguous, or contradictory becomes `REVIEW` with a reason.
   Absence of evidence = `No`.
3. **Never infer** a document exists because it should.
4. **Every value traces to a specific file.**
5. **Dropbox is read-only.** Output goes to Google Drive only.

`tests/test_build_snapshot.py::test_no_sensitive_fields_in_output` asserts no
SSN-shaped digit run appears in any output cell.

## Status model

| Status | Rule (`compute_status`) | Sheet label | Alert tier |
| --- | --- | --- | --- |
| `current` | days > 30 | `>30` | none |
| `expiring` | 0 <= days <= 30 | `<30` | warning (16 to 30), urgent (0 to 15) |
| `lapsed` | days < 0 | `<30` | urgent |
| `missing` | `Not Found` | blank | none; surfaces in Docs Missing |
| `review` | `REVIEW` or unparseable | blank | none; surfaces in Needs Review |

Thresholds come from `alerts.warning_days` and `alerts.urgent_days` in the config.
Inactive employees (`Active=No`) never alert.

## Design decisions

- **Rebuild from source every week, never edit in place.** The Drive connector
  cannot edit an existing sheet, and a rebuilt sheet cannot drift from the source.
  Human-owned columns (`Active`, `Notes`) are carried forward by name match.
- **Single-tab CSV sheets with side tables** instead of a multi-tab workbook. CSV
  import is the one path the connector handles reliably unattended; base64 xlsx
  uploads corrupted. Run Log and Exceptions live to the right of the employee block.
- **Formatting in Apps Script, not in the writer.** The connector cannot format. The
  script keys off the `Days Until Expiry` header rather than a column letter, so the
  same script serves both venues with different column counts.
- **Alerts are drafts.** The Gmail connector can draft but not send, and a human
  should read a "you cannot serve alcohol" email before it goes out. Tiers are
  mutually exclusive so nobody appears in two drafts.
- **Config over code for venue differences.** The first version was two copied
  projects with hand-edited column letters; adding a column broke the `Complete`
  formula. Header-driven formula generation and per-venue YAML replaced that.
- **Presence flags only, from filenames.** The system's value does not depend on
  reading an SSN, so it never does. This is enforced in the prompt, the code, and a test.

## Quickstart

```bash
pip install -r requirements.txt
python -m pytest

# Build both venues' sheets from the same synthetic roster
# (writes out/2026-09-03/venue-a/ and out/2026-09-03/venue-b/)
python -m src.build_snapshot --config config/venue-a.yaml --roster data/sample_roster.json --out out/
python -m src.build_snapshot --config config/venue-b.yaml --roster data/sample_roster.json --out out/

# Render the alert drafts (run date defaults to the roster's run_date, 2026-09-03)
python -m src.alerts --config config/venue-b.yaml --roster data/sample_roster.json
python -m src.alerts --config config/venue-b.yaml --roster data/sample_roster.json --today 2026-10-01

# Render the demo page (what the GitHub Pages workflow publishes)
python -m src.render_demo --out site && open site/index.html
```

The sample roster has 12 fictional employees: 2 current, 3 expiring (one at exactly
30 days, one at exactly 15), 2 lapsed, 3 with no cert, 1 unreadable cert, and 1
inactive former employee with a lapsed cert that must not alert.

## Repository layout

```
README.md  LICENSE  .gitignore  requirements.txt
.github/workflows/ci.yml       pytest on 3.10 / 3.11 / 3.12
.github/workflows/pages.yml    tests, then render_demo to site/ and deploy to GitHub Pages
config/venue-a.yaml            combined ID+SSN folder, no handbook, no register
config/venue-b.yaml            separate folders, handbook + payment terms, register
data/sample_roster.json        12 synthetic employees, 3 contractors, 5 exceptions
src/build_snapshot.py          status, days-to-expiry, flags, Complete formula, CSV writer, CLI
src/alerts.py                  tier grouping and plain-text draft rendering, CLI
src/render_demo.py             self-contained demo page (site/index.html) from both configs + sample roster
apps-script/AutoFormat.gs      formatter; reads HOME_FOLDER_ID from Script Properties
prompts/weekly-audit-prompt.md the scheduled-task instruction text, de-identified
docs/sheet-spec.md             column-by-column sheet design
docs/runbook.md                verify, change, re-install, recover
docs/case-study.md             context, constraints, decisions, what broke, outcomes
docs/post-mortem-roster.md     first production run: the roster bug, how it was found, the fix
tests/                         54 pytest cases
```

## Roster JSON schema

```json
{
  "run_date": "2026-09-03",
  "employees":   [{"name": "...", "folders": ["W4", "TABC", "ID"], "tabc_expiration": "MM/DD/YYYY | Not Found | REVIEW",
                   "review": "", "active": "" , "notes": ""}],
  "contractors": [{"name": "...", "folders": ["W9"], "entity": false, "review": ""}],
  "exceptions":  [{"who": "...", "type": "Expired document", "detail": "...", "source": "TABC/file.png"}]
}
```

Folder keys are the venue config's vocabulary; keys a venue does not define are ignored.
