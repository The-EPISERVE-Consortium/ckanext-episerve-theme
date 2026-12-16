"""The shared entry header: what the first row shows for each type, and the rendered page header."""

import json

import pytest

from ckanext.episerve_theme.entry_head import head
from test_forecast_template import render_page


def package(group, dataset_type=None, **extras):
    """A catalog entry in one type group with the given extras."""
    if dataset_type:
        extras["dataset_type"] = dataset_type
    return {"id": "id", "name": "q1", "type": "dataset", "state": "active", "notes": "", "resources": [],
            "metadata_created": "2026-10-17T22:24:37.123456",
            "groups": [{"name": group}] if group else [],
            "extras": [{"key": k, "value": v} for k, v in extras.items()]}


@pytest.mark.parametrize("pkg,expected", [
    (package("type-raw-data", additional_type="surveillance", modified="2026-12-10T08:00:00Z"),
     ("dataset", "Surveillance", None, "10 Dec 2026", "Updated")),
    (package("type-model", model_task=json.dumps({"type": "forecast"}), docker_image_created="2026-12-08T12:56:36Z",
             modified="2026-01-01T00:00:00Z"),
     ("model", "Forecast", None, "8 Dec 2026", "Updated")),
    (package("type-model", model_task=json.dumps({"type": "simulation"})), ("model", "Simulation", None, "", "")),
    (package("type-model-run", status="success"), ("model-run", "", "Succeeded", "17 Oct 2026", "Updated")),
    (package("type-model-run", status="failed"), ("model-run", "", "Failed", "17 Oct 2026", "Updated")),
    (package("type-benchmark-data", additional_type="benchmarks", modified="2026-10-17T22:00:00Z"),
     ("benchmark", "", None, "17 Oct 2026", "Updated")),
    (package("type-pathogen-card", card_status="draft", card_version="0.3.0", modified="2026-12-08T09:00:00Z"),
     ("pathogen-card", "", None, "8 Dec 2026", "Updated")),
    (package("type-scenario-card", card_status="released", modified="2026-12-09T09:00:00Z"),
     ("scenario-card", "", None, "9 Dec 2026", "Updated")),
    (package("type-publication", publication_type="chapter", year="2022", venue="Journal", modified="2026-12-09"),
     ("publication", "Book chapter", None, "2022", "")),
])
def test_the_first_row_of_each_type(pkg, expected):
    got = head(pkg, "Title")
    assert (got["kind"], got["subtype"], got["status"]["label"] if got["status"] else None, got["date"],
            got["date_prefix"]) == expected


def test_the_type_comes_from_dataset_type_without_a_group():
    assert head(package(None, "pathogen-card"), "x")["kind"] == "pathogen-card"
    assert head(package(None), "x")["kind"] == "dataset"
    assert head(package("type-model", "raw-data"), "x")["kind"] == "model"                      # the group wins


def test_unreadable_values_are_left_out():
    got = head(package("type-model", model_task="{not json", docker_image_created="soon"), "x")
    assert got["subtype"] == "" and got["date"] == "" and got["date_prefix"] == ""
    assert head(package("type-model-run", status="running"), "x")["status"] is None


def test_the_title_loses_what_the_pills_say():
    card = package("type-scenario-card", card_status="draft")
    assert head(card, "Scenario card: Germany, Omicron [draft]")["title"] == "Germany, Omicron"
    assert head(package("type-pathogen-card"), "Pathogen card:  Influenza   A")["title"] == "Influenza A"
    assert head(package("type-pathogen-card", card_status="released"), "Measles [draft]")["title"] == "Measles [draft]"


def test_the_page_header():
    pkg = package("type-raw-data", additional_type="wastewater", modified="2026-12-10T08:00:00Z")
    html = render_page(package=pkg)
    assert '<header class="epi-entry-head epi-entry-dataset epi-entry-has-graphic"' in html
    assert 'src="/static/episerve_theme/icons/dataset.png"' in html
    assert '<i class="fa fa-database" aria-hidden="true"></i> Dataset</span>' in html
    assert 'epi-entry-subtype">Wastewater</span>' in html and 'epi-entry-date">Updated 10 Dec 2026</span>' in html
    assert html.index("epi-entry-row") < html.index("epi-entry-title") < html.index("</header>") < html.index("epi-ds-tabs")
    assert "epi-entry-manage" not in html and "epi-ds-header" not in html


def test_manage_only_for_editors():
    html = render_page(package=package("type-raw-data"), can_edit=True)
    assert '<a class="btn btn-sm epi-entry-manage" href="/dataset/q1">' in html
    assert "mb-2 text-end" not in html


def test_a_run_header_keeps_its_title_and_sources():
    header = {"title": "Chronos run · 17 Oct 2026", "model": "m", "model_qid": "", "model_version": "",
              "sources": [], "sql": [], "notes": ""}
    html = render_page(package=package("type-model-run", status="success"), run_header=header)
    assert "Chronos run · 17 Oct 2026" in html and 'epi-entry-status-ok">Succeeded</span>' in html
    assert html.index("epi-entry-title") < html.index("Run of the model")


@pytest.mark.parametrize("group, json_path, guide, schema", [
    ("type-raw-data", "", "datasets", "fdo"),
    ("type-model", "/model-card.json", "models", "model_card"),
    ("type-model-run", "", "model-runs", "fdo"),
    ("type-benchmark-data", "/benchmark-definition.json", "benchmarks", "benchmark_definition"),
    ("type-pathogen-card", "/pathogen-card.json", "pathogen-cards", "pathogen_card"),
    ("type-scenario-card", "/scenario-card.json", "scenario-cards", "scenario_card"),
    ("type-publication", "", "publications", "fdo"),
])
def test_every_type_links_its_json_its_schema_and_its_guide_page(group, json_path, guide, schema):
    """The card file of a card type or a benchmark's definition, otherwise the FDO record; the schema of that JSON; the guide page of the type."""
    h = head(package(group), "T", "https://doip.example/")
    assert h["json_url"] == "https://doip.example/doip/retrieve/Q1" + json_path
    assert h["schema_url"] == ("https://raw.githubusercontent.com/The-EPISERVE-Consortium/episerve_specs/main/"
                               f"src/episerve_specs/specs/{schema}/v1.schema.json")
    assert h["howto_url"] == f"https://episerve.zib.de/guides/{guide}/"
    assert h["howto_title"].startswith("How to read")


def test_no_json_link_without_a_qid():
    pkg = dict(package("type-raw-data"), name="berlin-weather")
    assert head(pkg, "T")["json_url"] == ""


def test_json_schema_and_guide_are_in_the_last_row_of_the_header():
    html = render_page(package=package("type-model", modified="2026-12-10T08:00:00Z"))
    top = html.split('class="epi-entry-row"', 1)[1].split("</div>", 1)[0]
    assert "epi-entry-date" in top and ">JSON</a>" not in top and "Page guide" not in top
    head_html = html.split('<header class="epi-entry-head', 1)[1].split("</header>", 1)[0]
    actions = head_html.split('class="epi-entry-actions"', 1)[1]
    assert head_html.index("epi-entry-title") < head_html.index("epi-entry-actions")
    assert actions.index("epi-entry-nav") < actions.index(">JSON</a>") < actions.index(">Schema</a>") < actions.index("> Page guide</a>")
    assert 'href="https://doip.episerve.zib.de/doip/retrieve/Q1/model-card.json"' in actions
    assert 'href="https://episerve.zib.de/guides/models/" target="_blank"' in actions


@pytest.mark.parametrize("groups,noun", [
    (None, "dataset"), ([], "dataset"), (["something-else"], "dataset"),
    (["type-raw-data"], "dataset"), (["type-model"], "model"), (["type-model-run"], "model run"),
    (["type-benchmark-data"], "benchmark"), (["type-pathogen-card"], "pathogen card"),
    (["type-scenario-card"], "scenario card"), (["type-publication"], "publication"),
    (["type-model", "type-benchmark-data"], "dataset"),
])
def test_a_search_names_what_it_finds(groups, noun):
    from ckanext.episerve_theme.entry_head import result_noun
    assert result_noun(groups) == noun


@pytest.mark.parametrize("items, count, noun", [
    ([{"name": "type-model-run", "count": 34}], 34, "model run"),
    ([{"name": "type-model-run", "count": 34}, {"name": "some-topic", "count": 3}], 34, "model run"),
    ([{"name": "type-model-run", "count": 34}, {"name": "type-model", "count": 1}], 35, "dataset"),
    ([{"name": "type-model-run", "count": 30}], 34, "dataset"),
    ([], 0, "dataset"),
])
def test_a_search_without_a_type_filter_names_what_all_its_results_are(items, count, noun):
    from ckanext.episerve_theme.entry_head import result_noun
    assert result_noun(None, {"groups": {"items": items}}, count) == noun
