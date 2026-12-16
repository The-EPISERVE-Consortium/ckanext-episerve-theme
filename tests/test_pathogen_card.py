"""The "Pathogen card" tab: the view of a card, its route and its templates."""

import json
from importlib import resources
from io import BytesIO
from types import SimpleNamespace
import urllib.error

import jinja2
import pytest

from ckanext.episerve_theme import labels, lineage, pathogen_card as pc
from test_forecast_proxy import proxy  # noqa: F401  (fixture: the plugin with CKAN and Flask stubs)
from test_forecast_template import TEMPLATES, render_page

QID = "Q1796144224645"
COMMIT = "a" * 64
CARD = json.loads(resources.files("episerve_specs.specs.pathogen_card").joinpath(
    "examples/invented-pathogen.json").read_text(encoding="utf-8"))


def answer(card=CARD, **changes):
    """What GET /pathogen-cards/{qid} of the API returns."""
    return {"qid": QID, "status": "published", "version": COMMIT, "card": card, "valid": True, "issues": [], **changes}


def package(**extra):
    extras = {"dataset_type": "pathogen-card", "qid": QID, **extra}
    return {"id": "id", "name": QID.lower(), "type": "dataset", "state": "active", "notes": "", "resources": [],
            "groups": [{"name": "type-pathogen-card"}], "extras": [{"key": k, "value": v} for k, v in extras.items()]}


# ── which entries ─────────────────────────────────────────────────────────────

def test_pathogen_card_entries_are_recognised():
    assert pc.qid_for(package()) == QID
    assert pc.qid_for({**package(), "extras": []}) == QID                      # by its group
    assert pc.qid_for({**package(), "groups": []}) == QID                      # by its entry type
    assert pc.qid_for({"name": "q1", "groups": [{"name": "type-model"}], "extras": []}) is None
    assert pc.qid_for({**package(), "name": "not-a-qid"}) is None


def test_cards_have_no_lineage_tab():
    assert lineage.qid_for(package()) is None


# ── view ──────────────────────────────────────────────────────────────────────

def test_view_identity_and_status():
    view = pc.view(answer())
    assert view["status"] == "published" and view["version"] == COMMIT and view["card_version"] == "0.1.0"
    assert view["valid"] is True
    identity = dict((label, value) for label, value, url in view["identity"])
    assert identity["Species"] == "Examplevirus fictus (invented)"
    assert identity["Diseases"] == "Example fever (invented)"
    assert identity["Subtypes"] == "Subtype A"
    taxon = next(row for row in view["identity"] if row[0] == "NCBI Taxonomy ID")
    assert taxon[2] == "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id=0"


def test_view_overview_counts_usable_and_checked_records():
    rows = {row["parameter"]: row for row in pc.view(answer())["parameters"]}
    # the evidence of a row: its records in use (the excluded serial interval record is not)
    assert [r["number"] for r in rows["Incubation period"].pop("evidence")] == [1]
    assert rows["Serial interval"].pop("evidence") == []
    assert rows["Incubation period"] == {
        "key": "incubation_period", "category": "other", "parameter": "Incubation period", "subtype": "Subtype A", "subtype_id": "a",
        "records": 1, "checked": 1, "excluded": 0, "ranges": ["median 2.7 days"], "definition": pc.DEFINITIONS["incubation_period"]}
    assert rows["Serial interval"] == {
        "key": "serial_interval", "category": "other", "parameter": "Serial interval", "subtype": "", "subtype_id": "",
        "records": 0, "checked": 0, "excluded": 1, "ranges": [], "definition": pc.DEFINITIONS["serial_interval"]}


def test_view_records_are_readable():
    first, second, third = pc.view(answer())["records"]
    assert first["parameter"] == "Incubation period" and first["subtype"] == "Subtype A"
    assert first["estimate"] == ["median 2.7 days (95% CI 2.0–3.5)", "quantiles: 5% 0.9, 95% 5.1"]
    assert first["distribution"] == "Weibull (shape 2.36, scale 3.18)" and first["derivation"] == "reported"
    assert first["context"] == ["Example region", "2020-01-01 to 2020-03-31", "n = 100"]
    assert first["source"] == {"label": "Invented study (2020)", "url": "https://doi.org/10.0000/invented.1"}
    assert first["checked"] is True and first["excluded"] == ""
    assert second["parameter"] == "Reproduction number (basic)"
    assert second["estimate"] == ["mean 1.8 (95% CrI 1.5–2.2)"]
    assert second["source"] == {"label": "https://example.org/invented-report", "url": "https://example.org/invented-report"}
    assert third["checked"] is False and third["excluded"].startswith("Invented case")


def test_source_links_to_the_publication_in_the_catalog():
    packages = [{"name": "q2858838746414", "extras": [{"key": "doi", "value": "https://doi.org/10.0000/INVENTED.1"}]},
                {"name": "q1", "extras": []}, {"extras": [{"key": "doi", "value": "10.0000/other"}]}, "not a package"]
    pages = pc.publication_pages(packages, lambda name: f"/dataset/{name}")
    assert pages == {"10.0000/invented.1": "/dataset/q2858838746414"}
    first, second, _ = pc.view(answer(), pages)["records"]
    assert first["source"] == {"label": "Invented study (2020)", "url": "/dataset/q2858838746414", "internal": True}
    assert second["source"]["url"] == "https://example.org/invented-report" and "internal" not in second["source"]
    assert pc.publication_pages(None, str) == {}


@pytest.mark.parametrize("source,url", [
    ({"url": "javascript:alert(1)"}, None), ({"doi": "10.1/a b?<x>"}, "https://doi.org/10.1/a%20b%3F%3Cx%3E"),
])
def test_source_links_are_safe(source, url):
    card = {**CARD, "records": [{**CARD["records"][0], "source": source}]}
    assert pc.view(answer(card))["records"][0]["source"]["url"] == url


@pytest.mark.parametrize("card", [
    {}, {"records": None, "pathogen": [], "card": 1}, {"records": [1, {}, {"parameter": ["x"], "summary": [], "source": 3,
     "distribution": {"family": [], "parameters": 2}, "context": "x", "subtype": {}}], "subtypes": [1], "diseases": "x"},
    {"records": [{"summary": {"quantiles": [1], "uncertainty": [1, {"limits": 2}], "range": 4},
                  "distribution": {"family": "lnorm", "parameters": {"meanlog": "a"}}}]},
])
def test_a_malformed_card_is_still_shown(card):
    view = pc.view(answer(card, valid=False, issues=[1, {"severity": "error", "path": "p", "message": "m"}]))
    assert view["errors"] == [{"path": "p", "message": "m"}]
    render_body(view)


@pytest.mark.parametrize("body", [None, [], {"card": 1}, {}])
def test_an_unusable_answer_gives_no_view(body):
    assert pc.view(body) is None


# ── templates ─────────────────────────────────────────────────────────────────

def render_body(view, notes=""):
    from types import SimpleNamespace

    from markupsafe import Markup

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    h = SimpleNamespace(render_markdown=lambda text: Markup("<p>") + text + Markup("</p>"))
    return env.get_template("package/snippets/pathogen_card_body.html").render(
        view=view, api_url="https://api.example/pathogen-cards/" + QID, _=lambda text: text, h=h, notes=notes)


def test_body_shows_records_status_and_links():
    html = render_body(pc.view(answer()))
    assert "Published" in html and "Draft" not in html
    assert 'href="https://doi.org/10.0000/invented.1"' in html
    assert "Excluded" in html and "Invented case" in html and "https://api.example/pathogen-cards/" + QID in html


def test_body_opens_a_catalog_publication_in_the_same_tab():
    html = render_body(pc.view(answer(), {"10.0000/invented.1": "/dataset/q2858838746414"}))
    assert '<a href="/dataset/q2858838746414">Invented study (2020)</a>' in html
    assert 'href="https://doi.org/10.0000/invented.1"' not in html


def test_a_draft_is_clearly_labelled_and_text_is_escaped():
    card = json.loads(json.dumps(CARD))
    card["records"][0]["source"]["title"] = "<script>alert(1)</script>"
    html = render_body(pc.view(answer(card, status="draft")))
    assert "Draft" in html and "not a published version" in html
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_the_page_opens_the_card_tab():
    html = render_page(package=package(), card_qid=QID)
    assert 'id="tab-pathogen-card"' in html and "Pathogen card" in html
    assert "epi-ds-tab active\" type=\"button\" onclick=\"epiTab(this,'tab-pathogen-card')" in html
    assert '<div class="epi-pane" id="tab-resources" style="display:none">' in html
    assert "epi-model-page" in html


def test_other_pages_have_no_card_tab():
    assert "tab-pathogen-card" not in render_page("raw-data")


def test_restricted_cards_are_hidden_from_anonymous_visitors():
    html = render_page(package=package(access="restricted"), card_qid=QID)
    assert "tab-pathogen-card" not in html


# ── route ─────────────────────────────────────────────────────────────────────

def serve(monkeypatch, proxy, result=None, error=None, query=None, found=True):
    module, state = proxy
    state["package"] = package()
    state["query"].update(query or {})
    asked = []

    def urlopen(url, timeout=None):
        asked.append(url)
        if error:
            raise error
        return BytesIO(json.dumps(result if result is not None else answer()).encode())

    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(module.toolkit, "render", lambda template, extra_vars: f"{template}:{extra_vars['view']['status']}",
                        raising=False)
    if not found:
        def missing(name):
            def show(context, arguments):
                raise module.toolkit.NotAuthorized()
            return show
        monkeypatch.setattr(module.toolkit, "get_action", missing)
    return module.pathogen_card_view(QID.lower()), asked


def test_route_renders_the_card_of_the_version_shown(monkeypatch, proxy):
    response, asked = serve(monkeypatch, proxy, query={"version": COMMIT})
    assert response.status_code == 200
    assert response.body == "package/snippets/pathogen_card_body.html:published"
    assert asked[0].endswith(f"/pathogen-cards/{QID}?version={COMMIT}")


@pytest.mark.parametrize("kwargs,status", [
    ({"found": False}, 404), ({"query": {"version": "main"}}, 400),
    ({"error": urllib.error.HTTPError("u", 404, "no", {}, None)}, 404),
    ({"error": urllib.error.HTTPError("u", 500, "no", {}, None)}, 502),
    ({"error": OSError("down")}, 502), ({"result": []}, 502),
])
def test_route_errors(monkeypatch, proxy, kwargs, status):
    response, _ = serve(monkeypatch, proxy, **kwargs)
    assert response.status_code == status


def test_route_refuses_other_entries(monkeypatch, proxy):
    module, state = proxy
    state["package"] = {"groups": [{"name": "type-model"}], "name": QID.lower()}
    assert module.pathogen_card_view(QID.lower()).status_code == 404
    assert module.pathogen_card_view("../x").status_code == 400


# ── labels ────────────────────────────────────────────────────────────────────

def test_extras_have_readable_names_and_technical_ones_are_hidden():
    assert labels.label("card_status", "pathogen-card") == "Card status"
    assert labels.label("ncbi_taxon", "pathogen-card") == "NCBI Taxonomy ID"
    assert labels.label("modified", "pathogen-card") == "Last changed"
    assert labels.value("dataset_type", "pathogen-card") == "Pathogen card"
    assert {"card_checksum", "fdo_checksum", "pathogen_card_valid", "pathogen_card_validation"} <= pc.HIDDEN_EXTRAS


# ── excluded records ──────────────────────────────────────────────────────────

def parts(html):
    """The evidence shown by default and the collapsed region with the excluded records."""
    start = html.find('<details class="epi-excluded">')
    if start < 0:
        return html, ""
    end = html.index("</table>", start)
    end = html.index("</details>", end) + len("</details>")
    return html[:start] + html[end:], html[start:end]


def test_excluded_records_are_only_in_the_collapsed_region():
    shown, collapsed = parts(render_body(pc.view(answer())))
    assert "Invented case" in collapsed and "Invented case" not in shown
    assert "10.0000/invented.2" in collapsed and "10.0000/invented.2" not in shown
    assert "10.0000/invented.1" in shown and "10.0000/invented.1" not in collapsed
    assert "<summary>Show records not in use (1)</summary>" in collapsed
    assert "<details class=\"epi-excluded\" open" not in collapsed


def test_there_is_no_region_without_excluded_records():
    card = {**CARD, "records": CARD["records"][:2]}
    html = render_body(pc.view(answer(card)))
    assert "epi-excluded" not in html and "not in use" not in html


def test_a_card_with_only_excluded_records_says_so():
    card = {**CARD, "records": [CARD["records"][2]]}
    shown, collapsed = parts(render_body(pc.view(answer(card, status="draft"))))
    assert "No usable records." in shown and "<thead><tr><th>Parameter</th><th>Estimate</th>" not in shown
    assert "Invented case" in collapsed


# ── values per parameter ──────────────────────────────────────────────────────

def values_card(*records, subtypes=("a", "b")):
    base = {"parameter": "incubation_period", "unit": "days", "review": "checked"}
    return {**CARD, "subtypes": [{"id": s, "name": s.upper()} for s in subtypes],
            "records": [{**base, "id": f"ev-{i}", **r} for i, r in enumerate(records)]}


def overview_values(card):
    return pc.view(answer(card))["parameters"][0]["ranges"]


def overview_rows(card):
    return [(r["parameter"], r["subtype_id"], r["records"], r["ranges"]) for r in pc.view(answer(card))["parameters"]]


def test_values_show_the_range_of_the_means_of_usable_records():
    card = values_card({"summary": {"mean": 1.9}}, {"summary": {"mean": 1.4}}, {"summary": {"mean": 1.6}})
    assert overview_values(card) == ["mean 1.4–1.9 days"]


def test_the_record_count_of_a_value_is_shown_only_when_it_differs_from_the_usable_records():
    card = values_card({"summary": {"mean": 1.9}}, {"summary": {"mean": 1.4}}, {"distribution": {"family": "gamma"}})
    assert overview_values(card) == ["mean 1.4–1.9 days (2 records)"]


def test_a_single_record_gives_a_single_value():
    assert overview_values(values_card({"summary": {"mean": 1.9}})) == ["mean 1.9 days"]


def test_means_and_medians_are_not_mixed():
    card = values_card({"summary": {"mean": 1.9}}, {"summary": {"median": 1.5}}, {"summary": {"median": 2.5}})
    assert overview_values(card) == ["mean 1.9 days (1 record)", "median 1.5–2.5 days (2 records)"]


def test_each_subtype_has_its_own_row_in_declared_order():
    card = values_card({"subtype": "b", "summary": {"mean": 3}}, {"subtype": "a", "summary": {"mean": 1.9}},
                       {"subtype": "a", "summary": {"mean": 1.4}}, {"parameter": "generation_time", "summary": {"mean": 2}})
    assert overview_rows(card) == [
        ("Incubation period", "a", 2, ["mean 1.4–1.9 days"]),
        ("Incubation period", "b", 1, ["mean 3 days"]),
        ("Generation time", "", 1, ["mean 2 days"])]


def test_a_subtype_with_only_excluded_records_still_has_a_row():
    card = values_card({"subtype": "a", "summary": {"mean": 1}}, {"subtype": "b", "excluded_reason": "x"})
    assert overview_rows(card) == [("Incubation period", "a", 1, ["mean 1 days"]),
                                   ("Incubation period", "b", 0, [])]


def test_excluded_and_value_less_records_are_left_out():
    card = values_card({"summary": {"mean": 9}, "excluded_reason": "x"}, {"distribution": {"family": "gamma"}},
                       {"summary": {"mean": 2}})
    assert overview_values(card) == ["mean 2 days (1 record)"]


def test_percent_and_dimensionless_units():
    card = values_card({"parameter": "case_fatality_risk", "unit": "%", "summary": {"mean": 1.5}},
                       {"parameter": "case_fatality_risk", "unit": "%", "summary": {"mean": 2.5}})
    assert overview_values(card) == ["mean 1.5–2.5%"]


def test_malformed_values_do_not_break_the_overview():
    card = values_card({"summary": {"mean": "x"}}, {"summary": {"mean": True}}, {"summary": "x"})
    assert overview_values(card) == []


def test_overview_rows_follow_the_subtype_filter():
    card = values_card({"subtype": "a", "summary": {"mean": 1}}, {"subtype": "b", "summary": {"mean": 2}})
    html = render_body(pc.view(answer(card)))
    assert "<th class=\"epi-col-subtype\">Subtype</th>" in html
    # per subtype: the parameter row, the row holding its evidence, and the evidence record
    assert html.count('data-subtype="a"') == 3 and html.count('data-subtype="b"') == 3
    one = render_body(pc.view(answer(values_card({"subtype": "a", "summary": {"mean": 1}}))))
    assert "epi-col-subtype" not in one

def test_body_shows_the_values_of_each_parameter():
    html = render_body(pc.view(answer(values_card({"summary": {"mean": 1.9}}, {"summary": {"mean": 1.4}}))))
    assert "mean 1.4–1.9 days" in html and "records)" not in html and '<th class="epi-col-values">Values</th>' in html


# ── parameter definitions ─────────────────────────────────────────────────────

def test_every_parameter_of_the_spec_has_a_definition():
    schema = json.loads(resources.files("episerve_specs.specs.pathogen_card").joinpath("v1.schema.json").read_text())
    found = []
    def walk(o):
        if isinstance(o, dict):
            if "onset_to_death" in o.get("enum", []):
                found.extend(o["enum"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(schema)
    assert found and set(found) == set(pc.DEFINITIONS)


def test_parameter_names_explain_the_parameter_on_hover():
    html = render_body(pc.view(answer(values_card({"summary": {"mean": 1}}, {"parameter": "unknown_thing"}))))
    title = f'<span class="epi-card-term" title="{pc.DEFINITIONS["incubation_period"]}">Incubation period</span>'
    assert html.count(title) == 1  # the evidence of a row names its parameter in the heading of the box
    assert "<td>Unknown thing</td>" in html

# ── row numbers and links from the overview ───────────────────────────────────

def test_usable_records_are_numbered_first_and_each_parameter_holds_its_evidence():
    card = values_card({"summary": {"mean": 1}, "excluded_reason": "x"}, {"summary": {"mean": 2}},
                       {"parameter": "generation_time", "summary": {"mean": 3}}, {"summary": {"mean": 4}})
    view = pc.view(answer(card))
    # without categories from the API: the parameters in the order they first appear
    assert [(r["id"], r["number"]) for r in view["records"]] == [("ev-0", 4), ("ev-1", 1), ("ev-2", 3), ("ev-3", 2)]
    evidence = {r["parameter"]: [e["number"] for e in r["evidence"]] for r in view["parameters"]}
    assert evidence == {"Incubation period": [1, 2], "Generation time": [3]}

def test_body_puts_the_numbered_evidence_under_its_parameter_row():
    card = values_card({"summary": {"mean": 1}}, {"summary": {"mean": 2}}, {"summary": {"mean": 3}, "excluded_reason": "x"})
    html = render_body(pc.view(answer(card)))
    shown, collapsed = parts(html)
    assert '<th class="epi-col-id">ID</th>' in shown and '<td class="epi-col-id">ev-0</td>' in shown
    assert 'id="epi-ev-1"' in shown and 'id="epi-ev-2"' in shown and 'id="epi-ev-3"' in collapsed
    row = shown.index('class="epi-param-row epi-param-open"')
    box = shown.index('class="epi-evidence-row"')
    assert row < box < shown.index('id="epi-ev-1"') < shown.index('id="epi-ev-2"')
    assert 'aria-controls="epi-par-other-1-ev"' in shown and 'id="epi-par-other-1-ev"' in shown
    assert '<span class="epi-ev-text">2/2 checked</span><span class="epi-ev-unused">1 not in use</span>' in shown
    assert 'style="width: 100.0%"' in shown and "Supporting evidence &mdash; Incubation period" in shown


def test_a_record_can_be_linked_by_its_id():
    card = values_card({"summary": {"mean": 1}}, {"summary": {"mean": 3}, "excluded_reason": "x"})
    shown, collapsed = parts(render_body(pc.view(answer(card))))
    assert 'id="epi-ev-1" data-record="ev-0"' in shown and 'id="epi-ev-2" data-record="ev-1"' in collapsed
    # the page opens the rows that hold the record named in the URL (#ev-0126) once the card is loaded
    html = render_page(package=package(), card_qid=QID)
    assert "tr[data-record=" in html and "reveal();" in html and "'hashchange', reveal" in html

def test_a_parameter_without_evidence_in_use_has_no_box_to_open():
    card = values_card({"summary": {"mean": 3}, "excluded_reason": "x"})
    shown, _ = parts(render_body(pc.view(answer(card))))
    assert '<span class="epi-ev-none">No record in use</span><span class="epi-ev-unused">1 not in use</span>' in shown
    assert "epi-ev-bar" not in shown and "epi-param-toggle" not in shown and "epi-evidence-row" not in shown

# ── subtype filter ────────────────────────────────────────────────────────────

def test_view_lists_the_subtypes_of_the_records_in_declared_order():
    card = values_card({"subtype": "b", "summary": {"mean": 1}}, {"summary": {"mean": 2}},
                       {"subtype": "a", "summary": {"mean": 3}}, {"subtype": "a", "summary": {"mean": 4}})
    view = pc.view(answer(card))
    assert view["subtype_options"] == [
        {"id": "a", "label": "A", "count": 2}, {"id": "b", "label": "B", "count": 1}, {"id": "", "label": "Not specified", "count": 1}]
    assert [r["subtype_id"] for r in view["records"]] == ["b", "", "a", "a"]


def test_the_options_count_excluded_records_too_and_skip_empty_subtypes():
    card = values_card({"subtype": "a", "summary": {"mean": 1}, "excluded_reason": "x"})
    assert pc.view(answer(card))["subtype_options"] == [{"id": "a", "label": "A", "count": 1}]


def test_undeclared_subtypes_are_still_offered():
    card = values_card({"subtype": "zz", "summary": {"mean": 1}}, {"subtype": "a", "summary": {"mean": 2}})
    assert [o["id"] for o in pc.view(answer(card))["subtype_options"]] == ["a", "zz"]


def test_body_offers_a_filter_only_when_there_is_something_to_choose():
    two = values_card({"subtype": "a", "summary": {"mean": 1}}, {"subtype": "b", "summary": {"mean": 2}})
    html = render_body(pc.view(answer(two)))
    assert 'data-pick="" aria-pressed="true">All<span class="epi-st-n">2</span>' in html
    assert 'data-pick="a" aria-pressed="false">A<span class="epi-st-n">1</span>' in html and 'data-pick="__none"' not in html
    assert html.count('data-subtype="a"') == 3 and html.count('data-subtype="b"') == 3  # row, its box, the record
    one = values_card({"subtype": "a", "summary": {"mean": 1}}, {"subtype": "a", "summary": {"mean": 2}})
    assert "epi-st-chip" not in render_body(pc.view(answer(one)))


def test_the_subtype_filter_comes_before_the_table_it_filters():
    two = values_card({"subtype": "a", "summary": {"mean": 1}}, {"subtype": "b", "summary": {"mean": 2}})
    html = render_body(pc.view(answer(two)))
    assert html.index(">Parameters</h3>") < html.index("epi-st-chips") < html.index("<table")
    assert html.count("epi-st-chips") == 1

def test_records_without_a_subtype_can_be_chosen():
    card = values_card({"subtype": "a", "summary": {"mean": 1}}, {"summary": {"mean": 2}})
    html = render_body(pc.view(answer(card)))
    assert 'data-pick="__none" aria-pressed="false">Not specified<span class="epi-st-n">1</span>' in html and 'data-subtype=""' in html


def test_the_filter_script_is_on_the_page_not_in_the_loaded_body():
    html = render_page(package=package(), card_qid=QID)
    assert "epi-st-chip" in html and "<script>" not in render_body(pc.view(answer()))


# ── sorting by column ─────────────────────────────────────────────────────────

def test_the_sort_script_is_on_the_page_and_sorts_by_the_cell_text():
    html = render_page(package=package(), card_qid=QID)
    assert "epi-sortable" in html and "aria-sort" in html and "Intl.Collator" in html and "textContent" in html


def test_only_column_headings_sort_not_the_row_labels_of_the_identity_table():
    html = render_page(package=package(), card_qid=QID)
    assert "closest('thead th')" in html and "t.tHead" in html


def test_the_evidence_of_a_row_names_its_subtype_once():
    two = values_card({"subtype": "a", "summary": {"mean": 1}}, {"summary": {"mean": 2}})
    html = render_body(pc.view(answer(two)))
    assert "Supporting evidence &mdash; Incubation period (A)" in html
    assert "Supporting evidence &mdash; Incubation period (Not specified)" in html
    assert '<th class="epi-col-id">ID</th><th>Estimate</th>' in html  # no parameter or subtype column inside
    one = render_body(pc.view(answer(values_card({"subtype": "a", "summary": {"mean": 1}}))))
    assert "Supporting evidence &mdash; Incubation period</div>" in one


def test_the_records_not_in_use_name_their_parameter_and_subtype():
    card = values_card({"subtype": "a", "summary": {"mean": 1}}, {"subtype": "b", "summary": {"mean": 2}, "excluded_reason": "x"})
    _, collapsed = parts(render_body(pc.view(answer(card))))
    assert '<th>Parameter</th><th class="epi-col-subtype">Subtype</th><th>Estimate</th>' in collapsed
    assert '<td class="epi-col-subtype">B</td>' in collapsed

def test_the_subtype_columns_are_marked_so_that_they_can_be_narrow():
    two = values_card({"subtype": "a", "summary": {"mean": 1}}, {"subtype": "b", "summary": {"mean": 2}})
    html = render_body(pc.view(answer(two)))
    assert html.count('<th class="epi-col-subtype">Subtype</th>') == 1
    assert html.count('<td class="epi-col-subtype">') == 2  # the parameter rows

def test_records_without_a_subtype_say_not_specified_not_a_dash():
    card = values_card({"subtype": "a", "summary": {"mean": 1}}, {"summary": {"mean": 2}})
    html = render_body(pc.view(answer(card)))
    assert html.count('<td class="epi-col-subtype">Not specified</td>') == 1
    assert '<td class="epi-col-subtype">–</td>' not in html

# ── API access examples ───────────────────────────────────────────────────────

API = "https://api.example"


def test_api_examples_use_values_of_the_card():
    pkg = package(subtypes="h1n1pdm09,a-unspecified", parameters="generation_time,incubation_period", card_status="draft")
    assert pc.api_examples(pkg, API + "/") == {
        "qid": QID, "api": API, "subtype": "h1n1pdm09", "parameter": "generation_time", "draft": True}


def test_api_examples_without_extras_still_work():
    assert pc.api_examples(package(), API) == {"qid": QID, "api": API, "subtype": None, "parameter": None, "draft": False}
    assert pc.api_examples({"name": "q1", "extras": None}, API) is None


def test_api_examples_ignore_blank_entries():
    pkg = package(subtypes=" , h3n2", parameters=",")
    assert pc.api_examples(pkg, API)["subtype"] == "h3n2" and pc.api_examples(pkg, API)["parameter"] is None


def api_tab(html):
    start = html.index('id="tab-api"')
    return html[start:html.index('id="tab-license"')]


def test_the_api_tab_of_a_card_has_examples_for_cards():
    html = render_page(package=package(subtypes="h1n1pdm09,h3n2", parameters="incubation_period", card_status="draft"), card_qid=QID)
    tab = api_tab(html)
    assert f"{API}/pathogen-cards/{QID}" in tab
    assert f"{API}/pathogen-cards/{QID}/evidence?subtype=h1n1pdm09" in tab
    assert "parameter=incubation_period" in tab and "include_excluded=true" in tab
    assert f"{API}/pathogen-cards?status=all" in tab  # a draft is not in the default list
    assert "subtype=none" in tab and "version=" in tab
    assert "episerve pathogen-card evidence " + QID + " --subtype h1n1pdm09" in tab
    assert "get_pathogen_evidence" in tab


def test_the_api_tab_of_a_published_card_lists_the_default_cards():
    tab = api_tab(render_page(package=package(subtypes="a", parameters="b", card_status="published"), card_qid=QID))
    assert f"{API}/pathogen-cards?status=all" not in tab and f"{API}/pathogen-cards\"" in tab


def test_other_pages_have_no_card_examples_in_the_api_tab():
    assert "pathogen-cards" not in api_tab(render_page())


# ── groups of people and new parameters ───────────────────────────────────────

@pytest.mark.parametrize("context,group", [
    ({"age_min": 60, "age_max": 79}, "age 60–79"),
    ({"age_min": 80}, "age 80+"),
    ({"age_max": 4}, "age up to 4"),
    ({"age_min": 0, "age_max": 4.5}, "age 0–4.5"),
    ({"age_min": 80, "sex": "male", "population": "icu"}, "age 80+, male, ICU patients"),
    ({"population": "not_ventilated"}, "not ventilated"),
    ({"age": "adults"}, ""),
    ({"age_min": "60", "sex": 1, "population": ["icu"]}, ""),
])
def test_the_group_of_people_of_a_record(context, group):
    view = pc.view(answer(values_card({"summary": {"mean": 1}, "context": context})))
    assert view["records"][0]["group"] == group
    assert view["has_groups"] is bool(group)


def test_the_group_column_appears_only_when_a_record_has_a_group():
    plain = render_body(pc.view(answer(values_card({"summary": {"mean": 1}}))))
    assert "<th>Group</th>" not in plain
    grouped = render_body(pc.view(answer(values_card(
        {"summary": {"mean": 1}, "context": {"age_min": 80}}, {"summary": {"mean": 2}}))))
    assert "<th>Group</th>" in grouped and "<td>age 80+</td>" in grouped and "<td>All</td>" in grouped


@pytest.mark.parametrize("key,name", [
    ("icu_risk", "ICU risk"), ("hospitalisation_to_icu", "Hospitalisation to ICU"),
    ("icu_length_of_stay", "ICU length of stay"), ("icu_fatality_risk", "ICU fatality risk"),
    ("hospital_length_of_stay", "Hospital length of stay"), ("incubation_period", "Incubation period"),
])
def test_parameter_names(key, name):
    assert pc._name(key) == name


# ── categories ────────────────────────────────────────────────────────────────

CATEGORIES = [
    {"id": "transmission", "label": "Transmission", "parameters": ["reproduction_number", "generation_time", "serial_interval"]},
    {"id": "infection_course", "label": "Course of infection", "parameters": ["incubation_period"]},
    {"id": "severity", "label": "Severity", "parameters": ["case_fatality_risk"]},
]


def test_parameters_and_evidence_are_grouped_by_category_in_the_order_of_the_spec():
    card = values_card({"summary": {"mean": 1}}, {"parameter": "serial_interval", "summary": {"mean": 2}},
                       {"parameter": "generation_time", "summary": {"mean": 3}}, {"parameter": "made_up", "summary": {"mean": 4}})
    view = pc.view(answer(card, categories=CATEGORIES))
    assert [(c["id"], c["label"], [p["key"] for p in c["parameters"]], [r["id"] for r in c["records"]])
            for c in view["categories"]] == [
        ("transmission", "Transmission", ["generation_time", "serial_interval"], ["ev-2", "ev-1"]),
        ("infection_course", "Course of infection", ["incubation_period"], ["ev-0"]),
        ("other", "Other parameters", ["made_up"], ["ev-3"]),
    ]
    assert [r["number"] for c in view["categories"] for r in c["records"]] == [1, 2, 3, 4]


def test_without_categories_there_is_one_section():
    view = pc.view(answer(values_card({"summary": {"mean": 1}})))
    assert [(c["id"], c["label"]) for c in view["categories"]] == [("other", "Parameters")]


def test_body_has_a_heading_and_tables_per_category():
    card = values_card({"summary": {"mean": 1}}, {"parameter": "serial_interval", "summary": {"mean": 2}})
    html = render_body(pc.view(answer(card, categories=CATEGORIES)))
    assert html.count('<h4 class="epi-card-category">Transmission</h4>') == 1
    assert html.count('<h4 class="epi-card-category">Course of infection</h4>') == 1
    assert "Severity" not in html                                                   # no records, no heading
    assert html.index("Transmission") < html.index("Course of infection")


# ── subgroups ─────────────────────────────────────────────────────────────────

def table_card():
    """One table of a source: all cases, three age groups and the ICU patients; and one record of another source."""
    rows = [{}, {"age_min": 0, "age_max": 59}, {"age_min": 60, "age_max": 79}, {"age_min": 80}, {"population": "icu"}]
    records = [{"summary": {"median": 5 + i}, "data_group": "table-5", "context": c} for i, c in enumerate(rows)]
    return values_card({"summary": {"median": 9}}, *records)


def test_rows_of_subgroups_are_folded_under_the_row_of_the_whole_group():
    view = pc.view(answer(table_card()))
    rows = view["categories"][0]["records"]
    assert [(r["id"], r["number"], r["parent"], r["subgroups"]) for r in rows] == [
        ("ev-0", 1, None, 0), ("ev-1", 2, None, 4), ("ev-2", 3, 2, 0), ("ev-3", 4, 2, 0), ("ev-4", 5, 2, 0),
        ("ev-5", 6, 2, 0)]
    assert view["parameters"][0]["records"] == 6          # the overview still counts every record in use


def test_the_head_is_the_widest_group_without_sex_or_clinical_group():
    rows = [{"age_min": 18}, {"age_min": 18, "population": "not_ventilated"}, {"age_min": 18, "age_max": 59},
            {"age_min": 18, "sex": "female"}]
    card = values_card(*[{"summary": {"mean": i}, "data_group": "g", "context": c} for i, c in enumerate(rows)])
    assert [(r["id"], r["parent"]) for r in pc.view(answer(card))["records"]] == [
        ("ev-0", None), ("ev-1", 1), ("ev-2", 1), ("ev-3", 1)]


@pytest.mark.parametrize("rows", [
    [{"age_min": 0, "age_max": 59}, {"age_min": 60}],     # no row for the whole group
    [{}, {}],                                             # no subgroups, e.g. two periods or methods
])
def test_tables_without_a_whole_group_row_or_subgroups_are_not_folded(rows):
    card = values_card(*[{"summary": {"mean": i}, "data_group": "g", "context": c} for i, c in enumerate(rows)])
    assert [(r["parent"], r["subgroups"]) for r in pc.view(answer(card))["records"]] == [(None, 0), (None, 0)]


def test_other_parameters_subtypes_and_data_groups_are_not_folded_together():
    card = values_card({"summary": {"mean": 1}, "data_group": "g", "context": {}},
                       {"summary": {"mean": 2}, "data_group": "g", "subtype": "a", "context": {"age_min": 60}},
                       {"summary": {"mean": 3}, "data_group": "h", "context": {"age_min": 60}},
                       {"parameter": "serial_interval", "summary": {"mean": 4}, "data_group": "g",
                        "context": {"age_min": 60}})
    assert [r["parent"] for r in pc.view(answer(card))["records"]] == [None, None, None, None]


def test_body_folds_subgroup_rows_behind_a_button():
    html = render_body(pc.view(answer(table_card())))
    assert 'aria-expanded="false" data-number="2">4 subgroups</button>' in html
    assert 'id="epi-ev-3" data-parent="2" class="epi-subgroup" hidden' in html
    assert 'id="epi-ev-2" data-parent' not in html


# ── superseded records ────────────────────────────────────────────────────────

def test_superseded_records_are_not_used_and_name_their_replacement():
    card = values_card({"summary": {"mean": 1}, "superseded_by": "ev-1"}, {"summary": {"mean": 2}},
                       {"summary": {"mean": 3}, "excluded_reason": "x"})
    view = pc.view(answer(card))
    assert view["parameters"][0]["records"] == 1 and view["parameters"][0]["excluded"] == 2
    assert [(r["id"], r["number"], r["superseded_by_number"]) for r in view["unused"]] == [
        ("ev-0", 2, 1), ("ev-2", 3, None)]
    shown, collapsed = parts(render_body(view))
    assert "Superseded" in collapsed and '<a href="#epi-ev-1">ev-1</a>' in collapsed
    assert "<summary>Show records not in use (2)</summary>" in collapsed


def test_the_pathogen_at_a_glance_stands_next_to_the_summary():
    """The identity of the pathogen is a list of facts with icons beside the Summary box, not a table below it."""
    view = pc.view(answer())
    assert [f["label"] for f in view["facts"]] == [label for label, _, _ in view["identity"]]
    assert all(f["icon"].startswith("fa-") for f in view["facts"])
    html = render_body(view)
    top = html[html.index('<div class="epi-card-top">'):html.index("epi-card-parameters")]
    assert top.index(">Summary<") < top.index(">Pathogen at a glance<")
    assert '<dl class="epi-facts">' in top and "Examplevirus fictus (invented)" in top
    assert ">Pathogen</h3>" not in html


def test_summary_above_status_beside_the_pathogen_at_a_glance():
    view = pc.view(answer())
    html = render_body(view, notes="Influenza viruses.")
    side = html.split('<div class="epi-card-side">', 1)[1].split(">Pathogen at a glance<", 1)[0]
    summary, status = side.split(">Status</h3>", 1)
    assert summary.index(">Summary</h3>") < summary.index("<p>Influenza viruses.</p>")
    assert '<details class="epi-pc-more"><summary>Notes on the records</summary>' in summary
    assert "Published" not in summary and status.index("Published") < status.index("does not change")
    assert '<h3 class="epi-pc-h">Parameters</h3>' in html and "epi-card-label" not in html
    assert "<div class=\"epi-pc-desc\">" not in render_body(view)
