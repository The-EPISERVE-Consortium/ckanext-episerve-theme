"""The "Leaderboard" tab of a benchmark: the models' best scored runs, ranked by MAE, and their forecasts.

The page asks ``/leaderboard-view/<QID>`` (plugin.py) after it has loaded. The route finds the benchmark whose
generated files have that QID in ``GET /benchmarks`` of the API server, reads ``GET /benchmarks/{id}/leaderboard``
(each model's best run) and ``…?all_runs=true`` (how many runs, against how many versions of the true values), and
renders ``view(...)``. The API reads the scores from its database; nothing is computed here. Nothing here imports
CKAN, so it can be tested on its own.
"""

import re
from datetime import date

from ckanext.episerve_theme.entry_head import head, is_draft_benchmark

RANK_BY = "mae"
_PREFIX = "model__prediction__generic__"
_QID = re.compile(r"Q\d{6,}")
# The columns after the ranking one; the order of the API's leaderboard page.
METRICS = (("mae", "MAE"), ("interval_score", "Interval score"), ("rmse", "RMSE"), ("coverage", "80% coverage"))


def qid_for(pkg: dict) -> str | None:
    """The QID of a benchmark entry (its generated files), or None: other entries have no Leaderboard tab."""
    if head(pkg, "")["kind"] != "benchmark" or is_draft_benchmark(pkg):
        return None
    name = (pkg.get("name") or "").upper()
    return name if _QID.fullmatch(name) else None


def benchmark_id(benchmarks, qid: str) -> int | None:
    """The API's id of the benchmark whose generated files have ``qid`` (from ``GET /benchmarks``), or None."""
    for b in benchmarks if isinstance(benchmarks, list) else []:
        files = (b or {}).get("generated_files") if isinstance(b, dict) else None
        if isinstance(files, dict) and str(files.get("qid") or "").upper() == qid.upper() and isinstance(b.get("id"), int):
            return b["id"]
    return None


def model_label(name: str) -> str:
    """The model's name as the API's leaderboard page shows it: without the generic forecast prefix."""
    return name.removeprefix(_PREFIX) or name


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _format(metric: str, value) -> str:
    number = _number(value)
    if number is None:
        return "–"
    if metric == "coverage":
        return f"{number * 100:.0f}%"
    return f"{number:,.1f}"


def _day(text) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _span(start, end) -> str:
    """``1 Aug – 30 Sep 2022``; the year once when both days are in it."""
    a, b = _day(start), _day(end)
    if not a or not b:
        return ""
    left = f"{a.day} {a:%b}" + ("" if a.year == b.year else f" {a.year}")
    return f"{left} – {b.day} {b:%b} {b.year}"


def _points(entry: dict) -> list[dict]:
    """The scored days: date, median forecast, 10% and 90% quantiles (None when missing) and the true value."""
    out = []
    for p in entry.get("points") or []:
        if not isinstance(p, dict) or not _day(p.get("date")):
            continue
        out.append({"d": str(p["date"])[:10], "f": _number(p.get("forecast")), "lo": _number(p.get("q10")),
                    "hi": _number(p.get("q90")), "t": _number(p.get("truth"))})
    return out


def view(best: dict, every: dict | None, model_pages: dict) -> dict:
    """What the Leaderboard tab shows.

    Args:
        best: ``GET /benchmarks/{id}/leaderboard`` (ranked by MAE, each model's best run).
        every: The same with ``all_runs=true``, or None when it could not be read (the notes are left out).
        model_pages: Model name -> CKAN name of the model's entry; models without one are shown without a link.

    Returns:
        ``rank_by``, ``rows`` (one per model, best first), ``runs`` (all scored runs), ``versions`` (versions of the
        true values the runs were scored against), ``window`` and ``chart`` (the series of the forecast chart).
    """
    benchmark = best.get("benchmark") if isinstance(best.get("benchmark"), dict) else {}
    rows, chart = [], []
    for entry in best.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("model_name") or "")
        metrics = entry.get("metrics") if isinstance(entry.get("metrics"), dict) else {}
        run = str(entry.get("run_qid") or "")
        label = model_label(name)
        rows.append({
            "rank": entry.get("rank"), "model": label, "model_page": model_pages.get(name),
            "baseline": "baseline" in name.lower(),
            "run": run, "run_page": run.lower() if _QID.fullmatch(run.upper()) else None,
            "scored": str(entry.get("scored_at") or "")[:10],
            "points": f"{entry.get('n_scored')}/{entry.get('n_expected')}",
            "metrics": [(key, label_, _format(key, metrics.get(key))) for key, label_ in METRICS],
        })
        chart.append({"model": label, "points": _points(entry)})
    runs = versions = None
    if isinstance(every, dict):
        entries = [e for e in every.get("entries") or [] if isinstance(e, dict)]
        runs = len(entries)
        versions = len({e.get("truth_commit") for e in entries if e.get("truth_commit")})
    return {
        "rank_by": best.get("rank_by") or RANK_BY, "rows": rows, "runs": runs, "versions": versions,
        "window": _span(benchmark.get("test_start"), benchmark.get("test_end")), "chart": chart,
    }
