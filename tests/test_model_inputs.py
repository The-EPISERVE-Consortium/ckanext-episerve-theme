"""The "Model inputs" tab of a pathogen card: the view of the API's model-parameters answers, its route and templates.

The fixture holds what the API server answers for an excerpt of the SARS-CoV-2 card 0.2.0 (overview and the
details of each formalism, all subtypes).
"""

import json
import urllib.error
from io import BytesIO
from pathlib import Path

import jinja2
import pytest

from ckanext.episerve_theme import model_inputs as mi
from test_forecast_proxy import proxy  # noqa: F401  (fixture: the plugin with CKAN and Flask stubs)
from test_forecast_template import TEMPLATES, render_page
from test_pathogen_card import API, QID as CARD_QID, api_tab, package

QID = "Q8256210769484"
COMMIT = "c" * 64
DATA = json.loads((Path(__file__).parent / "data/model_parameters_sars_cov_2.json").read_text(encoding="utf-8"))


def view():
    return mi.view(DATA["overview"], DATA["details"])


def panel(v, formalism, subtype):
    return next(p for p in v["panels"] if p["id"] == f"epi-mi-{formalism}-{subtype}")


# ── view ──────────────────────────────────────────────────────────────────────
def test_the_column_headers_explain_the_formalism_and_its_inputs():
    sir, seir = view()["formalisms"]
    assert seir["title"] == ("SEIR model: S → E → I → R. Needs R0 (basic reproduction number), D_E (latent period), "
                             "D_I (infectious period). Rates: β = R0 / D_I; σ = 1 / D_E; γ = 1 / D_I.")
    assert sir["title"].startswith("SIR model: S → I → R. Needs R0 (")
    r0, latent, _ = seir["inputs"]
    assert r0["title"].startswith("R0: Basic reproduction number. Average number")
    assert r0["title"].endswith("Taken from the card: the mean of records with reproduction_type basic of the subtype.")
    assert latent["title"] == ("D_E: Latent period. Time from infection until the person becomes infectious. "
                               "Taken from the card: the mean in days of records of the subtype.")



def test_the_overview_has_a_row_per_subtype_and_a_column_per_formalism():
    v = view()
    assert [f["label"] for f in v["formalisms"]] == ["SIR", "SEIR"]
    assert [i["symbol"] for i in v["formalisms"][1]["inputs"]] == ["R0", "D_E", "D_I"]
    assert [r["label"] for r in v["rows"]][-2:] == ["Delta (B.1.617.2)", "Omicron (B.1.1.529)"]
    delta = next(r for r in v["rows"] if r["subtype"] == "delta")
    seir = delta["cells"][1]
    assert seir["target"] == "epi-mi-seir-delta" and seir["complete"] is False
    assert [(i["symbol"], i["css"]) for i in seir["inputs"]] == [("R0", "ready"), ("D_E", "ready"), ("D_I", "missing")]
    omicron = next(r for r in v["rows"] if r["subtype"] == "omicron")["cells"][1]
    assert [(i["symbol"], i["css"]) for i in omicron["inputs"]] == [("R0", "invalid"), ("D_E", "missing"),
                                                                     ("D_I", "missing")]
    ancestral = next(r for r in v["rows"] if r["subtype"] == "ancestral")["cells"][1]
    assert ("D_E", "choice") in [(i["symbol"], i["css"]) for i in ancestral["inputs"]]
    assert v["complete"] == 0 and v["status"] == "draft" and v["card_version"] == "0.2.0" and v["rules"] == "1"


def test_a_panel_shows_suggestions_candidates_and_rates():
    p = panel(view(), "seir", "delta")
    assert p["formalism"] == "SEIR" and p["subtype_label"] == "Delta (B.1.617.2)" and p["complete"] is False
    r0, latent, infectious = p["inputs"]
    assert (r0["label"], r0["css"], r0["value"], r0["suggestion"]) == ("Reproduction number (basic)", "ready", "4.9",
                                                                         "ev-0126")
    assert latent["value"] == "3.9 days" and latent["candidates"][0]["source"]["url"].startswith("https://doi.org/")
    assert infectious["css"] == "missing" and infectious["candidates"] == []
    assert [(r["symbol"], r["formula"], r["value"]) for r in p["rates"]] == [
        ("β", "R0 / D_I", ""), ("σ", "1 / D_E", ""), ("γ", "1 / D_I", "")]
    assert p["warnings"] == ["ev-0126, ev-0122 come from the same data (kang-2022)"]
    assert {"label": "Incubation period", "count": 3} in p["unused"]


def test_an_unusable_estimate_says_why():
    r0 = panel(view(), "seir", "omicron")["inputs"][0]
    assert r0["status_label"] == "Estimates exist, none usable"
    [candidate] = r0["candidates"]
    assert candidate["id"] == "ev-0134" and candidate["usable"] is False and candidate["kind"] == "effective"
    assert candidate["problems"] == ["reproduction_type is effective; only a basic reproduction number can be R0"]


def test_rates_are_shown_once_complete():
    details = json.loads(json.dumps(DATA["details"]))
    sir = details["sir"]["subtypes"][0]
    sir["complete"], sir["derived"] = True, {"beta": 0.4, "gamma": 0.2}
    p = mi.view(DATA["overview"], details)["panels"][0]
    assert [(r["symbol"], r["value"]) for r in p["rates"]] == [("β", "0.4"), ("γ", "0.2")]


@pytest.mark.parametrize("overview", [None, [], {}, {"formalisms": []}, {"formalisms": ["x"]}])
def test_no_formalism_no_view(overview):
    assert mi.view(overview, {}) is None


def test_malformed_parts_are_skipped():
    v = mi.view({"formalisms": [{"formalism": "seir", "subtypes": [{"subtype": "x", "ready": None}, "y"]},
                                {"inputs": []}]}, {"seir": {"subtypes": [{"subtype": "x", "parameters": "no"}]}})
    assert [r["subtype"] for r in v["rows"]] == ["x"] and v["panels"][0]["inputs"] == []


# ── templates ─────────────────────────────────────────────────────────────────

def render_body(v):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    return env.get_template("package/snippets/model_inputs_body.html").render(
        view=v, api_url=f"https://api.example/pathogen-cards/{QID}/model-parameters", _=lambda text: text)


def test_body_shows_the_matrix_and_hidden_panels():
    html = render_body(view())
    assert 'data-target="epi-mi-seir-delta"' in html and 'id="epi-mi-seir-delta" hidden' in html
    assert "Delta (B.1.617.2)" in html and "Draft" in html and "No subtype has a usable estimate" in html
    assert "reproduction_type is effective" in html and "same data (kang-2022)" in html
    assert f"https://api.example/pathogen-cards/{QID}/model-parameters" in html


def test_body_escapes_text_from_the_card():
    details = json.loads(json.dumps(DATA["details"]))
    details["seir"]["subtypes"][0]["parameters"][1]["candidates"][0]["record"]["notes"] = "<script>x</script>"
    html = render_body(mi.view(DATA["overview"], details))
    assert "<script>x</script>" not in html and "&lt;script&gt;x&lt;/script&gt;" in html


def test_the_page_has_the_tab_after_the_pathogen_card():
    html = render_page(package=package(), card_qid=QID)
    assert html.index("'tab-pathogen-card'") < html.index("'tab-model-inputs'") < html.index("'tab-resources'")
    assert "epiModelInputs()" in html and 'id="tab-model-inputs" style="display:none"' in html
    assert 'class="epi-model-inputs" data-qid="' + QID + '"' in html
    assert "tab-model-inputs" not in render_page("raw-data")


def test_the_api_tab_lists_the_model_parameter_calls():
    tab = api_tab(render_page(package=package(subtypes="delta,omicron", card_status="draft"), card_qid=QID))
    assert f"{API}/pathogen-cards/{CARD_QID}/model-parameters\"" in tab
    assert f"{API}/pathogen-cards/{CARD_QID}/model-parameters/seir?subtype=delta" in tab
    assert f"episerve pathogen-card model-parameters {CARD_QID} seir --subtype delta" in tab


# ── route ─────────────────────────────────────────────────────────────────────

def serve(monkeypatch, proxy, error=None, query=None):
    module, state = proxy
    state["package"] = {**package(), "name": QID.lower()}
    state["query"].update(query or {})
    asked = []

    def urlopen(url, timeout=None):
        asked.append(url)
        if error:
            raise error
        path = url.split("?")[0]
        name = path.rsplit("/", 1)[1]
        return BytesIO(json.dumps(DATA["overview"] if name == "model-parameters" else DATA["details"][name]).encode())

    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(module.toolkit, "render",
                        lambda template, extra_vars: f"{template}:{len(extra_vars['view']['panels'])}:{extra_vars['api_url']}",
                        raising=False)
    return module.model_inputs_view(QID.lower()), asked


def test_route_asks_the_overview_then_each_formalism(monkeypatch, proxy):
    response, asked = serve(monkeypatch, proxy, query={"version": COMMIT})
    assert response.status_code == 200
    assert response.body.startswith("package/snippets/model_inputs_body.html:14:")
    assert response.body.endswith(f"/pathogen-cards/{QID}/model-parameters?version={COMMIT}")
    assert [a.split("/pathogen-cards/")[1] for a in asked] == [
        f"{QID}/model-parameters?version={COMMIT}", f"{QID}/model-parameters/sir?version={COMMIT}",
        f"{QID}/model-parameters/seir?version={COMMIT}"]


@pytest.mark.parametrize("kwargs,status", [
    ({"query": {"version": "main"}}, 400),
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
    assert module.model_inputs_view(QID.lower()).status_code == 404
    assert module.model_inputs_view("../x").status_code == 400
