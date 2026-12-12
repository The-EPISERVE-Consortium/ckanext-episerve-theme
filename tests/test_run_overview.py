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
