"""The "Leaderboard" tab of a benchmark: the view of the API's leaderboard, its route and its templates.

The fixture holds what the API server answered for benchmark 1 (AMELAG SARS-CoV-2, 8 Wochen): the benchmark list,
the leaderboard ranked by MAE (each model's best run) and, shortened, every scored run.
"""

import json
import urllib.error
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import jinja2
import pytest

from ckanext.episerve_theme import leaderboard as lb
from test_forecast_proxy import proxy  # noqa: F401  (fixture: the plugin with CKAN and Flask stubs)
from test_forecast_template import TEMPLATES, render_page

QID = "Q1792271371429"
DATA = json.loads((Path(__file__).parent / "data/leaderboard_benchmark_1.json").read_text(encoding="utf-8"))
PAGES = {"model__prediction__generic__chronos2-small": "q3303530955313",
         "model__prediction__generic__timesfm": "q7611536028271"}


def benchmark(**extra):
    return {"name": QID.lower(), "groups": [{"name": "type-benchmark-data"}], "extras": [], **extra}


def view(every=DATA["every"], pages=PAGES):
    return lb.view(DATA["best"], every, pages)


# ── view ──────────────────────────────────────────────────────────────────────

def test_only_benchmarks_have_a_leaderboard():
    assert lb.qid_for(benchmark()) == QID
    assert lb.qid_for({"name": "q1", "groups": [{"name": "type-benchmark-data"}]}) is None
    assert lb.qid_for({"name": QID.lower(), "groups": [{"name": "type-model"}]}) is None
    assert lb.qid_for({"name": QID.lower(), "extras": [{"key": "dataset_type", "value": "benchmark-data"}]}) == QID


def test_the_benchmark_is_found_by_the_qid_of_its_generated_files():
    assert lb.benchmark_id(DATA["benchmarks"], QID) == 1
    assert lb.benchmark_id(DATA["benchmarks"], QID.lower()) == 1
    assert lb.benchmark_id(DATA["benchmarks"], "Q1") is None
    assert lb.benchmark_id([{"id": 2, "generated_files": None}, "x", None], QID) is None
    assert lb.benchmark_id({"not": "a list"}, QID) is None


def test_rows_are_the_models_best_runs_ranked_by_mae():
    v = view()
    assert v["rank_by"] == "mae"
    assert [(r["rank"], r["model"]) for r in v["rows"]] == [(1, "chronos2-small"), (2, "null-model"), (3, "timesfm")]
    first = v["rows"][0]
    assert first["metrics"] == [("mae", "MAE", "3,114.7"), ("interval_score", "Interval score", "61,905.4"),
                                ("rmse", "RMSE", "3,546.9"), ("coverage", "80% coverage", "100%")]
    assert first["model_page"] == "q3303530955313" and first["run"] == "Q1792239473366"
    assert first["run_page"] == "q1792239473366" and first["scored"] == "2026-10-17" and first["points"] == "8/8"
    assert v["rows"][1]["model_page"] is None          # no CKAN entry known: shown without a link
    assert v["rows"][2]["metrics"][3] == ("coverage", "80% coverage", "38%")


def test_notes_count_the_runs_and_the_versions_of_the_true_values():
    v = view()
    assert v["runs"] == 30 and v["versions"] == 2
    assert v["window"] == "19 Aug – 7 Oct 2026"
    assert view(every=None)["runs"] is None and view(every=None)["versions"] is None


def test_the_chart_has_each_models_forecast_and_the_true_values():
    chart = view()["chart"]
    assert [c["model"] for c in chart] == ["chronos2-small", "null-model", "timesfm"]
    p = chart[0]["points"][0]
    assert p["d"] == "2026-08-19" and p["lo"] < p["f"] < p["hi"] and p["t"] == pytest.approx(6586.7086873)


def test_missing_or_odd_values_do_not_break_the_view():
    best = {"rank_by": "mae", "benchmark": {"test_start": "2021-12-20", "test_end": "2022-01-09"}, "entries": [
        {"rank": 1, "model_name": "model__x__baseline", "run_qid": "not-a-qid", "metrics": {"mae": None, "rmse": "x"},
         "points": [{"date": "bad"}, {"date": "2021-12-20", "forecast": 1, "truth": True}]}, "junk"]}
    v = lb.view(best, {"entries": "no"}, {})
    row = v["rows"][0]
    assert row["model"] == "model__x__baseline" and row["baseline"] is True and row["run_page"] is None
    assert [m[2] for m in row["metrics"]] == ["–", "–", "–", "–"]
    assert v["chart"][0]["points"] == [{"d": "2021-12-20", "f": 1, "lo": None, "hi": None, "t": None}]
    assert v["window"] == "20 Dec 2021 – 9 Jan 2022" and v["runs"] == 0 and v["versions"] == 0


# ── templates ─────────────────────────────────────────────────────────────────

def render_body(v, api_url="https://api.example/benchmarks/1/leaderboard?rank_by=mae"):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    h = SimpleNamespace(url_for=lambda route, id=None: f"/dataset/{id}")
    return env.get_template("package/snippets/leaderboard_body.html").render(
        view=v, api_url=api_url, h=h, _=lambda text: text % {})   # CKAN's gettext %-formats every text


def test_body_shows_the_ranking_with_mae_first():
    html = render_body(view())
    assert 'data-count="3"' in html
    assert "<b>30 runs</b> scored; each model&#39;s best run is shown." in html
    assert "Runs were scored against 2 versions of the true values." in html
    assert '<th class="num rankby">MAE ↓</th>' in html
    assert html.index("MAE ↓") < html.index("Interval score") < html.index("RMSE") < html.index("80% coverage")
    assert '<a href="/dataset/q3303530955313">chronos2-small</a>' in html
    assert '<a class="epi-lb-run" href="/dataset/q1792239473366">Q1792239473366</a>' in html
    assert "Forecast window 19 Aug – 7 Oct 2026." in html
    assert '<tr class="best">' in html and html.count('class="epi-lb-name') == 3
    assert "https://api.example/benchmarks/1/leaderboard?rank_by=mae" in html


def test_body_without_entries_says_so():
    html = render_body(lb.view({"entries": []}, {"entries": []}, {}))
    assert 'data-count="0"' in html and "No runs on this leaderboard yet." in html and "<table" not in html


def test_body_without_more_runs_or_versions_has_no_notes():
    html = render_body(view(every=None))
    assert "runs</b> scored" not in html and "versions of the true values" not in html


def test_body_escapes_names_and_chart_data():
    best = json.loads(json.dumps(DATA["best"]))
    best["entries"][0]["model_name"] = "<script>x</script>"
    html = render_body(lb.view(best, None, {}))
    assert "<script>x</script>" not in html and "&lt;script&gt;x&lt;/script&gt;" in html
    assert "\\u003cscript\\u003ex\\u003c/script\\u003e" in html          # inside the chart's JSON


def test_the_page_has_the_tab_after_the_overview():
    page = benchmark(id="id", type="dataset", state="active", notes="", resources=[])
    html = render_page(package=page, leaderboard_qid=QID)
    assert "epiTab(this,'tab-leaderboard'); epiLeaderboard()" in html
    assert '<span class="epi-tab-count" hidden></span>' in html
    assert html.index("'tab-leaderboard'") < html.index("'tab-resources'")
    assert 'id="tab-leaderboard" style="display:none"' in html
    assert f'class="epi-leaderboard" data-qid="{QID}"' in html and "/leaderboard-view/" in html
    assert "tab-leaderboard" not in render_page("raw-data")


# ── route ─────────────────────────────────────────────────────────────────────

def serve(monkeypatch, proxy, error=None, every_error=None, benchmarks=None):
    module, state = proxy
    state["package"] = benchmark()
    asked = []

    def urlopen(url, timeout=None):
        asked.append(url.split("cluster.local", 1)[-1])
        if error:
            raise error
        if url.endswith("/benchmarks"):
            return BytesIO(json.dumps(DATA["benchmarks"] if benchmarks is None else benchmarks).encode())
        if "all_runs=true" in url:
            if every_error:
                raise every_error
            return BytesIO(json.dumps(DATA["every"]).encode())
        return BytesIO(json.dumps(DATA["best"]).encode())

    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(module, "_model_pages", lambda: PAGES)
    monkeypatch.setattr(module.toolkit, "render", lambda template, extra_vars: (
        f"{template}:{len(extra_vars['view']['rows'])}:{extra_vars['view']['runs']}:{extra_vars['api_url']}"), raising=False)
    return module.leaderboard_view(QID.lower()), asked


def test_route_finds_the_benchmark_then_reads_its_leaderboard(monkeypatch, proxy):
    response, asked = serve(monkeypatch, proxy)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert response.body == ("package/snippets/leaderboard_body.html:3:30:"
                             "https://api.episerve.zib.de/benchmarks/1/leaderboard?rank_by=mae")
    assert asked == ["/benchmarks", "/benchmarks/1/leaderboard?rank_by=mae",
                     "/benchmarks/1/leaderboard?rank_by=mae&all_runs=true"]


def test_route_still_answers_when_every_run_cannot_be_read(monkeypatch, proxy):
    response, _ = serve(monkeypatch, proxy, every_error=OSError("down"))
    assert response.status_code == 200 and response.body.split(":")[2] == "None"


@pytest.mark.parametrize("kwargs,status", [
    ({"benchmarks": []}, 404),
    ({"error": urllib.error.HTTPError("u", 404, "no", {}, None)}, 404),
    ({"error": urllib.error.HTTPError("u", 500, "no", {}, None)}, 502),
    ({"error": OSError("down")}, 502),
])
def test_route_errors(monkeypatch, proxy, kwargs, status):
    response, _ = serve(monkeypatch, proxy, **kwargs)
    assert response.status_code == status


def test_route_refuses_other_entries(monkeypatch, proxy):
    module, state = proxy
    state["package"] = {"groups": [{"name": "type-model"}], "name": QID.lower()}
    assert module.leaderboard_view(QID.lower()).status_code == 404
    assert module.leaderboard_view("../x").status_code == 400
    state["package"], state["denied"] = benchmark(), True
    assert module.leaderboard_view(QID.lower()).status_code == 404
