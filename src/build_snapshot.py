#!/usr/bin/env python3
"""
Build the weekly "Employees" and "Contractors" compliance snapshot CSVs.

Inputs:  a venue config (YAML) + a roster JSON (names and folder membership only).
Outputs: two single-tab CSVs that the Drive connector imports as Google Sheets.

The roster JSON never contains SSNs, license numbers, or dates of birth. Every
value in this module is a name, a folder key, a Yes/No flag, a date string, or a
free-text review note.

CLI:
    python -m src.build_snapshot --config config/venue-a.yaml \
        --roster data/sample_roster.json --out out/ [--today 2026-09-03]

Writes out/<run date>/<config file stem>/Employees.csv and Contractors.csv, e.g.
out/2026-09-03/venue-a/, so two venues built for the same date do not overwrite
each other.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import yaml

NOT_FOUND = "Not Found"
REVIEW = "REVIEW"
INACTIVE_SEPARATOR = "-- INACTIVE (Active=No) --"

STATUS_CURRENT = "current"
STATUS_EXPIRING = "expiring"
STATUS_LAPSED = "lapsed"
STATUS_MISSING = "missing"
STATUS_REVIEW = "review"

RUN_LOG_HEADERS = ["Run Date", "Folders Scanned", "Rows Written", "Exception Count",
                   "Roster Changes", "Completion Status"]
EXCEPTION_HEADERS = ["Employee / Folder", "Issue Type", "Detail", "Source File", "Run Date"]
CONTRACTOR_HEADERS = ["Contractor / Entity", "Type", "W-9 on File", "Docs Present (folders)",
                      "Needs Review", "Date Scanned", "Last Verified", "Notes"]

EXCEPTION_ORDER = {"Expired document": 0, "Missing document": 1, "Name variant": 2,
                   "Orphan file": 3, "Duplicate document": 4, "Misfiled document": 5,
                   "Cross-venue": 6, "Source quality": 7, "Business entity": 8}


# --------------------------------------------------------------------------- loading

def load_config(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fp:
        cfg = yaml.safe_load(fp)
    for key in ("venue", "dropbox", "flag_columns", "docs_missing_checks", "alerts"):
        if key not in cfg:
            raise ValueError(f"config missing required key: {key}")
    return cfg


def load_roster(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fp:
        roster = json.load(fp)
    roster.setdefault("employees", [])
    roster.setdefault("contractors", [])
    roster.setdefault("exceptions", [])
    return roster


# --------------------------------------------------------------------------- dates

def parse_date(value: str | None) -> dt.date | None:
    """Accept MM/DD/YYYY (what the certs print) or ISO YYYY-MM-DD. None if not a date."""
    if not value or value in (NOT_FOUND, REVIEW):
        return None
    value = value.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def days_to_expiry(expiration: str | None, today: dt.date) -> int | None:
    """Signed day count from today to the expiration date; None when there is no date."""
    d = parse_date(expiration)
    return None if d is None else (d - today).days


def compute_status(expiration: str | None, today: dt.date, warning_days: int) -> str:
    """
    missing  : no certificate on file (Not Found / blank)
    review   : REVIEW sentinel or an unparseable date string
    lapsed   : expiration is before today
    expiring : 0 <= days <= warning_days
    current  : days > warning_days
    """
    if not expiration or expiration == NOT_FOUND:
        return STATUS_MISSING
    if expiration == REVIEW:
        return STATUS_REVIEW
    days = days_to_expiry(expiration, today)
    if days is None:
        return STATUS_REVIEW
    if days < 0:
        return STATUS_LAPSED
    if days <= warning_days:
        return STATUS_EXPIRING
    return STATUS_CURRENT


def days_label(days: int | None, warning_days: int) -> str:
    """The sheet displays '>30' or '<30' (label uses the configured threshold), blank if no date.
    Lapsed certs fall under '<30' so one conditional-format rule covers both."""
    if days is None:
        return ""
    return f">{warning_days}" if days > warning_days else f"<{warning_days}"


# --------------------------------------------------------------------------- per-person flags

def known_folders(person_folders: list[str], config: dict) -> list[str]:
    """Folder keys the person appears in, restricted to and ordered by the venue config."""
    present = set(person_folders)
    return [k for k in config["dropbox"]["folders"] if k in present]


def tax_form(folders: list[str]) -> str:
    if "W4" in folders:
        return "W-4"
    if "W9" in folders:
        return "W-9"
    return "No"


def flag(folders: list[str], folder_key: str) -> str:
    return "Yes" if folder_key in folders else "No"


def docs_missing(folders: list[str], config: dict) -> str:
    missing = []
    for check in config["docs_missing_checks"]:
        if not any(f in folders for f in check["folders"]):
            missing.append(check["label"])
    return ", ".join(missing)


def is_complete(tax: str, flags: dict[str, str], expiration: str, review: str, config: dict) -> bool:
    """Python mirror of the sheet formula: tax form present, required flags Yes,
    TABC is a real date (not missing / review), and no review note."""
    if tax in ("No", REVIEW):
        return False
    for header in config.get("complete_requires_flags", []):
        if flags.get(header) != "Yes":
            return False
    if expiration in (NOT_FOUND, REVIEW, "", None):
        return False
    return review.strip() == ""


# --------------------------------------------------------------------------- sheet layout

def column_letter(index: int) -> str:
    """0-based column index to A1 letter(s)."""
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def employee_headers(config: dict) -> list[str]:
    flags = [c["header"] for c in config["flag_columns"]]
    return (["Employee Name", "Docs Present (folders)", "Docs Missing", "TABC Expiration",
             "Days Until Expiry", "Tax Form"] + flags +
            ["Complete", "Needs Review", "Date Scanned", "Active", "Notes"])


def complete_formula(row_number: int, headers: list[str], config: dict) -> str:
    """Build the Complete formula from header positions so inserting a column can't
    silently break the cell references (the failure mode the hand-written version had)."""
    col = {h: column_letter(i) for i, h in enumerate(headers)}
    tax, tabc, review = col["Tax Form"], col["TABC Expiration"], col["Needs Review"]
    r = row_number
    parts = [f'{tax}{r}<>"No"', f'{tax}{r}<>"{REVIEW}"']
    for header in config.get("complete_requires_flags", []):
        parts.append(f'{col[header]}{r}="Yes"')
    parts += [f'{tabc}{r}<>"{NOT_FOUND}"', f'{tabc}{r}<>"{REVIEW}"', f'{review}{r}=""']
    return f'=IF(AND({", ".join(parts)}), "Yes", "No")'


def build_employee_rows(roster: dict, config: dict, today: dt.date) -> list[dict[str, Any]]:
    """One dict per employee with every sheet column plus computed metadata
    (`_status`, `_days`, `_complete`, `_active`). Active rows first, alphabetical;
    inactive rows (Active=No) after, also alphabetical."""
    warning_days = int(config["alerts"]["warning_days"])
    run_date = today.isoformat()
    rows = []
    for e in roster["employees"]:
        folders = known_folders(e.get("folders", []), config)
        expiration = e.get("tabc_expiration") or NOT_FOUND
        review = e.get("review", "") or ""
        tax = tax_form(folders)
        flags = {c["header"]: flag(folders, c["folder"]) for c in config["flag_columns"]}
        days = days_to_expiry(expiration, today)
        active = (e.get("active") or "").strip().lower() != "no"
        row: dict[str, Any] = {
            "Employee Name": e["name"],
            "Docs Present (folders)": ",".join(folders),
            "Docs Missing": docs_missing(folders, config),
            "TABC Expiration": expiration,
            "Days Until Expiry": days_label(days, warning_days),
            "Tax Form": tax,
            **flags,
            "Complete": "",  # filled with a formula at CSV time
            "Needs Review": review,
            "Date Scanned": run_date,
            "Active": e.get("active", "") or "",
            "Notes": e.get("notes", "") or "",
            "_status": compute_status(expiration, today, warning_days),
            "_days": days,
            "_complete": is_complete(tax, flags, expiration, review, config),
            "_active": active,
        }
        rows.append(row)
    rows.sort(key=lambda r: (not r["_active"], r["Employee Name"].lower()))
    return rows


def sorted_exceptions(roster: dict) -> list[dict]:
    return sorted(roster["exceptions"],
                  key=lambda x: (EXCEPTION_ORDER.get(x.get("type", ""), 9), x.get("who", "")))


def employees_csv(roster: dict, config: dict, today: dt.date,
                  roster_changes: str = "Baseline") -> list[list[str]]:
    """The full Employees sheet: employee block + spacer + Run Log + spacer + Exceptions."""
    headers = employee_headers(config)
    rows = build_employee_rows(roster, config, today)
    exceptions = sorted_exceptions(roster)
    run_date = today.isoformat()

    folder_names = list(config["dropbox"]["folders"].keys())
    active_count = sum(1 for r in rows if r["_active"])
    run_log = [run_date,
               f"{len(folder_names)} ({', '.join(folder_names)})",
               f"{active_count + len(roster['contractors'])} ({active_count} employees + "
               f"{len(roster['contractors'])} contractors)",
               str(len(exceptions)),
               roster_changes,
               "Complete"]
    exc_rows = [[x.get("who", ""), x.get("type", ""), x.get("detail", ""),
                 x.get("source", ""), run_date] for x in exceptions]

    out: list[list[str]] = [headers + [""] + RUN_LOG_HEADERS + [""] + EXCEPTION_HEADERS]
    line = 1
    side_index = 0

    def side_tables() -> list[str]:
        nonlocal side_index
        rl = run_log if side_index == 0 else [""] * len(RUN_LOG_HEADERS)
        ex = exc_rows[side_index] if side_index < len(exc_rows) else [""] * len(EXCEPTION_HEADERS)
        side_index += 1
        return [""] + rl + [""] + ex

    inactive_started = False
    for r in rows:
        if not r["_active"] and not inactive_started:
            inactive_started = True
            line += 1
            sep = [INACTIVE_SEPARATOR] + [""] * (len(headers) - 1)
            out.append(sep + side_tables())
        line += 1
        if r["_active"]:
            values = [str(r[h]) for h in headers]
            values[headers.index("Complete")] = complete_formula(line, headers, config)
        else:
            values = [""] * len(headers)
            values[0] = r["Employee Name"]
            values[headers.index("Active")] = "No"
            values[headers.index("Notes")] = r["Notes"]
        out.append(values + side_tables())

    # If there are more exceptions than employee rows, keep emitting side-table rows.
    while side_index < len(exc_rows):
        out.append([""] * len(headers) + side_tables())
    return out


def contractors_csv(roster: dict, config: dict, today: dt.date) -> list[list[str]]:
    run_date = today.isoformat()
    out = [CONTRACTOR_HEADERS]
    for c in sorted(roster["contractors"], key=lambda c: c["name"].lower()):
        folders = known_folders(c.get("folders", []), config)
        out.append([c["name"],
                    "Business entity" if c.get("entity") else "Individual",
                    flag(folders, "W9"),
                    ",".join(folders),
                    c.get("review", "") or "",
                    run_date, "", ""])
    return out


def write_csv(rows: list[list[str]], path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fp:
        csv.writer(fp).writerows(rows)


# --------------------------------------------------------------------------- CLI

def resolve_today(arg: str | None, roster: dict) -> dt.date:
    if arg:
        return dt.date.fromisoformat(arg)
    if roster.get("run_date"):
        return dt.date.fromisoformat(roster["run_date"])
    return dt.date.today()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="venue YAML, e.g. config/venue-a.yaml")
    ap.add_argument("--roster", required=True, help="roster JSON, e.g. data/sample_roster.json")
    ap.add_argument("--out", default="out", help="output directory (default: out/)")
    ap.add_argument("--today", help="run date YYYY-MM-DD (default: roster run_date, else today)")
    ap.add_argument("--roster-changes", default="Baseline", help="free text for the Run Log")
    args = ap.parse_args(argv)

    config = load_config(args.config)
    roster = load_roster(args.roster)
    today = resolve_today(args.today, roster)

    out_dir = Path(args.out) / today.isoformat() / Path(args.config).stem
    emp = employees_csv(roster, config, today, args.roster_changes)
    con = contractors_csv(roster, config, today)
    write_csv(emp, out_dir / "Employees.csv")
    write_csv(con, out_dir / "Contractors.csv")

    rows = build_employee_rows(roster, config, today)
    counts: dict[str, int] = {}
    for r in rows:
        if r["_active"]:
            counts[r["_status"]] = counts.get(r["_status"], 0) + 1
    print(f"{config['venue']}: wrote {out_dir}/Employees.csv ({len(emp)} rows, "
          f"{len(employee_headers(config))} employee columns) and Contractors.csv ({len(con)} rows)")
    print("active status counts: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
