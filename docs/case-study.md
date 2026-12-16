# Case study: weekly HR and TABC compliance for two venues

Live demo: https://gharvey135.github.io/hr-compliance-automation/ (rendered from the synthetic roster in this repo).
Status: shipped. Runs weekly, unattended, for two venues since Aug 2026.

## Context

I co-own two hospitality venues in Austin. In Texas, a bartender pouring on a lapsed TABC
certification exposes the venue's liquor license. The cert is a two-year document that
nobody thinks about until it is a problem.

HR paperwork for both venues lives in Dropbox: W-4s, W-9s, ID and SSN scans, direct-deposit
forms, TABC certs, signed handbooks. Managers upload them from their phones, so each folder
is a mix of PDFs, PNGs, and JPEGs named however the uploader felt that day:
`Lastname_Firstname W4.pdf`, `W-4 FIRSTNAME.pdf`, `firstname w4.png`. One person can appear
under three spellings across four folders.

Before this system, compliance lived in a hand-maintained Google Sheet. It drifted from the
folder twice. Once a new hire's cert was filed but never added to the sheet. Once a cert
expired and the sheet still said it was fine. Both times we found out by accident. The sheet
was a copy of the folder that nobody was paid to keep in sync.

The goal was narrow: every Thursday, a fresh sheet that matches the folder, and a draft
email for every cert inside 30 days, without anyone doing anything.

## Constraints

| Constraint | Consequence |
| --- | --- |
| Never record an SSN, driver's license number, passport number, or date of birth | Only presence flags, read from filenames. ID and SSN scans are never opened. A test asserts no SSN-shaped digit run appears in any output cell. |
| Two venues with different Dropbox layouts and column sets | Venue A has a combined `ID AND SSN` folder and no handbook; Venue B has separate folders, a signed-handbook folder, and a payroll register. 14 columns versus 15. |
| The owner must be able to mark someone inactive and have it stick forever | A manual `Active=No` has to survive every rebuild, even though the person's documents stay in the folder. |
| Outputs must be editable Google Sheets, not CSVs | Managers add notes and flip `Active` in the sheet. The Drive connector can import CSV as a Sheet but cannot format or edit one. |
| Unattended | No human retries. Anything ambiguous becomes `REVIEW` with a reason rather than a guess. Absence of evidence is `No`. |

## Architecture

```mermaid
flowchart LR
    A[Dropbox HR folders<br/>read-only scan] --> B[Roster<br/>newest 7shifts / Union export<br/>minus persistent inactive ledger]
    B --> C[Per-employee doc matching<br/>by filename, name-variant merge]
    C --> D[Employees / Contractors /<br/>Inactive-ledger Sheets<br/>in a dated Drive folder]
    D --> E[Apps Script formatting<br/>freeze header, red rows]
    C --> F[TABC alert drafts<br/>urgent / warning, Gmail]
    Y[(config/venue-*.yaml)] --> B
    Y --> C
    Y --> F
    S[Scheduled Claude task<br/>Thursday 1 PM Central] -.runs.-> A
```

The scheduled task does the scan, the roster build, and the matching, with three
connectors: Dropbox (read), Google Drive (write), Gmail (draft). `src/build_snapshot.py` is
the executable spec for the sheet layout and status rules; `src/alerts.py` for the tiers
and the email body. `apps-script/AutoFormat.gs` runs on Google's side on its own trigger
and paints the red rows. The demo page calls the same Python functions on a synthetic roster.

Weekly sequence, one task per venue:

| # | Step | What happens |
| --- | --- | --- |
| 1 | Baseline | Read last week's sheet; keep `Active`, `Notes`, and the inactive list |
| 2 | Roster | Newest scheduling export, minus every name on the inactive ledger |
| 3 | Scan | List the venue's monitored folders; skip excluded folders and template files |
| 4 | Match | Folder membership per person; merge name variants; read new TABC certs once |
| 5 | Recompute | Docs Present, Docs Missing, flag columns, Days Until Expiry, Complete |
| 6 | Write | New `YYYY-MM-DD` Drive subfolder with `Employees` and `Contractors` |
| 7 | Alert | Gmail drafts per tier: urgent (15 days or lapsed), warning (16 to 30 days) |
| 8 | Summarize | Connectors used, rows written, counts per tier, or a plain "did not complete" |

Status rules (`compute_status`):

| Status | Rule | Sheet label | Alert |
| --- | --- | --- | --- |
| current | days > 30 | `>30` | none |
| expiring | 0 <= days <= 30 | `<30` | warning or urgent |
| lapsed | days < 0 | `<30` | urgent |
| missing | no cert on file | blank | surfaces in Docs Missing |
| review | unreadable or contradictory | blank | surfaces in Needs Review |

## Design decisions

1. **Config per venue, not two codebases.** Version one was two copied projects with
   hand-edited column letters. Adding one flag column for one venue broke the `Complete`
   formula in that venue only, and I did not notice for two weeks. Now each venue is a YAML
   file: folder keys, flag columns, `Docs Missing` checks, thresholds. The formula and the
   highlight range both derive from header positions, so a new column moves nothing else.

2. **Roster from the scheduling export, not from the document folder.** The first version
   defined "who works here" as "who has a document in the folder." That is backwards: the
   folder tells you who has paperwork, not who is on the schedule. The roster now comes from
   the newest 7shifts or Union export (or the payroll register where the venue has one), and
   the folder is matched against it. Someone with no documents at all now shows up as a row
   with everything missing, which is the row you most need to see.

3. **A persistent inactive ledger.** A rebuilt sheet forgets everything, so a manual
   `Active=No` has to live somewhere that survives the rebuild. Every run reads last week's
   `Active` and `Notes` columns first, carries them forward by name, and writes inactive
   names as name-only rows under a separator so they are never silently re-added. A manual
   `No` beats the export, every week, forever.

4. **Presence flags from filenames only.** The system's value does not depend on reading an
   SSN, so it never does. `SSN on File` means a file exists in the SSN folder with that
   person's name on it. This is enforced three times: in the task prompt, in the code (no
   field for it exists), and in a test that scans every output cell for a digit run.

5. **Rebuild from source every week, never edit in place.** The connector cannot edit an
   existing sheet anyway, but the real reason is drift. A sheet regenerated from the folder
   cannot disagree with the folder. Each run writes a new `YYYY-MM-DD` subfolder, so history
   is free and last week is always one click away.

## What went wrong and was fixed

**The doc-driven roster missed most active staff.** The first run listed 3 employees at a
venue that had 38 on the schedule. Everyone with a complete file was there; everyone the
folder had nothing for was invisible, which is exactly the population that matters for
compliance. Fix: roster from the scheduling export, folder membership as evidence only.
Employees with no documents now appear with `Docs Missing` full and `Complete=No`.

**One venue's ID folder was organized per person.** Venue B keeps `ID/<Person Name>/`
subfolders; Venue A keeps flat files. The first scan listed only top-level files, so
`ID on File` read `No` for every Venue B employee. Fix: folder structure moved into the
config alongside the folder keys; the scan reads depth from there instead of assuming flat.

**Multi-tab xlsx uploads corrupted unattended.** Base64 workbook uploads through the
connector produced empty sheets about one run in three. Fix: one single-tab CSV per sheet,
side tables (Run Log, Exceptions) to the right of the employee block, formatting moved to
Apps Script.

**Lapsed and expiring needed one rule.** Apps Script conditional formatting keys off a cell
value, and I did not want two rules to maintain. The sheet carries `>30` or `<30` rather
than a raw day count, and lapsed certs also read `<30`, so one rule covers both.

## Outcomes

- Runs weekly, unattended, for two venues since Aug 2026. Two scheduled tasks, two Apps
  Script projects, one code path.
- About 100 employees and 35 contractors tracked across both venues.
- Replaced the manual spreadsheet. The sheet cannot drift because it is rebuilt from the
  folder every Thursday.
- Every cert inside 30 days becomes a Gmail draft a manager only has to read and send.
  Urgent and warning tiers are mutually exclusive, so nobody appears in two drafts.
- Zero SSNs, license numbers, or dates of birth in any output, by construction and by test.
- 53 tests, including the exact edge dates: 30 days inclusive, 15 days inclusive, expires
  today, and an inactive employee with a lapsed cert that must not alert.

## What I would do next

- **A real API instead of exports.** The roster still starts from a scheduling export
  dropped into a folder. 7shifts and Union both have APIs; pulling the roster directly
  removes the last manual step.
- **A small web UI for the Active toggle.** Editing a cell in a Sheet works, but a
  two-button page (active / inactive, with the ledger behind it) is harder to get wrong and
  easier to hand to a new manager.
- **Expiry SMS.** Email drafts reach the manager. A text to the employee at 30 and 15 days
  reaches the person who actually has to renew.

## How to talk about it

**What did you build?**
A weekly compliance job for two bars I co-own. It scans the HR folder in Dropbox, matches
documents to the schedule roster by filename, writes a fresh Google Sheet with one row per
employee, highlights anyone whose TABC cert is inside 30 days or lapsed, and drafts the
alert email. It has run every Thursday since August without a person touching it. The
interesting part is not the scan, it is the constraints: no SSNs ever, two venues with
different folder layouts on one code path, and a manual inactive flag that survives a full
rebuild.

**Hardest part?**
Defining "who works here." My first version said: whoever has a document in the folder.
That listed nine people at a venue with thirty-one on the schedule, because the people with
no paperwork were exactly the ones the folder could not see. The fix was to take the roster
from the scheduling export and treat the folder as evidence about each person, not as the
list of people. Getting the definition right mattered more than any code I wrote.

**What would you change?**
Start from the API, not the export. I built against a file drop because it was available on
day one, and it is now the last manual step. I would also move the Active toggle out of the
sheet into a tiny page with the ledger behind it, since "edit column M and it sticks
forever" is the kind of instruction that works until the manager changes. And I would text
the employee, not just the manager: the person who has to renew should get the reminder.
