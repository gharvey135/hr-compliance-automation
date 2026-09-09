# Sheet specification

Each weekly run writes a dated subfolder (`YYYY-MM-DD`) into the venue's Google Drive
home folder, containing two Google Sheets: **Employees** and **Contractors**. Both are
created from plain CSV text (single tab each) because the Drive connector reliably
imports CSV but cannot build multi-tab workbooks or apply formatting.

`src/build_snapshot.py` is the executable form of this spec. Run it against
`data/sample_roster.json` to see a concrete example.

## Employees sheet

### Main (left) block

Fixed head, venue-specific flag columns, fixed tail. Venue A has 14 columns, Venue B 15.

| Column | Meaning |
| --- | --- |
| Employee Name | Canonical name. Filenames are inconsistent, so spelling and format variants of one person merge under one name (printed legal name from W-4 or TABC, or payroll-register spelling where the venue has a register). |
| Docs Present (folders) | Folder keys the person appears in, in config order (e.g. `W4,TABC,ID`). |
| Docs Missing | Labels from the config's `docs_missing_checks` that no folder satisfies (e.g. `ID, Tax (W-4/W-9)`). |
| TABC Expiration | Printed expiration `MM/DD/YYYY`, or `Not Found`, or `REVIEW`. |
| Days Until Expiry | `>30` or `<30` relative to the run date (threshold from config); blank if no date. **The red highlight keys off this column.** Lapsed certs show `<30` so one rule covers both. |
| Tax Form | `W-4`, `W-9`, or `No`. |
| *flag columns* | One `Yes`/`No` column per entry in the config's `flag_columns`. Venue A: `ID on File`, `SSN on File`, `Comp Agreement Signed`. Venue B: `ID on File`, `SSN on W-4`, `Handbook Signed`, `Payment Terms Signed`. Presence only, from filenames; no digits, ever. |
| Complete | Formula, see below. |
| Needs Review | Free-text review flag; empty when clean. |
| Date Scanned | Run date, ISO. |
| Active | **Human-owned.** `No` = former employee, excluded from active tracking and alerts. Blank or `Yes` = active. |
| Notes | **Human-owned.** Free text, carried forward run to run by name match. |

### The `Complete` formula

Generated per row by `complete_formula()` from header positions, so it survives a
column being added for one venue. For Venue A (Needs Review in column K):

```
=IF(AND(F2<>"No", F2<>"REVIEW", G2="Yes", D2<>"Not Found", D2<>"REVIEW", K2=""), "Yes", "No")
```

Reads as: Complete = Yes only when a tax form is present, every
`complete_requires_flags` column is Yes, TABC is a real (non-missing, non-review)
date, and there is no review flag. Lapsed certs are caught by the status and alert
logic rather than by this formula, because the sheet only carries a `>30`/`<30`
label, not a raw day count.

Informational flags (`Comp Agreement Signed`, `Payment Terms Signed`) are
deliberately not part of Complete.

### Ordering

Active employees alphabetical by name. Then a separator row
`-- INACTIVE (Active=No) --`, then inactive employees as name-only rows with
`Active=No` and their carried-forward Notes, so they are never silently re-added.

### Side tables (to the right of `Notes`)

Each preceded by one blank spacer column, sharing the top rows of the sheet:

- **Run Log** (header + one data row): `Run Date`, `Folders Scanned`, `Rows Written`,
  `Exception Count`, `Roster Changes`, `Completion Status`.
- **Exceptions** (header + one row per issue): `Employee / Folder`, `Issue Type`,
  `Detail`, `Source File`, `Run Date`. Sorted by severity: expired, missing, name
  variant, orphan, duplicate, misfiled, cross-venue, source quality, business entity.

## Contractors sheet

W-9 filers (independent contractors and business entities).

| Column | Meaning |
| --- | --- |
| Contractor / Entity | Name or business entity name. |
| Type | `Individual` or `Business entity`. |
| W-9 on File | `Yes`/`No`. |
| Docs Present (folders) | Folder keys the contractor appears in. |
| Needs Review | Free-text flag (duplicate W-9, misfiled copy, entity classification). |
| Date Scanned | Run date. |
| Last Verified | Human-owned. |
| Notes | Human-owned. |

## Formatting (applied separately)

`apps-script/AutoFormat.gs` runs on Google's side on a weekly time trigger: it finds
the newest dated subfolder's `Employees` sheet, freezes and bolds the header row, and
red-highlights every row in the employee block where `Days Until Expiry` = `<30`. It
locates columns by header text, so the highlight range widens automatically when a
venue has more flag columns.
