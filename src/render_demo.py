#!/usr/bin/env python3
"""
Render a single self-contained demo page (site/index.html) from the venue configs
and the synthetic sample roster.

The page shows, per venue, what the weekly Google Sheet looks like after the Apps
Script formats it: the Employees block with its Run Log and Exceptions side tables,
the Contractors sheet, the drafted TABC alert emails, and a small stats strip.

Every value comes from the existing snapshot and alert functions; this module only
lays them out as HTML. Nothing here reads a real document.

CLI:
    python -m src.render_demo --out site [--roster data/sample_roster.json]
        [--config config/venue-a.yaml --config config/venue-b.yaml] [--today 2026-09-03]
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from html import escape
from pathlib import Path
from typing import Any

from src.alerts import render_all
from src.build_snapshot import (EXCEPTION_HEADERS, INACTIVE_SEPARATOR, RUN_LOG_HEADERS,
                                STATUS_EXPIRING, STATUS_LAPSED, build_employee_rows,
                                contractors_csv, employee_headers, employees_csv,
                                load_config, load_roster, resolve_today)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIGS = [ROOT / "config" / "venue-a.yaml", ROOT / "config" / "venue-b.yaml"]
DEFAULT_ROSTER = ROOT / "data" / "sample_roster.json"
REPO_URL = "https://github.com/gharvey135/hr-compliance-automation"
TITLE = "HR Compliance Automation, weekly snapshot demo"

# Same trigger the Apps Script uses: a row is red when Days Until Expiry reads "<N".
HIGHLIGHT_CLASS = "lapsing"


# --------------------------------------------------------------------------- data shaping

def venue_view(config: dict, roster: dict, today: dt.date) -> dict[str, Any]:
    """Everything the template needs for one venue tab, computed by the real code."""
    headers = employee_headers(config)
    rows = build_employee_rows(roster, config, today)
    sheet = employees_csv(roster, config, today)
    complete_by_name = {r["Employee Name"]: r["_complete"] for r in rows}
    warning_days = int(config["alerts"]["warning_days"])

    n = len(headers)
    rl_start, rl_end = n + 1, n + 1 + len(RUN_LOG_HEADERS)
    ex_start, ex_end = rl_end + 1, rl_end + 1 + len(EXCEPTION_HEADERS)

    employee_block: list[dict[str, Any]] = []
    run_log: list[list[str]] = []
    exceptions: list[list[str]] = []
    for line in sheet[1:]:
        left = line[:n]
        rl, ex = line[rl_start:rl_end], line[ex_start:ex_end]
        if any(rl):
            run_log.append(rl)
        if any(ex):
            exceptions.append(ex)
        if not any(left):
            continue  # overflow row that only carries side-table cells
        if left[0] == INACTIVE_SEPARATOR:
            employee_block.append({"kind": "separator", "cells": [left[0]]})
            continue
        cells = list(left)
        complete_idx = headers.index("Complete")
        kind = "inactive"
        if cells[complete_idx].startswith("=IF("):
            # The sheet shows the formula's result; mirror it with the Python evaluation.
            cells[complete_idx] = "Yes" if complete_by_name.get(cells[0]) else "No"
            kind = "active"
        employee_block.append({
            "kind": kind,
            "cells": cells,
            "highlight": cells[headers.index("Days Until Expiry")] == f"<{warning_days}",
        })

    active = [r for r in rows if r["_active"]]
    complete = sum(1 for r in active if r["_complete"])
    stats = [
        ("Active employees", str(len(active))),
        ("Complete", f"{round(100 * complete / len(active)) if active else 0}%"),
        (f"Expiring in {warning_days} days", str(sum(1 for r in active if r["_status"] == STATUS_EXPIRING))),
        ("Lapsed", str(sum(1 for r in active if r["_status"] == STATUS_LAPSED))),
        ("Missing docs", str(sum(1 for r in active if r["Docs Missing"]))),
    ]

    return {
        "name": config["venue"],
        "slug": "venue-" + str(config.get("short_code", config["venue"])).lower().replace(" ", "-"),
        "headers": headers,
        "employees": employee_block,
        "run_log": run_log,
        "exceptions": exceptions,
        "contractors": contractors_csv(roster, config, today),
        "drafts": render_all(rows, config, today),
        "recipients_configured": bool(config["alerts"].get("recipients_configured", False)),
        "stats": stats,
        "run_date": today.isoformat(),
        "folder_count": len(config["dropbox"]["folders"]),
    }


# --------------------------------------------------------------------------- html

CSS = """
:root {
  --bg: #f6f7f9; --panel: #ffffff; --ink: #1c2128; --muted: #5b6470; --line: #d9dee5;
  --accent: #1f5fbf; --red-bg: #f4c7c3; --red-ink: #9c0006; --green-bg: #d9ead3; --green-ink: #1e6b2a;
  --sep-bg: #eceff3; --code-bg: #f0f2f5;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14171b; --panel: #1d2127; --ink: #e6e9ee; --muted: #9aa4b2; --line: #333a44;
    --accent: #7fb0ff; --red-bg: #4a1d1d; --red-ink: #ffb3ad; --green-bg: #1c3a22; --green-ink: #9fe0a8;
    --sep-bg: #262b33; --code-bg: #171a1f;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
.wrap { max-width: 1400px; margin: 0 auto; padding: 20px 16px 48px; }
header h1 { font-size: 1.5rem; margin: 0 0 6px; }
header p { margin: 0 0 6px; color: var(--muted); }
a { color: var(--accent); }
.tabs { display: flex; gap: 8px; margin: 18px 0 12px; flex-wrap: wrap; }
.tabs button { background: var(--panel); color: var(--ink); border: 1px solid var(--line);
  padding: 8px 16px; border-radius: 6px; font: inherit; font-weight: 600; cursor: pointer; }
.tabs button[aria-selected="true"] { background: var(--accent); color: #fff; border-color: var(--accent); }
.tab { display: none; }
.tab.active { display: block; }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; margin: 0 0 18px; }
.stat { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; }
.stat .v { font-size: 1.5rem; font-weight: 700; line-height: 1.1; }
.stat .k { color: var(--muted); font-size: 0.8rem; }
h2 { font-size: 1.1rem; margin: 22px 0 8px; }
h3 { font-size: 0.95rem; margin: 12px 0 6px; color: var(--muted); }
.sheet { display: flex; gap: 16px; align-items: flex-start; flex-wrap: wrap; }
.sheet > .main { flex: 3 1 640px; min-width: 0; }
.sheet > .side { flex: 1 1 320px; min-width: 0; }
.scroll { overflow-x: auto; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; }
table { border-collapse: collapse; width: 100%; font-size: 13px; }
th, td { border: 1px solid var(--line); padding: 5px 8px; text-align: left; white-space: nowrap; vertical-align: top; }
th { position: sticky; top: 0; background: var(--panel); font-weight: 700; }
td.wrap-cell { white-space: normal; min-width: 220px; }
tr.lapsing td { background: var(--red-bg); color: var(--red-ink); }
td.yes { background: var(--green-bg); color: var(--green-ink); font-weight: 600; }
td.no { background: var(--red-bg); color: var(--red-ink); font-weight: 600; }
tr.separator td { background: var(--sep-bg); color: var(--muted); font-style: italic; }
tr.inactive td { color: var(--muted); }
.drafts { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
.draft { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 12px; min-width: 0; }
.draft .tier { font-size: 0.75rem; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; }
.draft .tier.urgent { color: var(--red-ink); }
.draft .subject { font-weight: 600; margin: 4px 0 8px; }
pre { margin: 0; background: var(--code-bg); border-radius: 6px; padding: 10px; overflow-x: auto;
  font: 12.5px/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; white-space: pre-wrap; }
.note { color: var(--muted); font-size: 0.85rem; margin: 6px 0 0; }
footer { margin-top: 32px; color: var(--muted); font-size: 0.85rem; }
@media (max-width: 600px) { .stat .v { font-size: 1.2rem; } header h1 { font-size: 1.2rem; } }
"""

JS = """
(function () {
  var buttons = document.querySelectorAll('.tabs button');
  var tabs = document.querySelectorAll('.tab');
  function show(id) {
    buttons.forEach(function (b) { b.setAttribute('aria-selected', b.dataset.tab === id ? 'true' : 'false'); });
    tabs.forEach(function (t) { t.classList.toggle('active', t.id === id); });
    if (history.replaceState) history.replaceState(null, '', '#' + id);
  }
  buttons.forEach(function (b) { b.addEventListener('click', function () { show(b.dataset.tab); }); });
  var initial = location.hash.slice(1);
  if (initial && document.getElementById(initial)) show(initial);
})();
"""


def _table(headers: list[str], body_rows: list[str]) -> str:
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body_rows)}</tbody></table></div>'


def _cells(values: list[str], wrap_cols: set[int] = frozenset(), classes: dict[int, str] | None = None) -> str:
    out = []
    for i, v in enumerate(values):
        cls = []
        if i in wrap_cols:
            cls.append("wrap-cell")
        if classes and i in classes:
            cls.append(classes[i])
        attr = f' class="{" ".join(cls)}"' if cls else ""
        out.append(f"<td{attr}>{escape(str(v))}</td>")
    return "".join(out)


def render_employees(v: dict) -> str:
    headers = v["headers"]
    complete_idx = headers.index("Complete")
    wrap = {headers.index("Docs Present (folders)"), headers.index("Docs Missing"),
            headers.index("Needs Review"), headers.index("Notes")}
    rows = []
    for r in v["employees"]:
        if r["kind"] == "separator":
            rows.append(f'<tr class="separator"><td colspan="{len(headers)}">{escape(r["cells"][0])}</td></tr>')
            continue
        classes = {}
        if r["kind"] == "active":
            classes[complete_idx] = "yes" if r["cells"][complete_idx] == "Yes" else "no"
        cls = " ".join(c for c in (r["kind"], HIGHLIGHT_CLASS if r.get("highlight") else "") if c)
        rows.append(f'<tr class="{cls}">{_cells(r["cells"], wrap, classes)}</tr>')
    return _table(headers, rows)


def render_side_tables(v: dict) -> str:
    rl = [f"<tr>{_cells(r, {1, 2, 4})}</tr>" for r in v["run_log"]]
    ex = [f"<tr>{_cells(r, {2, 3})}</tr>" for r in v["exceptions"]]
    return (f"<h3>Run Log</h3>{_table(RUN_LOG_HEADERS, rl)}"
            f"<h3>Exceptions ({len(v['exceptions'])})</h3>{_table(EXCEPTION_HEADERS, ex)}")


def render_contractors(v: dict) -> str:
    headers, *body = v["contractors"]
    rows = [f"<tr>{_cells(r, {3, 4, 7})}</tr>" for r in body]
    return _table(headers, rows)


def render_drafts(v: dict) -> str:
    if not v["drafts"]:
        return f'<p class="note">No TABC alerts due on {escape(v["run_date"])}.</p>'
    cards = []
    for d in v["drafts"]:
        cards.append(
            f'<div class="draft"><div class="tier {escape(d["tier"])}">{escape(d["tier"])} tier</div>'
            f'<div class="subject">Subject: {escape(d["subject"])}</div>'
            f'<pre>{escape(d["body"])}</pre></div>')
    note = ""
    if not v["recipients_configured"]:
        note = ('<p class="note">Recipients are not configured for this venue, so the scheduled task '
                'renders these but does not create Gmail drafts until they are.</p>')
    return f'<div class="drafts">{"".join(cards)}</div>{note}'


def render_stats(v: dict) -> str:
    return '<div class="stats">' + "".join(
        f'<div class="stat"><div class="v">{escape(val)}</div><div class="k">{escape(k)}</div></div>'
        for k, val in v["stats"]) + "</div>"


def render_venue(v: dict, active: bool) -> str:
    return f"""
<section class="tab{' active' if active else ''}" id="{escape(v['slug'])}" role="tabpanel">
  {render_stats(v)}
  <h2>Employees sheet, {escape(v['run_date'])} ({len(v['headers'])} columns, {v['folder_count']} Dropbox folders scanned)</h2>
  <p class="note">Rows in red are what the Apps Script highlights: Days Until Expiry reads "&lt;30", which covers expiring and lapsed certs. Complete is the evaluated sheet formula.</p>
  <div class="sheet">
    <div class="main">{render_employees(v)}</div>
    <div class="side">{render_side_tables(v)}</div>
  </div>
  <h2>Contractors sheet</h2>
  {render_contractors(v)}
  <h2>TABC alert drafts</h2>
  {render_drafts(v)}
</section>"""


def render_page(views: list[dict]) -> str:
    tabs = "".join(
        f'<button role="tab" data-tab="{escape(v["slug"])}" aria-selected="{"true" if i == 0 else "false"}">'
        f'{escape(v["name"])}</button>' for i, v in enumerate(views))
    panels = "".join(render_venue(v, i == 0) for i, v in enumerate(views))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{escape(TITLE)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>{escape(TITLE)}</h1>
  <p>Rendered from synthetic data by <code>src/render_demo.py</code>; the production version writes the same layout to Google Sheets weekly.</p>
  <p><a href="{REPO_URL}">Source on GitHub</a> &middot; <a href="{REPO_URL}/blob/main/docs/case-study.md">Case study</a> &middot; two venues, one code path, per-venue YAML config</p>
</header>
<div class="tabs" role="tablist">{tabs}</div>
{panels}
<footer>All names, dates, and files on this page are synthetic. No real employee data appears in the repository or on this page.</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""


# --------------------------------------------------------------------------- CLI

def build_site(out_dir: str | Path, config_paths: list[str | Path] | None = None,
               roster_path: str | Path = DEFAULT_ROSTER, today: str | None = None) -> Path:
    """Render index.html into out_dir and return its path."""
    roster = load_roster(roster_path)
    run_date = resolve_today(today, roster)
    views = [venue_view(load_config(p), roster, run_date) for p in (config_paths or DEFAULT_CONFIGS)]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "index.html"
    target.write_text(render_page(views), encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="site", help="output directory (default: site/)")
    ap.add_argument("--config", action="append", help="venue YAML; repeatable (default: both venues)")
    ap.add_argument("--roster", default=str(DEFAULT_ROSTER))
    ap.add_argument("--today", help="run date YYYY-MM-DD (default: roster run_date, else today)")
    args = ap.parse_args(argv)
    target = build_site(args.out, args.config, args.roster, args.today)
    print(f"wrote {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
