import datetime as dt

import pytest

from src.alerts import (TIER_URGENT, TIER_WARNING, Alert, build_alerts, classify, main,
                        render_all, render_draft, subject)
from src.build_snapshot import (STATUS_CURRENT, STATUS_EXPIRING, STATUS_LAPSED, STATUS_MISSING,
                                STATUS_REVIEW, build_employee_rows)


@pytest.mark.parametrize("days,status,active,expected", [
    (31, STATUS_CURRENT, True, None),
    (30, STATUS_EXPIRING, True, TIER_WARNING),   # inclusive warning edge
    (16, STATUS_EXPIRING, True, TIER_WARNING),
    (15, STATUS_EXPIRING, True, TIER_URGENT),    # inclusive urgent edge
    (0, STATUS_EXPIRING, True, TIER_URGENT),
    (-1, STATUS_LAPSED, True, TIER_URGENT),
    (-400, STATUS_LAPSED, True, TIER_URGENT),
    (5, STATUS_EXPIRING, False, None),           # Active=No never alerts
    (None, STATUS_MISSING, True, None),
    (None, STATUS_REVIEW, True, None),
])
def test_classify(days, status, active, expected):
    assert classify(days, status, active, 30, 15) == expected


def test_tiers_are_mutually_exclusive_and_sorted(roster, config_a, today):
    rows = build_employee_rows(roster, config_a, today)
    groups = build_alerts(rows, config_a)
    urgent = [a.name for a in groups[TIER_URGENT]]
    warning = [a.name for a in groups[TIER_WARNING]]
    assert urgent == ["Dashiell Pemberton", "Theo Vanderbilt", "Marisol Quintero"]
    assert warning == ["Nico Castellanos", "Kai Thornbury"]
    assert not set(urgent) & set(warning)
    assert [a.days for a in groups[TIER_URGENT]] == sorted(a.days for a in groups[TIER_URGENT])


def test_inactive_lapsed_employee_excluded(roster, config_a, today):
    rows = build_employee_rows(roster, config_a, today)
    names = {a.name for tier in build_alerts(rows, config_a).values() for a in tier}
    assert "Ezra Holloway" not in names          # lapsed 08/01/2026 but Active=No
    assert "Nadia Okonkwo" not in names          # no cert on file
    assert "Rowan Whitlock" not in names         # REVIEW


def test_custom_thresholds_reshape_groups(roster, config_a, today):
    cfg = {**config_a, "alerts": {**config_a["alerts"], "warning_days": 45, "urgent_days": 25}}
    rows = build_employee_rows(roster, cfg, today)
    groups = build_alerts(rows, cfg)
    assert "Ines Falconer" in [a.name for a in groups[TIER_WARNING]]      # 31 days now warns
    assert "Nico Castellanos" in [a.name for a in groups[TIER_URGENT]]  # 22 <= 25


def test_render_draft_marks_expired_and_days_remaining(config_a, today):
    alerts = [Alert("Theo Vanderbilt", "07/10/2026", -55, TIER_URGENT),
              Alert("Marisol Quintero", "09/18/2026", 15, TIER_URGENT),
              Alert("Someone Today", "09/03/2026", 0, TIER_URGENT)]
    body = render_draft(TIER_URGENT, alerts, config_a, today)
    assert "Theo Vanderbilt: EXPIRED 07/10/2026 (55 days ago)" in body
    assert "Marisol Quintero: expires 09/18/2026 (15 days remaining)" in body
    assert "Someone Today: expires TODAY" in body
    assert "may not serve alcohol" in body
    assert "Venue A" in body and today.isoformat() in body
    assert "\u2014" not in body   # no em dashes in outgoing mail


def test_render_draft_empty_when_no_alerts(config_a, today):
    assert render_draft(TIER_WARNING, [], config_a, today) == ""


def test_subjects_carry_venue_suffix_and_threshold(config_a, config_b):
    assert subject(TIER_URGENT, config_a).startswith("URGENT:")
    assert subject(TIER_URGENT, config_a).endswith("(Venue A)")
    assert "within 30 days" in subject(TIER_WARNING, config_b)
    assert subject(TIER_WARNING, config_b).endswith("(Venue B)")


def test_render_all_only_emits_populated_tiers(roster, config_a, today):
    rows = build_employee_rows(roster, config_a, today)
    drafts = render_all(rows, config_a, today)
    assert [d["tier"] for d in drafts] == [TIER_URGENT, TIER_WARNING]
    # A run date far in the future: everyone is lapsed, warning tier disappears.
    later = dt.date(2029, 1, 1)
    drafts = render_all(build_employee_rows(roster, config_a, later), config_a, later)
    assert [d["tier"] for d in drafts] == [TIER_URGENT]
    assert "Avery Blackwood: EXPIRED" in drafts[0]["body"]


def test_cli_prints_drafts_and_guard_notice(capsys):
    assert main(["--config", "config/venue-a.yaml", "--roster", "data/sample_roster.json"]) == 0
    out = capsys.readouterr().out
    assert "recipients not configured" in out     # Venue A guard
    assert "=== URGENT ===" in out and "=== WARNING ===" in out
    assert main(["--config", "config/venue-b.yaml", "--roster", "data/sample_roster.json",
                 "--today", "2027-06-01"]) == 0
    out = capsys.readouterr().out
    assert "recipients not configured" not in out
    assert "=== WARNING ===" not in out           # by mid-2027 only lapsed certs remain
