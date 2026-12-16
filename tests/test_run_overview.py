"""The Overview of a model run (run_overview.view and snippets/run_overview.html)."""

import json

from ckanext.episerve_theme.run_overview import view
from test_forecast_template import render_page

BM = "Q1792274309877"
COMMIT = "4e98308a" + "0" * 56
CARD = {
    "model_task": json.dumps({"type": "simulation"}),
    "model_parameters": json.dumps({"type": "object", "required": ["population"], "properties": {
        "population": {"type": "integer", "unit": "persons", "description": "People in the population."},
        "seed": {"type": "integer", "default": 7, "description": "Random seed."}}}),
    "model_outputs": json.dumps([{"file": "states.parquet", "format": "parquet", "description": "One row per day.",
                                  "columns": [{"name": "day", "role": "time", "type": "integer"},
                                              {"name": "new_infections", "role": "flow", "type": "integer",
                                               "description": "Transitions from S to E."}]}]),
}
FDO = {"provenance": {"prov:startedAtTime": "2026-10-17T22:23:31Z", "prov:endedAtTime": "2026-10-17T22:23:56Z",
                      "prov:wasAssociatedWith": {"@id": "ghcr.io/the-episerve-consortium/model__x@sha256:" + "a" * 64}}}


def run(extras, resources=()):
    return {"name": "q1", "extras": [{"key": k, "value": v} for k, v in extras.items()],
            "resources": [{"url": f"https://doip.example/doip/retrieve/Q1/{r}"} for r in resources]}


def header(**kwargs):
    return {"model": "model__prediction__generic__chronos2-small", "model_qid": "Q33", "model_version": None,
            "sources": [], "sql": [], "notes": "", **kwargs}


def test_a_run_on_a_benchmark_input_file_says_it_can_be_scored():
    pkg = run({"status": "success", "input_sources": json.dumps(
        [f"https://doip.example/doip/retrieve/{BM}/input.parquet?version={COMMIT}"])}, ["output/run.log"])
    v = view(pkg, header(sources=[{"qid": BM, "title": "Benchmark 3", "version": COMMIT, "benchmark": True}]),
             FDO, {}, {"prediction_length": 61})
    assert v["kind"] == "forecast" and v["status"]["label"] == "Succeeded"
    assert v["benchmark"]["title"] == "Benchmark 3" and v["inputs"][0]["version_short"] == "4e98308a"
    assert v["duration"] == "25 s" and v["started"] == "17 Oct 2026, 22:23 UTC"
    assert v["glance"] == [{"icon": "fa-arrows-left-right", "label": "Forecast length", "value": "61"}]
    assert [o["file"] for o in v["outputs"]] == ["run.log"]


def test_an_older_run_without_input_files_shows_the_entries_it_read():
    v = view(run({"status": "failed"}), header(sources=[{"qid": "Q5", "title": "Data", "version": None}]), None, {}, {})
    assert v["inputs"] == [{"qid": "Q5", "file": "", "version": "", "version_short": "", "title": "Data", "benchmark": False}]
    assert v["benchmark"] is None and v["status"]["label"] == "Failed" and v["duration"] == ""


def test_a_simulation_lists_its_parameters_with_units_and_the_defaults_it_ran_with():
    v = view(run({"status": "success"}, ["output/states.parquet", "input/config.json"]), header(), FDO, CARD,
             {"population": 10000, "extra": "x"})
    assert v["kind"] == "simulation" and v["glance"][0]["value"] == "10,000 persons"
    assert [(p["name"], p["value"], p["default"]) for p in v["parameters"]] == [
        ("population", "10,000 persons", False), ("seed", "7", True), ("extra", "x", False)]
    assert v["outputs"][0]["file"] == "states.parquet"
    assert [r["label"] for r in v["technical"]] == ["Container", "Started", "Ended", "Recorded files"]


def test_the_overview_replaces_the_header_description_and_escapes_the_sql():
    h = header(sources=[{"qid": "Q456", "title": "<b>source</b>", "version": "b" * 64}], sql=["SELECT '<i>'"])
    html = render_page(run_header=h)
    assert "epi-run" in html and "Run at a glance" in html and "Run of model" not in html
    assert "&lt;b&gt;source&lt;/b&gt;" in html and "&lt;i&gt;" in html and "<b>source</b>" not in html
    assert html.index("Run at a glance") < html.index("epi-forecast-status")


def test_a_value_other_than_the_default_is_marked_changed_and_outputs_link_their_resource_and_file():
    pkg = run({"status": "success"}, ["output/states.parquet", "input/config.json", "output/run.log"])
    for n, r in enumerate(pkg["resources"]):
        r["id"] = f"r{n}"
    v = view(pkg, header(), FDO, CARD, {"population": 10000, "seed": 7}, COMMIT)
    assert [(p["name"], p["changed"]) for p in v["parameters"]] == [("population", False), ("seed", False)]
    v = view(pkg, header(), FDO, CARD, {"population": 10000, "seed": 9}, COMMIT)
    assert [(p["name"], p["changed"], p["model_default"]) for p in v["parameters"]] == [
        ("population", False, ""), ("seed", True, "7")]
    assert v["config_url"] == f"https://doip.example/doip/retrieve/Q1/input/config.json?version={COMMIT}"
    states, log = v["outputs"]
    assert (states["resource_id"], states["url"], states["open"]) == (
        "r0", "https://doip.example/doip/retrieve/Q1/output/states.parquet", False)
    assert log["file"] == "run.log" and log["resource_id"] == "r2"


def _render_run(config):
    import test_forecast_template as tft

    pkg = {"name": "q1", "type": "dataset", "state": "active", "notes": "", "groups": [],
           "extras": [{"key": "dataset_type", "value": "model-run"}, {"key": "status", "value": "success"}],
           "resources": [{"id": "r1", "url": "https://doip.example/doip/retrieve/Q1/output/states.parquet"}]}
    original = tft.run_overview.view
    tft.run_overview.view = lambda pkg, h, fdo, extras, cfg, commit=None: original(pkg, h, FDO, CARD, config)
    try:
        return render_page(package=pkg, run_header=header())
    finally:
        tft.run_overview.view = original


def test_the_run_shows_the_values_it_set_and_all_on_request():
    html = _render_run({"population": 5})
    params = html.split('class="epi-pl-wrap"', 1)[1].split("</section>", 1)[0]
    assert ">Set by this run (1)</button>" in params and ">All (2)</button>" in params
    assert "<details data-epi-default hidden>" in params and params.count("<details") == 2
    assert "epi-pl-chg" not in params
    html = _render_run({"population": 5, "seed": 9})
    params = html.split('class="epi-pl-wrap"', 1)[1].split("</section>", 1)[0]
    assert "data-epi-pl" not in params  # every parameter was set: no toggle
    assert '<code>seed</code></span>' in params and '<span class="epi-pl-chg">changed</span>' in params
    assert '<span class="epi-pl-chg">changed</span><span class="epi-pl-def">(default: 7)</span>' in params
    assert "1 differs from the model&#39;s default" in params
    files = html.split("Output files", 1)[1]
    assert '<span class="epi-fl-name">states.parquet</span>' in files
    assert ">Preview</a>" in files and 'href="https://doip.example/doip/retrieve/Q1/output/states.parquet"' in files
    assert html.index(">Parameters</h2>") < html.index(">Data</h2>")


def _render_with_status(status, files):
    pkg = {"name": "q1", "type": "dataset", "state": "active", "notes": "", "groups": [],
           "extras": [{"key": "dataset_type", "value": "model-run"}, {"key": "status", "value": status}],
           "resources": [{"id": f"r{n}", "url": f"https://doip.example/doip/retrieve/Q1/{f}"}
                         for n, f in enumerate(files)]}
    return render_page(package=pkg, run_header=header())


def test_a_failed_run_links_its_log_from_the_summary_and_shows_no_forecast():
    html = _render_with_status("failed", ["output/run.log"])
    summary = html[html.index("The run stopped with an error."):]
    assert "epi-run-log" in summary[:400] and "run.log" in summary[:400]
    assert "epi-run-log-line" in summary[:400]
    assert "Run of the model" not in html
    assert "epi-run-results" not in html and "epi-forecast-status" not in html


def test_a_failed_run_without_a_log_does_not_mention_one():
    html = _render_with_status("failed", ["input/config.json"])
    assert "The run stopped with an error." in html
    assert "run.log" not in html and "epi-run-log" not in html


def test_a_successful_run_keeps_its_forecast_and_has_no_log_link_in_the_summary():
    html = _render_with_status("success", ["output/run.log"])
    assert "epi-run-results" in html and "epi-forecast-status" in html and "epi-run-log" not in html
    assert "Run of the model" in html
