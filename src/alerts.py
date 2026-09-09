#!/usr/bin/env python3
"""
Build TABC expiration alerts from a snapshot and render plain-text email drafts.

Two tiers, mutually exclusive:
    urgent  : days <= urgent_days, including already-lapsed certs (days < 0)
    warning : urgent_days < days <= warning_days

Only active employees qualify. Employees with no cert on file or a REVIEW
sentinel never alert (they surface through Docs Missing / Needs Review instead).

CLI:
    python -m src.alerts --config config/venue-a.yaml --roster data/sample_roster.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from dataclasses import dataclass
from typing import Any

from src.build_snapshot import (STATUS_EXPIRING, STATUS_LAPSED, build_employee_rows,
                                load_config, load_roster, resolve_today)

TIER_WARNING = "warning"
TIER_URGENT = "urgent"


@dataclass(frozen=True)
class Alert:
    name: str
    expiration: str
    days: int
    tier: str

    @property
    def lapsed(self) -> bool:
        return self.days < 0


def classify(days: int | None, status: str, active: bool, warning_days: int, urgent_days: int) -> str | None:
    """Return the tier for one employee, or None if no alert is due."""
    if not active or days is None:
        return None
    if status not in (STATUS_EXPIRING, STATUS_LAPSED):
        return None
    if days <= urgent_days:
        return TIER_URGENT
    if days <= warning_days:
        return TIER_WARNING
    return None


def build_alerts(rows: list[dict[str, Any]], config: dict) -> dict[str, list[Alert]]:
    """Group snapshot rows (from build_employee_rows) into {tier: [Alert, ...]},
    each list sorted soonest-expiring first."""
    warning_days = int(config["alerts"]["warning_days"])
    urgent_days = int(config["alerts"]["urgent_days"])
    groups: dict[str, list[Alert]] = {TIER_URGENT: [], TIER_WARNING: []}
    for r in rows:
        tier = classify(r["_days"], r["_status"], r["_active"], warning_days, urgent_days)
        if tier:
            groups[tier].append(Alert(r["Employee Name"], r["TABC Expiration"], r["_days"], tier))
    for tier in groups:
        groups[tier].sort(key=lambda a: (a.days, a.name.lower()))
    return groups


def subject(tier: str, config: dict) -> str:
    suffix = config["alerts"].get("subject_suffix", "")
    warning_days = config["alerts"]["warning_days"]
    if tier == TIER_URGENT:
        return f"URGENT: TABC certification(s) expired/expiring, immediate action required {suffix}".strip()
    return f"TABC expiration warning: certification(s) expiring within {warning_days} days {suffix}".strip()


def render_draft(tier: str, alerts: list[Alert], config: dict, today: dt.date) -> str:
    """Plain-text body for one tier. Returns '' when the tier has no alerts."""
    if not alerts:
        return ""
    venue = config["venue"]
    lines = [f"{venue} TABC compliance check, run date {today.isoformat()}.", ""]
    if tier == TIER_URGENT:
        lines.append("The following certifications are expired or expire within "
                     f"{config['alerts']['urgent_days']} days:")
    else:
        lines.append("The following certifications expire within "
                     f"{config['alerts']['warning_days']} days:")
    lines.append("")
    for a in alerts:
        if a.lapsed:
            lines.append(f"  - {a.name}: EXPIRED {a.expiration} ({-a.days} days ago)")
        elif a.days == 0:
            lines.append(f"  - {a.name}: expires TODAY ({a.expiration})")
        else:
            lines.append(f"  - {a.name}: expires {a.expiration} ({a.days} days remaining)")
    lines.append("")
    lines.append("A staff member may not serve alcohol on a lapsed TABC certification. "
                 "Anyone listed as EXPIRED cannot serve until renewed.")
    lines.append("")
    lines.append("This draft was prepared automatically from the weekly compliance snapshot. "
                 "Review before sending.")
    return "\n".join(lines)


def render_all(rows: list[dict[str, Any]], config: dict, today: dt.date) -> list[dict[str, str]]:
    """[{tier, subject, body}] for every tier that has at least one alert."""
    groups = build_alerts(rows, config)
    drafts = []
    for tier in (TIER_URGENT, TIER_WARNING):
        body = render_draft(tier, groups[tier], config, today)
        if body:
            drafts.append({"tier": tier, "subject": subject(tier, config), "body": body})
    return drafts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--roster", required=True)
    ap.add_argument("--today", help="run date YYYY-MM-DD (default: roster run_date, else today)")
    args = ap.parse_args(argv)

    config = load_config(args.config)
    roster = load_roster(args.roster)
    today = resolve_today(args.today, roster)
    rows = build_employee_rows(roster, config, today)
    drafts = render_all(rows, config, today)

    if not config["alerts"].get("recipients_configured", False):
        print(f"[{config['venue']}] recipients not configured: drafts rendered below but "
              "the scheduled task would skip creating them.\n")
    if not drafts:
        print(f"[{config['venue']}] no TABC alerts due on {today.isoformat()}.")
        return 0
    for d in drafts:
        print(f"=== {d['tier'].upper()} ===")
        print(f"Subject: {d['subject']}")
        print(d["body"])
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
