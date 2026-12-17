import csv
import datetime as dt

import pytest

from src.build_snapshot import (INACTIVE_SEPARATOR, NOT_FOUND, REVIEW, STATUS_CURRENT,
                                STATUS_EXPIRING, STATUS_LAPSED, STATUS_MISSING, STATUS_REVIEW,
                                build_employee_rows, column_letter, complete_formula,
                                compute_status, contractors_csv, days_label, days_to_expiry,
                                docs_missing, employee_headers, employees_csv, is_complete,
                                main, tax_form)


def by_name(rows, name):
    return next(r for r in rows if r["Employee Name"] == name)


# ---------------------------------------------------------------- status computation

@pytest.mark.parametrize("expiration,expected", [
    ("04/12/2028", STATUS_CURRENT),
    ("10/04/2026", STATUS_CURRENT),    # 31 days: just outside the window
    ("10/03/2026", STATUS_EXPIRING),   # 30 days: inclusive edge
    ("09/03/2026", STATUS_EXPIRING),   # expires today: still valid, 0 days
    ("09/02/2026", STATUS_LAPSED),     # yesterday
    ("11/03/2025", STATUS_LAPSED),
    (NOT_FOUND, STATUS_MISSING),
    ("", STATUS_MISSING),
    (None, STATUS_MISSING),
    (REVIEW, STATUS_REVIEW),
    ("not a date", STATUS_REVIEW),     # unparseable never guesses
])
def test_compute_status(expiration, expected, today):
    assert compute_status(expiration, today, 30) == expected


def test_days_to_expiry_signed_and_none(today):
    assert days_to_expiry("09/18/2026", today) == 15
    assert days_to_expiry("07/10/2026", today) == -55
    assert days_to_expiry("2026-09-04", today) == 1      # ISO also accepted
    assert days_to_expiry(NOT_FOUND, today) is None
    assert days_to_expiry(REVIEW, today) is None


def test_days_label_threshold_edges():
    assert days_label(31, 30) == ">30"
    assert days_label(30, 30) == "<30"
    assert days_label(0, 30) == "<30"
    assert days_label(-400, 30) == "<30"   # lapsed rides the same highlight rule
    assert days_label(None, 30) == ""
    assert days_label(46, 45) == ">45"     # label follows the configured threshold


# ---------------------------------------------------------------- flags

def test_tax_form_prefers_w4_then_w9():
    assert tax_form(["W4", "W9"]) == "W-4"
    assert tax_form(["W9"]) == "W-9"
    assert tax_form(["TABC", "ID"]) == "No"


def test_docs_missing_uses_config_checks(config_a, config_b):
    assert docs_missing(["W4", "TABC", "ID"], config_a) == ""
    assert docs_missing(["TABC"], config_a) == "ID, Tax (W-4/W-9)"
    assert docs_missing(["W9"], config_a) == "TABC, ID"
    # Venue B additionally tracks direct deposit.
    assert docs_missing(["W4", "TABC", "ID"], config_b) == "DD"


def test_is_complete_requires_every_condition(config_a):
    ok = dict(tax="W-4", flags={"ID on File": "Yes"}, expiration="04/12/2028", review="")
    assert is_complete(**ok, config=config_a) is True
    assert is_complete(**{**ok, "tax": "No"}, config=config_a) is False
    assert is_complete(**{**ok, "flags": {"ID on File": "No"}}, config=config_a) is False
    assert is_complete(**{**ok, "expiration": NOT_FOUND}, config=config_a) is False
    assert is_complete(**{**ok, "expiration": REVIEW}, config=config_a) is False
    assert is_complete(**{**ok, "review": "blurry"}, config=config_a) is False


# ---------------------------------------------------------------- sheet layout

def test_column_letter():
    assert [column_letter(i) for i in (0, 1, 25, 26, 27)] == ["A", "B", "Z", "AA", "AB"]


def test_headers_differ_per_venue(config_a, config_b):
    a, b = employee_headers(config_a), employee_headers(config_b)
    assert len(a) == 14 and len(b) == 15
    assert "Comp Agreement Signed" in a and "Handbook Signed" not in a
    assert "Handbook Signed" in b and "Payment Terms Signed" in b
    # Fixed head and tail are shared across venues.
    assert a[:6] == b[:6]
    assert a[-5:] == b[-5:] == ["Complete", "Needs Review", "Date Scanned", "Active", "Notes"]


def test_complete_formula_tracks_column_positions(config_a, config_b):
    fa = complete_formula(2, employee_headers(config_a), config_a)
    fb = complete_formula(2, employee_headers(config_b), config_b)
    # Venue A: Needs Review is column K. Venue B has one more flag column, so it is L.
    assert fa == ('=IF(AND(F2<>"No", F2<>"REVIEW", G2="Yes", D2<>"Not Found", '
                  'D2<>"REVIEW", K2=""), "Yes", "No")')
    assert 'L2=""' in fb and 'K2=""' not in fb


def test_rows_active_first_alphabetical_then_inactive(roster, config_a, today):
    rows = build_employee_rows(roster, config_a, today)
    assert len(rows) == 12
    active = [r["Employee Name"] for r in rows if r["_active"]]
    inactive = [r["Employee Name"] for r in rows if not r["_active"]]
    assert active == sorted(active, key=str.lower)
    assert inactive == ["Ezra Holloway"]
    assert rows[-1]["Employee Name"] == "Ezra Holloway"


def test_sample_roster_status_mix(roster, config_a, today):
    rows = build_employee_rows(roster, config_a, today)
    status = {r["Employee Name"]: r["_status"] for r in rows if r["_active"]}
    assert status["Avery Blackwood"] == STATUS_CURRENT
    assert status["Ines Falconer"] == STATUS_CURRENT       # 31 days
    assert status["Kai Thornbury"] == STATUS_EXPIRING      # 30 days
    assert status["Nico Castellanos"] == STATUS_EXPIRING
    assert status["Marisol Arriaga"] == STATUS_EXPIRING   # 15 days
    assert status["Theo Vanderbilt"] == STATUS_LAPSED
    assert status["Dashiell Pemberton"] == STATUS_LAPSED
    assert status["Nadia Okonkwo"] == STATUS_MISSING
    assert status["Rowan Whitlock"] == STATUS_REVIEW
    assert sorted(set(status.values())) == sorted(
        [STATUS_CURRENT, STATUS_EXPIRING, STATUS_LAPSED, STATUS_MISSING, STATUS_REVIEW])


def test_venue_specific_flags_from_same_roster(roster, config_a, config_b, today):
    a = by_name(build_employee_rows(roster, config_a, today), "Avery Blackwood")
    b = by_name(build_employee_rows(roster, config_b, today), "Avery Blackwood")
    assert a["Docs Present (folders)"] == "W4,TABC,ID,SSN,COMP,DD"
    assert b["Docs Present (folders)"] == "ID,TABC,W4,DD,HANDBOOK,PAYTERMS"
    assert a["Comp Agreement Signed"] == "Yes" and "Handbook Signed" not in a
    assert b["Handbook Signed"] == "Yes" and b["SSN on W-4"] == "Yes"
    assert a["_complete"] is True and b["_complete"] is True


def test_complete_false_when_id_missing_even_with_valid_cert(roster, config_a, today):
    r = by_name(build_employee_rows(roster, config_a, today), "Nico Castellanos")
    assert r["TABC Expiration"] == "09/25/2026" and r["ID on File"] == "No"
    assert r["_complete"] is False


def test_employees_csv_layout(roster, config_a, today):
    rows = employees_csv(roster, config_a, today)
    headers = employee_headers(config_a)
    n = len(headers)
    # header row: employee block, spacer, run log (6), spacer, exceptions (5)
    assert rows[0][n] == "" and rows[0][n + 1] == "Run Date" and rows[0][n + 8] == "Employee / Folder"
    assert all(len(r) == n + 1 + 6 + 1 + 5 for r in rows)
    # Run Log data only on the first data row.
    assert rows[1][n + 1] == today.isoformat() and rows[1][n + 6] == "Complete"
    assert rows[2][n + 1] == ""
    # Exceptions sorted: expired first, business entity last.
    types = [r[n + 9] for r in rows[1:] if r[n + 9]]
    assert types[0] == "Expired document" and types[-1] == "Business entity"
    assert len(types) == 5
    # Complete cells are formulas whose row number matches the CSV line.
    complete_col = headers.index("Complete")
    assert rows[1][complete_col].startswith("=IF(AND(F2")
    assert rows[5][complete_col].startswith("=IF(AND(F6")
    # Separator then a name-only inactive row.
    sep = next(i for i, r in enumerate(rows) if r[0] == INACTIVE_SEPARATOR)
    assert rows[sep + 1][0] == "Ezra Holloway"
    assert rows[sep + 1][headers.index("Active")] == "No"
    assert rows[sep + 1][complete_col] == ""


def test_contractors_csv(roster, config_a, today):
    rows = contractors_csv(roster, config_a, today)
    assert rows[0][0] == "Contractor / Entity"
    assert [r[0] for r in rows[1:]] == ["Bram Winterbourne", "Moonlight Sound Co. (Felix Abernathy)",
                                        "Ophelia Starling"]
    entity = rows[2]
    assert entity[1] == "Business entity" and entity[2] == "Yes"
    assert rows[3][3] == "W9,DD"


def test_cli_writes_dated_folder(tmp_path, capsys):
    rc = main(["--config", "config/venue-b.yaml", "--roster", "data/sample_roster.json",
               "--out", str(tmp_path), "--today", "2026-09-03"])
    assert rc == 0
    emp = tmp_path / "2026-09-03" / "venue-b" / "Employees.csv"
    con = tmp_path / "2026-09-03" / "venue-b" / "Contractors.csv"
    assert emp.exists() and con.exists()
    with open(emp, newline="") as fp:
        parsed = list(csv.reader(fp))
    assert parsed[0][:2] == ["Employee Name", "Docs Present (folders)"]
    assert len(parsed) == 1 + 11 + 1 + 1   # header + active + separator + inactive
    out = capsys.readouterr().out
    assert "expiring=3" in out and "lapsed=2" in out


def test_cli_two_venues_same_date_do_not_overwrite(tmp_path):
    for venue in ("venue-a", "venue-b"):
        assert main(["--config", f"config/{venue}.yaml", "--roster", "data/sample_roster.json",
                     "--out", str(tmp_path), "--today", "2026-09-03"]) == 0
    headers = {}
    for venue in ("venue-a", "venue-b"):
        with open(tmp_path / "2026-09-03" / venue / "Employees.csv", newline="") as fp:
            headers[venue] = next(csv.reader(fp))
    assert "Handbook Signed" not in headers["venue-a"]
    assert "Handbook Signed" in headers["venue-b"]


def test_no_sensitive_fields_in_output(roster, config_a, today):
    """Every cell is a name, folder key, flag, date, formula, or note. No digit runs
    that look like an SSN or license number."""
    import re
    ssn_like = re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\b\d{9}\b")
    for row in employees_csv(roster, config_a, today) + contractors_csv(roster, config_a, today):
        for cell in row:
            assert not ssn_like.search(cell), cell
