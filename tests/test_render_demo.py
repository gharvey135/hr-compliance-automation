import re

import pytest

from src.render_demo import HIGHLIGHT_CLASS, build_site, main, venue_view


@pytest.fixture(scope="module")
def html(tmp_path_factory) -> str:
    out = tmp_path_factory.mktemp("site")
    target = build_site(out)
    assert target.exists()
    assert target.name == "index.html"
    return target.read_text(encoding="utf-8")


def test_page_contains_both_venue_tabs(html):
    assert "Venue A" in html and "Venue B" in html
    assert 'id="venue-a"' in html and 'id="venue-b"' in html
    assert html.count('role="tabpanel"') == 2


def test_lapsed_and_expiring_rows_are_highlighted(html):
    highlighted = re.findall(rf'<tr class="active {HIGHLIGHT_CLASS}">', html)
    # 2 lapsed + 3 expiring per venue, two venues; the inactive lapsed cert is not highlighted.
    assert len(highlighted) == 10
    assert re.search(rf'<tr class="active {HIGHLIGHT_CLASS}"><td>Dashiell Pemberton</td>', html)
    assert not re.search(rf'<tr class="[^"]*{HIGHLIGHT_CLASS}[^"]*"><td>Ezra Holloway</td>', html)


def test_alert_draft_names_lapsed_employee(html):
    assert "Theo Vanderbilt: EXPIRED 07/10/2026 (55 days ago)" in html
    assert "Dashiell Pemberton: EXPIRED 11/03/2025" in html
    assert "URGENT: TABC certification(s) expired/expiring" in html
    assert "Ezra Holloway: EXPIRED" not in html  # Active=No never alerts


def test_complete_column_is_evaluated_and_colored(html):
    assert "=IF(AND(" not in html  # formula text never leaks into the page
    assert '<td class="yes">Yes</td>' in html and '<td class="no">No</td>' in html


def test_side_tables_and_contractors_present(html):
    assert "Run Log" in html and "Exceptions (5)" in html
    assert "Moonlight Sound Co. (Felix Abernathy)" in html
    assert "Business entity" in html


def test_stats_strip_counts(config_a, roster, today):
    stats = dict(venue_view(config_a, roster, today)["stats"])
    assert stats["Active employees"] == "11"
    assert stats["Lapsed"] == "2"
    assert stats["Expiring in 30 days"] == "3"
    assert stats["Complete"].endswith("%")


def test_no_sensitive_digit_runs_and_no_em_dash(html):
    assert not re.search(r"\b\d{3}-\d{2}-\d{4}\b", html)
    assert "\u2014" not in html  # em dash


def test_cli_writes_file(tmp_path, capsys):
    assert main(["--out", str(tmp_path / "s")]) == 0
    assert (tmp_path / "s" / "index.html").exists()
    assert "wrote" in capsys.readouterr().out
