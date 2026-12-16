# Post-mortem: the compliance tracker's roster missed most of one venue's staff

**System:** weekly HR and TABC compliance tracker ([README](../README.md), [case study](case-study.md))
**Dates:** first production run 2026-07-30; found and fixed by 2026-08-10
**Severity:** near miss. The data was wrong for 11 days; nobody acted on it.
**Author:** Georgia Harvey

## What broke

The tracker produces one row per employee showing which compliance documents are on file (W-4, ID, TABC certification and so on) and when each TABC certification expires. A venue that lets someone pour alcohol on a lapsed TABC certification puts its liquor license at risk, so the rows that matter most are the people with missing or expiring documents.

The first production run, on 2026-07-30, listed 65 employees across both venues: 22 confirmed at Venue B, 3 at Venue A, and 40 marked "Unverified". Venue A actually had 38 active hourly staff. The sheet looked complete. It had a row for everyone it knew about, and those rows were accurate. What it could not show was the people it did not know about.

The same run had a second fault at Venue B. The `ID on File` column read `No` for people whose IDs were in fact in Dropbox.

## Impact

No manager chased the wrong people, no one was scheduled because of the sheet, and no TABC expiry was missed. The tracker had only just gone live, and I was checking its output against other sources before anyone relied on it. If the fault had run for a few more weeks, the likely failure was quiet: someone at Venue A with an expiring certification never appears on the sheet, never gets an alert, and keeps pouring.

## Root cause

**The roster came from the document folders.** Version one built the list of employees from the names on files in each venue's Dropbox HR folders, then checked each person's documents. The folders answer "who has handed in paperwork", and I used them to answer "who works here". Those are different questions, and the gap between them is exactly the population a compliance tracker exists to catch. Someone who has filed nothing has no files, so they had no row. Venue A's folders are less organized than Venue B's, so most of its staff ended up either missing or "Unverified".

**The scanner assumed a flat folder layout.** At Venue B, IDs are stored in one subfolder per person (`ID/<Person Name>/`), while every other folder at both venues holds flat files. The scan only listed top-level files, so it never looked inside the per-person folders and reported those IDs as missing.

Both faults come from the same mistake: I treated the folder structure as the source of truth instead of as evidence.

## How I found it

I compared the snapshot's headcount with the scheduling system's export of active staff. Venue A's numbers were not close: 3 rows on the sheet against 38 active people on the schedule. The 40 "Unverified" rows were the same signal from the other side. A tracker that cannot place 40 of its 65 people is telling you its roster is wrong.

The ID fault turned up during the same review, when spot-checking rows that said `No` against the actual Dropbox folders.

## The fix

- **Venue B, 2026-08-09:** the weekly scan now looks inside per-person subfolders. On that run, 14 employees correctly moved to `ID on File = Yes`.
- **Venue A, 2026-08-10:** the roster is rebuilt from the scheduling system's export of active hourly staff (status Active, type Employee). Folder contents now count only as evidence for a row; they no longer decide whether a row exists. Venue A went from 3 tracked people to 38.
- **Both venues:** managers mark leavers inactive in an `Active` column (moved to column B on 2026-08-12 so it is the first thing they see), and inactive people drop out of tracking and alerts.

## What I changed so it can't recur

1. **The roster has one source, and it isn't the thing being audited.** Every venue's roster comes from the scheduling export. Folders can add evidence to a row but can never create or remove one.
2. **Every run reports its own headcount.** The run summary records how many rows were written and where the roster came from, so a sudden drop is visible in the sheet itself.
3. **Folder layout belongs in per-venue config.** Venue differences such as the combined ID-and-SSN folder are declared in `config/venue-*.yaml`. The per-person ID layout is not declared there yet, and no test covers it, so a rewrite of the scan step could reintroduce this bug. That is the open follow-up from this incident.

## What I'd do differently

- **Reconcile against an independent count on day one.** Comparing the snapshot with the schedule took minutes and caught both faults. It should have been part of the first run's acceptance check, not something I did afterwards.
- **Design for absence first.** In a compliance system the dangerous rows are the ones that don't exist. The question to ask before building is "how does someone with no paperwork show up here?"
- **Treat "Unverified" as a failure, not a status.** 40 unverified rows out of 65 was a loud signal that the sheet displayed as routine. Any unexplained bucket that large should stop the run and send an alert instead of being written as normal output.
