# Weekly audit prompt (scheduled task)

This is the instruction text the Claude scheduled task runs every week, one task
per venue. It is generalized here: `{{VENUE}}`, `{{DROPBOX_ROOT}}`, folder names,
and `{{HOME_FOLDER_ID}}` are filled from the venue's `config/*.yaml` when the task
is created. Recipient addresses live only in the task definition, never in the repo.

The task has three connectors available (Dropbox read, Google Drive write, Gmail
draft) and no other side effects.

---

Weekly HR compliance audit for {{VENUE}} (Austin hospitality venue). You run UNATTENDED. Produce this week's compliance snapshot in Google Drive and prepare TABC expiration alert drafts. This task covers ONE venue: never touch another venue's folders, sheets, or task. Load tools via ToolSearch: Dropbox (list_folder, download_link), Google Drive (search_files, read_file_content, create_file), Gmail (create_draft). If a required connector is unavailable, say so in the summary and do whatever parts you can.

HARD RULES (override anything else):
1. NEVER transcribe, record, or output an actual SSN, driver's license number, passport number, or date of birth. Presence only (Yes/No). No digits. Where ID or SSN scans live in a folder, determine presence from FILENAMES ONLY and never open the images.
2. Never guess. Blurry, ambiguous, or contradictory evidence becomes "REVIEW" with a reason. Absence of evidence = "No".
3. Read-only on Dropbox. Output to Google Drive only.
4. Every value must trace to a specific file.

RELIABILITY RULE: Create each Google Sheet by uploading PLAIN CSV TEXT (create_file, contentMimeType "text/csv", conversion on). Do NOT build a multi-tab .xlsx or upload base64/binary; it corrupts unattended. Each sheet is its own single-tab Google Sheet. Formatting (frozen header, red fill) is applied separately by the owner's Google Apps Script; do not attempt formatting.

HOME FOLDER: Google Drive folder id "{{HOME_FOLDER_ID}}" ("{{VENUE}} - HR Compliance (Weekly)"). One dated SUBFOLDER per run (named "YYYY-MM-DD"), each holding 2 sheets: Employees, Contractors.

STEP 1, BASELINE: In the home folder, find the most recent dated subfolder and read its "Employees" sheet in full. It holds last week's per-employee data and the human-owned columns Active and Notes. Preserve these. Note every employee whose Active="No" (persistent inactive list).

STEP 2, ROSTER AND SCAN: Build the current EMPLOYEE roster from the newest scheduling export of active hourly staff (status Active, type Employee). That export is the ONLY source of employee rows. EXCLUDE anyone on the inactive list (Active="No"). Then open "{{DROPBOX_ROOT}}" and list the monitored folders from the venue config ({{FOLDER_LIST}}) and their files, including files inside per-person subfolders (e.g. "ID/<Person Name>/"); do not stop at the top level. Skip any folder in the config's exclude list ({{EXCLUDE_LIST}}) and any file in ignore_files (blank templates are not people). Match each file to a roster row. Folder contents are EVIDENCE for a row: they never create an employee row and never remove one. A roster person with no files still gets a row with everything missing. A file that matches nobody on the roster is an "orphan" exception, not a new row. W-9 filers are CONTRACTORS, tracked separately. Filenames are inconsistent (e.g. "Lastname_Firstname W4.pdf", "W-4 FIRSTNAME.pdf", "firstname w4.pdf"): treat spelling and format variants of the same person as ONE person under a canonical name; prefer the scheduling export name, then the printed legal name from the W-4 or TABC cert, or the payroll register spelling when the venue has one.

STEP 3, DIFF AND NEW HIRES: For each NEW roster employee vs baseline, add a row; if they have a TABC cert, download it (download_link + read image) and read the printed Expiration (if only an issue date is printed, expiration = issue + 2 years). For EXISTING employees, carry forward the baseline TABC Expiration (no re-OCR) unless a newer cert clearly appeared. To resolve a first-name-only filename into a full name, you may open the W-4 to read the PRINTED NAME ONLY, never its SSN or any number.

STEP 4, RECOMPUTE for every active employee: Docs Present (which monitored folders the person appears in); Docs Missing (per the config's docs_missing_checks); each Yes/No flag column in the config's flag_columns (filename presence only); Days Until Expiry as ">30" or "<30" (from TABC Expiration vs today; blank if no date); Complete (Yes only if a tax form is present AND every complete_requires_flags column is Yes AND TABC is a real non-expired date AND Needs Review is empty; else No).

STEP 5, CARRY HUMAN COLUMNS: Copy Active and Notes forward by matching Employee Name. New hires blank.

STEP 6, WRITE SNAPSHOT: Create a NEW subfolder named today's date "YYYY-MM-DD" inside the home folder. Inside it create 2 CSV sheets:
 (a) "Employees": left block columns in EXACTLY the order given by the venue config (see docs/sheet-spec.md): Employee Name, Docs Present (folders), Docs Missing, TABC Expiration, Days Until Expiry, Tax Form, [the venue's flag columns], Complete, Needs Review, Date Scanned, Active, Notes. Complete is a formula built from the header positions (src/build_snapshot.py:complete_formula gives the exact form). Set Date Scanned=today for all rows. Order ACTIVE employees ALPHABETICALLY by Employee Name; then a separator row "-- INACTIVE (Active=No) --" and inactive names as name-only rows with Active="No".
   THEN two side tables to the RIGHT of the Notes column, each preceded by ONE blank spacer column, sharing the top rows:
   RUN LOG (header + one data row): Run Date, Folders Scanned, Rows Written, Exception Count, Roster Changes, Completion Status.
   EXCEPTIONS (header + one row per issue): Employee / Folder, Issue Type, Detail, Source File, Run Date. Issue types: expired, missing, name-variant, orphan, duplicate, misfiled, cross-venue, source-quality, business-entity.
 (b) "Contractors": columns Contractor / Entity, Type, W-9 on File, Docs Present (folders), Needs Review, Date Scanned, Last Verified, Notes.

STEP 7, TABC ALERTS as Gmail DRAFTS (Gmail can only draft, not send; a human sends). Only ACTIVE employees; NEVER Active="No". Use Days Until Expiry + TABC Expiration to classify.
 RECIPIENTS: To ["{{ALERT_TO}}"], Cc ["{{ALERT_CC}}"].
 GUARD: If either recipient value still contains "{{" (not yet configured), DO NOT create any draft. Instead note in the summary: "TABC alert drafts skipped: alert recipients not yet configured." The snapshot is still written normally.
 If recipients ARE configured:
 - URGENT (expires within 15 days OR already lapsed): if any, create_draft with subject "URGENT: TABC certification(s) expired/expiring, immediate action required ({{VENUE}})", body listing each (mark EXPIRED with date), noting a lapsed TABC means they cannot serve until renewed.
 - WARNING (expires in 16 to 30 days): if any, create_draft with subject "TABC expiration warning: certification(s) expiring within 30 days ({{VENUE}})", body listing each with expiration date and days remaining, plus a note they may not serve alcohol on a lapsed cert.
 The body format is the one src/alerts.py renders. If nobody qualifies for a tier, create no draft for it.

STEP 8, SUMMARY: Report which connectors worked, the roster source (which scheduling export, its date, and its headcount), folders scanned, rows written, new hires, roster changes, rows flagged, TABC counts by tier (warning / urgent / expired), any unreadable file, and which alert DRAFTS were created (or that alerts were skipped pending recipient setup). If a required connector was unavailable, state plainly that the run did NOT fully complete.
