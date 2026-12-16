"""The "Scenario" tab: the view of a scenario card, its route and its templates."""

import copy
import json
from importlib import resources
from io import BytesIO
import urllib.error

import jinja2
import pytest

from ckanext.episerve_theme import labels, lineage, scenario_card as sc
from test_forecast_proxy import proxy  # noqa: F401  (fixture: the plugin with CKAN and Flask stubs)
from test_forecast_template import TEMPLATES, render_page

QID = "Q2455992909918"
COMMIT = "a" * 64
PINNED = "7eeeb7e4c729e658485c8bf42a2168e1f7ef49135a6f3ed719cefa54aae8bc6b"


def example(name):
    return json.loads(resources.files("episerve_specs.specs.scenario_card").joinpath(
        f"examples/{name}.json").read_text(encoding="utf-8"))


DELTA, BERLIN = example("covid-delta-homogeneous-1m"), example("berlin-omicron-2022-08")


def answer(card=DELTA, **changes):
    """What GET /scenario-cards/{qid} of the API returns."""
    return {"qid": QID, "status": "draft", "version": COMMIT, "card": card, "valid": True, "issues": [],
            "pathogen_card_checked": True, **changes}


def package(**extra):
    extras = {"dataset_type": "scenario-card", "qid": QID, **extra}
    return {"id": "id", "name": QID.lower(), "type": "dataset", "state": "active", "notes": "", "resources": [],
            "groups": [{"name": "type-scenario-card"}], "extras": [{"key": k, "value": v} for k, v in extras.items()]}


def render_body(view):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    return env.get_template("package/snippets/scenario_card_body.html").render(
        view=view, api_url="https://api.example/scenario-cards/" + QID, _=lambda text: text)


def test_scenario_card_entries_are_recognised():
    assert sc.qid_for(package()) == QID
    assert sc.qid_for({**package(), "extras": []}) == QID
    assert sc.qid_for({**package(), "groups": []}) == QID
    assert sc.qid_for({"name": "q1", "groups": [{"name": "type-pathogen-card"}], "extras": []}) is None


def test_scenario_cards_have_no_lineage_tab():
    assert lineage.qid_for(package()) is None


def test_view_links_records_to_the_pinned_pathogen_card():
    view = sc.view(answer())
    assert view["status"] == "draft" and view["valid"] and view["checked"]
    assert view["pinned"] == {"qid": "Q8256210769484", "commit": PINNED, "sha256": DELTA["pathogen"]["card"]["sha256"],
                              "url": f"/dataset/q8256210769484?version={PINNED}",
                              "version": "", "published": ""}
    by_key = {p["key"]: p for p in view["parameters"]}
    assert by_key["reproduction_number"]["record_url"] == f"/dataset/q8256210769484?version={PINNED}#ev-0126"
    assert by_key["infectious_period"]["estimate"] == ["mean 6.0 days"]
    assert "Assumption" in by_key["infectious_period"]["source"]
    assert dict(view["identity"])["Purpose"] == "Sensitivity analysis"
    assert view["population"]["count"] == "1 000 000"
    assert view["population"]["states"] == [{"state": "Exposed", "fractions": ["0.002%"], "by_group": False},
                                            {"state": "Infectious", "fractions": ["0.003%"], "by_group": False}]
    assert len(view["assumptions"]) == 3


def test_a_long_assumption_has_a_short_form():
    long = "Protection by age group is computed from the doses given and the effectiveness of each, " * 4
    card = copy.deepcopy(DELTA)
    card["scenario"]["assumptions"] = ["Short one.", long]
    first, second = sc.view(answer(card))["assumptions"]
    assert first == {"text": "Short one.", "short": ""}
    assert second["text"] == long and second["short"].endswith(" …") and len(second["short"]) < len(long) / 2
    assert not second["short"].startswith(" ") and " …" in second["short"]


def test_description_and_notes_are_paragraphs():
    card = copy.deepcopy(DELTA)
    card["scenario"]["description"] = "First.\n\nSecond."
    card["scenario"]["notes"] = "Source: https://example.org/a.\n\n\nMore."
    view = sc.view(answer(card))
    assert view["description"] == ["First.", "Second."] and view["notes"] == ["Source: https://example.org/a.", "More."]
    assert sc.view(answer(DELTA))["notes"] in ([], [DELTA["scenario"].get("notes")])


def test_records_show_what_the_pinned_card_says():
    resolved = {"reproduction_number": {"record": "ev-0126", "found": True, "unit": "1", "reproduction_type": "basic",
                                        "summary": {"mean": 4.9}, "doi": "10.2807/1560-7917.ES.2022.27.10.2100815",
                                        "context": {"country": "China", "start_date": "2021-05-21", "end_date": "2021-05-25"}}}
    view = sc.view(answer(DELTA, resolved=resolved))
    row = {p["key"]: p for p in view["parameters"]}["reproduction_number"]
    assert row["resolved"] and row["estimate"] == ["mean 4.9", "basic"]
    assert row["doi_url"] == "https://doi.org/10.2807/1560-7917.ES.2022.27.10.2100815"
    assert row["where"] == "China, 2021-05-21–2021-05-25" and row["flag"] == ""


def test_a_record_that_is_excluded_or_missing_is_flagged():
    resolved = {"reproduction_number": {"record": "ev-0126", "found": True, "excluded_reason": "duplicate"},
                "latent_period": {"record": "ev-9999", "found": False}}
    rows = {p["key"]: p for p in sc.view(answer(DELTA, resolved=resolved))["parameters"]}
    assert rows["reproduction_number"]["flag"] == "excluded: duplicate"
    assert rows["latent_period"]["not_found"] and not rows["latent_period"]["resolved"]


def test_without_resolved_records_the_row_has_only_the_link():
    row = {p["key"]: p for p in sc.view(answer(DELTA))["parameters"]}["reproduction_number"]
    assert not row["resolved"] and row["record_url"]


def test_every_purpose_of_the_spec_has_a_label():
    from episerve_specs import load_schema
    purposes = load_schema("scenario-card", "1")["properties"]["scenario"]["properties"]["purpose"]["enum"]
    assert set(sc.PURPOSES) == {p for p in purposes if p}


def test_view_shows_the_protection_by_age_group():
    view = sc.view(answer(BERLIN, pathogen_card_checked=False))
    protection = view["population"]["protection"]
    assert [p["state"] for p in protection] == ["Protection against infection", "Protection against severe disease"]
    assert protection[0]["fractions"] == ["0%", "3%", "9.5%", "13%"] and protection[0]["by_group"]
    assert sc.view(answer(DELTA))["population"]["protection"] == []


def test_view_of_a_scenario_without_a_pathogen_card():
    view = sc.view(answer(BERLIN, pathogen_card_checked=False))
    assert view["pinned"] is None
    identity = dict(view["identity"])
    assert identity["Location"] == "Berlin (AGS 11000000)" and identity["Data until"] == "2022-07-29"
    assert identity["NCBI Taxonomy ID"] == "2697049"
    assert [g["label"] for g in view["population"]["groups"]] == ["0–4", "5–17", "18–64", "65+"]
    assert view["population"]["groups"][0]["share"] == "4.7%"
    assert view["population"]["states"][2]["fractions"] == ["30%", "35%", "40%", "30%"]
    by_key = {p["key"]: p for p in view["parameters"]}
    assert by_key["reproduction_number"]["estimate"] == ["mean 8.0 (95% interval 6.0–10.0)", "basic"]
    assert by_key["latent_period"]["distribution"] == "Gamma (shape 3.0, scale 1.0)"


@pytest.mark.parametrize("body", [None, [], {"card": 1}, {}, {"card": {}}])
def test_an_unusable_answer_gives_no_view(body):
    assert sc.view(body) is None


@pytest.mark.parametrize("card", [
    {"scenario": 1, "pathogen": [], "population": "x"},
    {"pathogen": {"card": {"qid": "nope"}, "parameters": {"r": 1, "s": {"type": "manual", "summary": 2}}},
     "population": {"age_groups": [0, "a", 5.5], "age_shares": "x", "initial": {"exposed": [None, 0.1]}}},
])
def test_a_malformed_card_is_still_shown(card):
    view = sc.view(answer(card, valid=False, issues=[1, {"severity": "error", "path": "p", "message": "m"}]))
    assert view["errors"] == [{"path": "p", "message": "m"}]
    render_body(view)


def test_body_shows_the_pinned_card_and_escapes():
    card = json.loads(json.dumps(DELTA))
    card["scenario"]["assumptions"].append("<script>alert(1)</script>")
    html = render_body(sc.view(answer(card)))
    assert "Scenario at a glance" in html
    assert "checksum verified" not in html and "at commit" not in html
    assert f'href="/dataset/q8256210769484?version={PINNED}#ev-0126"' in html
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    # the API is the API Access tab: not repeated here
    assert "api.example" not in html


def pinned_answer():
    card = json.loads(json.dumps(DELTA))
    card["pathogen"]["card"].update(version="1.0", commit=PINNED)
    return answer(card)


def test_the_pathogen_card_row_gives_the_pinned_version_and_the_day_it_was_published():
    releases = [{"version": "0.9", "commit": "b" * 64, "published_at": "2026-01-01T00:00:00Z"},
                {"version": "1.0", "commit": PINNED, "published_at": "2026-12-16T18:07:08Z"}]
    html = render_body(sc.view(pinned_answer(), releases))
    assert "Version 1.0" in html and "published 2026-12-16" in html
    assert f"<code>{PINNED[:12]}</code>" not in html and "checksum" not in html


def test_the_row_still_works_when_the_publication_day_is_not_known():
    html = render_body(sc.view(pinned_answer(), []))
    assert "Version 1.0" in html and "published 20" not in html
    html = render_body(sc.view(answer()))      # a pin from before releases existed: only the link
    assert 'href="/dataset/q8256210769484' in html and "Version" not in html


def test_route_reads_the_release_day_from_the_pinned_pathogen_card(monkeypatch, proxy):
    module, _ = proxy
    asked = []

    def urlopen(url, timeout=None):
        asked.append(url)
        body = {"releases": [{"version": "1.0", "commit": PINNED, "published_at": "2026-12-16T18:07:08Z"}]} \
            if "/pathogen-cards/" in url else pinned_answer()
        return BytesIO(json.dumps(body).encode())

    seen = {}
    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(module.toolkit, "render", lambda template, extra_vars: seen.update(extra_vars) or "ok",
                        raising=False)
    proxy[1]["package"] = package()
    assert module.scenario_card_view(QID.lower()).status_code == 200
    assert seen["view"]["pinned"]["published"] == "2026-12-16"
    assert asked[1].endswith("/pathogen-cards/Q8256210769484")


def test_route_shows_the_card_without_the_day_when_the_pathogen_card_cannot_be_read(monkeypatch, proxy):
    module, state = proxy
    state["package"] = package()

    def urlopen(url, timeout=None):
        if "/pathogen-cards/" in url:
            raise OSError("down")
        return BytesIO(json.dumps(pinned_answer()).encode())

    seen = {}
    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(module.toolkit, "render", lambda template, extra_vars: seen.update(extra_vars) or "ok",
                        raising=False)
    assert module.scenario_card_view(QID.lower()).status_code == 200
    assert seen["view"]["pinned"]["published"] == "" and seen["view"]["pinned"]["version"] == "1.0"


def test_body_of_an_age_structured_scenario():
    html = render_body(sc.view(answer(BERLIN, status="published")))
    assert "Age 65+" in html and "Set by hand" in html


def test_the_page_opens_the_scenario_tab():
    html = render_page(package=package(), scenario_qid=QID)
    assert "epi-ds-tab active\" type=\"button\" onclick=\"epiTab(this,'tab-scenario')" in html
    assert 'id="tab-scenario"' in html and "/scenario-card-view/" in html
    assert "tab-pathogen-card" not in html


def test_other_pages_have_no_scenario_tab():
    assert "tab-scenario" not in render_page("raw-data")


def test_restricted_scenarios_are_hidden_from_anonymous_visitors():
    assert "tab-scenario" not in render_page(package=package(access="restricted"), scenario_qid=QID)


def serve(monkeypatch, proxy, result=None, error=None, query=None):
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
    return module.scenario_card_view(QID.lower()), asked


def test_route_renders_the_card_of_the_version_shown(monkeypatch, proxy):
    response, asked = serve(monkeypatch, proxy, query={"version": COMMIT})
    assert response.status_code == 200
    assert response.body == "package/snippets/scenario_card_body.html:draft"
    assert asked[0].endswith(f"/scenario-cards/{QID}?version={COMMIT}")


@pytest.mark.parametrize("kwargs,status", [
    ({"query": {"version": "main"}}, 400),
    ({"error": urllib.error.HTTPError("u", 404, "no", {}, None)}, 404),
    ({"error": urllib.error.HTTPError("u", 500, "no", {}, None)}, 502),
    ({"error": OSError("down")}, 502), ({"result": []}, 502),
])
def test_route_errors(monkeypatch, proxy, kwargs, status):
    response, _ = serve(monkeypatch, proxy, **kwargs)
    assert response.status_code == status


def test_route_refuses_other_entries(monkeypatch, proxy):
    module, state = proxy
    state["package"] = {"groups": [{"name": "type-pathogen-card"}], "name": QID.lower()}
    assert module.scenario_card_view(QID.lower()).status_code == 404
    assert module.scenario_card_view("../x").status_code == 400


def test_extras_have_readable_names_and_technical_ones_are_hidden():
    assert labels.label("modified", "scenario-card") == "Last changed"
    assert labels.label("pathogen_card_qid", "scenario-card") == "Pathogen card"
    assert labels.value("dataset_type", "scenario-card") == "Scenario card"
    assert {"card_checksum", "fdo_checksum", "scenario_card_valid", "scenario_card_validation"} <= sc.HIDDEN_EXTRAS


def test_view_shows_the_vaccination_levels():
    vaccination = sc.view(answer(BERLIN, pathogen_card_checked=False))["population"]["vaccination"]
    rows = {r["state"]: r for r in vaccination["rows"]}
    assert rows["Two doses (mRNA): coverage"]["fractions"] == ["0%", "30%", "65%", "70%"]
    assert rows["Two doses (mRNA): coverage"]["by_group"]
    assert rows["Booster (mRNA): effectiveness against infection"]["fractions"] == ["30%"]
    assert not rows["Booster (mRNA): effectiveness against infection"]["by_group"]
    assert vaccination["as_of"] == "2022-08-01"
    assert sc.view(answer(DELTA))["population"]["vaccination"] is None


DOIP = "https://doip.example/doip/retrieve/" + QID
PREVIEW = "https://api.example/scenario-cards/Q1/pdf/preview.png?version=abc"


def with_document(preview=PREVIEW, doip=DOIP, title="Report"):
    """A card with a scenario document, and the API's answer with its preview and the DOIP link of the object."""
    card = json.loads(json.dumps(DELTA))
    card["scenario"]["document"] = {"component": "scenario-description.pdf", "title": title}
    return answer(card, doip_url=doip, document={"title": title, "url": "https://api.example/scenario-cards/Q1/pdf",
                                                 "preview_url": preview})


def test_view_links_the_pdf_on_doip():
    """The PDF is the component on DOIP at this version, not the API's copy; the preview image is the API's."""
    view = sc.view(with_document())
    assert view["document"] == {"title": "Report", "url": f"{DOIP}/scenario-description.pdf?version={COMMIT}",
                                "preview_url": PREVIEW}
    assert sc.view(answer())["document"] is None
    assert sc.view(with_document(doip=""))["document"]["url"] == ""
    assert sc.view(with_document(preview="javascript:alert(1)"))["document"]["preview_url"] == ""
    assert sc.view(with_document(preview="", doip=""))["document"] is None


def test_the_summary_shares_the_row_with_the_first_page_of_the_pdf():
    html = render_body(sc.view(with_document(title="Report <1>")))
    link = f"{DOIP}/scenario-description.pdf?version={COMMIT}"
    assert f'<a href="{link}"' in html and f'<img src="{PREVIEW}"' in html
    assert "Report &lt;1&gt;" in html and "may differ from the card" in html
    assert html.index("epi-scn-text") < html.index("epi-scn-doc") < html.index("epi-scn-glance")


def test_the_summary_starts_with_the_status():
    summary = render_body(sc.view(answer())).split(">Summary</h3>", 1)[1].split("</section>", 1)[0]
    assert summary.index(">Draft</span>") < summary.index("epi-scn-text")
    assert ">Published</span>" in render_body(sc.view(answer(status="published")))


def test_without_a_pdf_the_summary_has_the_whole_row():
    html = render_body(sc.view(answer()))
    assert "epi-scn-doc" not in html and "Summary" in html


def test_a_pdf_without_a_preview_is_only_a_link():
    html = render_body(sc.view(with_document(preview="")))
    assert "<img" not in html and f'href="{DOIP}/scenario-description.pdf?version={COMMIT}"' in html


def test_the_glance_lists_the_key_facts_with_icons():
    view = sc.view(answer(BERLIN))
    labels = [row["label"] for row in view["glance"]]
    assert labels == ["Location", "Start (t₀)", "Purpose", "Pathogen", "NCBI Taxonomy ID", "ICD-11"]
    # the location by its name, without the code; the code stays where there is no name
    assert view["glance"][0]["value"] == "Berlin"
    card = json.loads(json.dumps(BERLIN)); card["scenario"]["location"].pop("name")
    assert sc.view(answer(card))["glance"][0]["value"] == "AGS 11000000"
    html = render_body(view)
    assert "Card version" not in html and "Identifier" not in html and "Data until" not in html
    assert all(row["icon"].startswith("fa-") and row["value"] for row in view["glance"])
    assert "Subtype" not in dict(view["identity"])


def test_the_sections_below_the_top_are_headings_over_white_boxes():
    html = render_body(sc.view(answer()))
    for title in ("Parameters", "Population and initial state"):
        assert f'<section class="epi-scn-section"><h3 class="epi-scn-h">{title}</h3><div class="epi-scn-box epi-scn-box-flat">' in html
    assert html.index("epi-scn-top") < html.index("epi-scn-section")
    assert '<section class="epi-scn-panel"><h3 class="epi-scn-h">Summary</h3>' in html
