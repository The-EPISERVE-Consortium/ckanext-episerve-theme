"""The homepage charts: series and latest-value summary computed in the browser from the Parquet files."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

THEME = Path(__file__).parent.parent / "ckanext" / "episerve_theme"
SCRIPT = THEME / "fanstatic" / "home_charts.js"

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")


def run(expression):
    code = f"const c = require({json.dumps(str(SCRIPT))}); process.stdout.write(JSON.stringify({expression}));"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def day(ms):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d")


def test_covid_keeps_all_ages_and_the_last_364_days_in_date_order():
    rows = [{"Meldedatum": d, "Altersgruppe": a, "Inzidenz_7-Tage": v} for d, a, v in [
        ("2026-12-17", "00+", 12.1), ("2025-12-18", "00+", 9.0), ("2026-12-16", "00-04", 99.0),
        ("2025-12-19", "00+", 8.0)]]
    series = run(f"c.covidSeries({json.dumps(rows)})")
    assert [(day(t), v) for t, v in series] == [("2025-12-19", 8.0), ("2026-12-17", 12.1)]


def test_ili_takes_weekly_nationwide_values_without_averaging():
    rows = [{"Kalenderwoche": w, "Erkrankung": e, "Region": r, "Altersgruppe": a, "Inzidenz": v} for w, e, r, a, v in [
        ("2026-W50", "ILI", "Bundesweit", "00+", 2000), ("2026-W49", "ILI", "Bundesweit", "00+", 1000),
        ("2026-W50", "ARE", "Bundesweit", "00+", 7000), ("2026-W50", "ILI", "Bayern", "00+", 1),
        ("2026-W50", "ILI", "Bundesweit", "0-4", 2)]]
    series = run(f"c.iliSeries({json.dumps(rows)})")
    assert [(day(t), v) for t, v in series] == [("2026-11-30", 1000), ("2026-12-07", 2000)]


def test_rsv_takes_the_last_52_weeks_for_germany():
    rows = [{"Meldewoche": f"2025-W{w:02d}", "Region": "Deutschland", "Altersgruppe": "00+", "Inzidenz": w}
            for w in range(1, 53)]
    rows += [{"Meldewoche": "2026-W01", "Region": "Deutschland", "Altersgruppe": "00+", "Inzidenz": 0.35},
             {"Meldewoche": "2026-W01", "Region": "Berlin", "Altersgruppe": "00+", "Inzidenz": 50}]
    series = run(f"c.rsvSeries({json.dumps(rows)})")
    assert len(series) == 52
    assert series[0][1] == 2 and series[-1][1] == 0.35


def summary(points):
    return run("c.summary(%s.map(p => [Date.parse(p[0]), p[1]]))" % json.dumps(points))


def test_summary_compares_with_the_value_seven_days_earlier():
    result = summary([["2026-12-10", 10.0], ["2026-12-16", 99.0], ["2026-12-17", 12.0]])
    assert result["value"] == 12.0 and result["change"] == pytest.approx(20.0)


@pytest.mark.parametrize("points", [
    [["2026-12-10", 0], ["2026-12-17", 3.0]],          # no percentage of zero
    [["2026-12-03", 2.0], ["2026-12-17", 3.0]],        # the previous week is missing
])
def test_summary_has_no_change_when_it_cannot_be_computed(points):
    assert summary(points)["change"] is None


def test_labels_name_the_period_and_the_direction():
    assert run("c.weekLabel(Date.parse('2026-12-07'))") == "W50 (7–13 Dec 2026)"
    assert run("c.weekLabel(Date.parse('2026-11-30'))") == "W49 (30 Nov – 6 Dec 2026)"
    assert run("c.dayLabel(Date.parse('2026-12-17'))") == "17 Dec 2026"
    assert run("[c.changeLabel(59.09), c.changeLabel(-12.4), c.changeLabel(0.2), c.changeLabel(null)]") == [
        "▲ 59% vs previous week", "▼ 12% vs previous week", "no change vs previous week", ""]


def test_homepage_no_longer_uses_metabase_or_the_seven_week_average():
    page = (THEME / "templates" / "home" / "index.html").read_text()
    assert "metabase" not in page and "7-week" not in page
    assert "metabase" not in (THEME / "plugin.py").read_text().lower()


def test_chart_cards_have_these_titles():
    page = (THEME / "templates" / "home" / "index.html").read_text()
    titles = re.findall(r'<p class="epi-chart-title">(.*?)</p>', page)
    assert titles == ["COVID-19 Cases", "Flu-like Illness Cases", "RSV Cases"]
