import json

from episerve_specs import MODEL_CARD_SECTIONS

from ckanext.episerve_theme import model_card as mc

PARAMETERS = {
    "type": "object",
    "required": ["history_length"],
    "additionalProperties": False,
    "properties": {
        "history_length": {"type": "integer", "minimum": 3, "unit": "steps", "description": "rows of history"},
        "prediction_length": {"type": "integer", "minimum": 1, "maximum": 512},
        "prediction_offset": {"type": "integer", "minimum": 0, "default": 0},
        "method": {"type": "string", "enum": ["mean", "median"], "default": "mean"},
        "alpha": {"type": ["number", "null"], "exclusiveMinimum": 0, "exclusiveMaximum": 1},
    },
    "rules": ["history_length + prediction_offset <= rows"],
}


def _extras(**sections):
    extras = [{"key": "model_qid", "value": "Q1"}]
    for name, value in sections.items():
        extras.append({"key": f"model_{name}", "value": value if isinstance(value, str) else json.dumps(value)})
    return extras


def test_no_card_extras_means_no_tab():
    assert mc.model_card([{"key": "model_qid", "value": "Q1"}]) is None
    assert mc.model_card([]) is None


def test_parameter_rows():
    rows = {r["name"]: r for r in mc.model_card(_extras(parameters=PARAMETERS))["parameters"]}
    assert list(rows) == ["history_length", "prediction_length", "prediction_offset", "method", "alpha"]
    assert rows["history_length"] == {
        "name": "history_length", "required": True, "type": "integer (steps)", "default": "",
        "range": "≥ 3", "description": "rows of history", "examples": "", "pathogen": None,
    }
    assert rows["prediction_length"]["range"] == "1 – 512"
    assert rows["prediction_offset"]["default"] == "0"
    assert rows["method"]["range"] == 'one of "mean", "median"' and rows["method"]["default"] == '"mean"'
    assert rows["alpha"]["type"] == "number or null" and rows["alpha"]["range"] == "> 0, < 1"


def test_card_status_and_notes():
    card = mc.model_card(_extras(
        parameters=PARAMETERS,
        card_valid="true",
        card_validation={"valid": True, "issues": [
            {"severity": "warning", "path": "license", "message": "no license"},
            {"severity": "error", "path": "x", "message": "bad"},
        ]},
    ))
    assert card["valid"] is True
    assert [i["path"] for i in card["warnings"]] == ["license"]
    assert [i["path"] for i in card["errors"]] == ["x"]
    assert card["unknown_keys_rejected"] is True
    assert card["rules"] == ["history_length + prediction_offset <= rows"]


def test_inputs_and_outputs():
    card = mc.model_card(_extras(
        inputs=[{"file": "input.parquet", "minRows": 3, "columns": [
            {"position": 0, "role": "time", "type": ["date", "datetime"]},
            {"position": 2, "role": "covariate", "type": "number", "nullable": True, "required": False},
            {"name": "Region", "role": "filter", "type": "string", "requiredValues": ["Bundesweit"]},
        ]}],
        outputs=[{"file": "predictions.tsv", "columns": [
            {"nameFrom": {"inputRole": "target", "suffix": "_q10"}, "role": "quantile", "level": 0.1, "type": "number"},
            {"name": "date", "role": "time"},
        ]}],
    ))
    f = card["inputs"][0]
    assert f["file"] == "input.parquet" and f["notes"] == "at least 3 rows"
    assert [c["where"] for c in f["columns"]] == ["column 1", "column 3", "Region"]
    assert f["columns"][0]["type"] == "date, datetime"
    assert f["columns"][1]["notes"] == "gaps allowed; optional"
    assert f["columns"][2]["notes"] == 'must contain "Bundesweit"'
    assert [c["role_label"] for c in f["columns"]] == ["Time axis", "Extra predictor", "Selects the rows used"]
    out = card["outputs"][0]["columns"]
    assert out[0]["where"] == "<target column>_q10" and out[0]["role"] == "quantile 0.1"
    assert out[0]["role_label"] == "10th percentile"
    assert out[1]["where"] == "date" and out[1]["role_label"] == "Time of the forecast step"


def test_percentile_labels_and_unknown_roles():
    assert [mc._percentile(x) for x in (0.1, 0.9, 0.025, 0.01, 0.5)] == [
        "10th percentile", "90th percentile", "2.5th percentile", "1st percentile", "50th percentile"]
    assert mc._percentile("x") == "" and mc._percentile(None) == ""
    card = mc.model_card(_extras(outputs=[{"file": "p.tsv", "columns": [
        {"name": "q", "role": "quantile"}, {"name": "z", "role": "new-role"}]}]))
    cols = card["outputs"][0]["columns"]
    assert cols[0]["role_label"] == "Quantile of the forecast" and cols[0]["role"] == "quantile"
    assert cols[1]["role_label"] == "" and cols[1]["role"] == "new-role"


def test_resources_documentation_and_no_task():
    card = mc.model_card(_extras(
        task={"type": "forecast", "probabilistic": True, "maxHorizon": 512, "parameterRoles": {"horizon": "prediction_length"}},
        resources={"gpu": 0, "network": True},
        documentation={"method": "zero-shot", "references": ["https://example.org", "a paper"]},
    ))
    assert "task" not in card and "parameter_roles" not in card and "resources" not in card
    assert {r["label"]: r["value"] for r in card["technical"]}["Compute"] == "no GPU, internet access"
    assert card["documentation"] == [{"icon": "fa-gear", "label": "Method", "value": "zero-shot"}]
    assert [(c["label"], c["value"], c["muted"]) for c in card["capabilities"]] == [
        ("Task", "Forecast · probabilistic", False), ("Max. horizon", "512 steps", False),
        ("Covariates", "Not supported", True), ("Execution", "CPU only · internet", False)]
    assert card["references"] == ["https://example.org", "a paper"]


def test_malformed_sections_do_not_break_the_tab():
    card = mc.model_card(_extras(parameters="{not json", inputs={"file": "x"}, resources=[1], card_valid="maybe",
                                 card_validation="null"))
    assert card["parameters"] == [] and card["inputs"] == [] and card["technical"] == []
    assert card["valid"] is None and card["errors"] == []


def test_card_extras_are_the_sync_flows():
    assert mc.CARD_EXTRAS == {
        "model_task", "model_parameters", "model_inputs", "model_outputs", "model_resources",
        "model_documentation", "model_card_valid", "model_card_validation",
    }


def test_sections_match_episerve_specs():
    # A section added to the model-card spec must also be listed (and shown) by the theme.
    assert set(mc.SECTIONS) == set(MODEL_CARD_SECTIONS)


def _seir_extras():
    from importlib import resources

    card = json.loads(resources.files("episerve_specs.specs.model_card").joinpath(
        "examples/model__simulation__generic__seir-epiworld.json").read_text())
    return _extras(**{s: card[f"episerve:{s}"] for s in MODEL_CARD_SECTIONS if f"episerve:{s}" in card})


def test_kind_of_model():
    assert mc.model_card(_seir_extras())["kind"] == "simulation"
    assert mc.model_card(_seir_extras())["kind_label"] == "Simulation model"
    forecast = mc.model_card(_extras(task={"type": "forecast"}))
    assert (forecast["kind"], forecast["kind_label"]) == ("forecast", "Forecast model")
    for task in ({"type": "other"}, "[1]", None):
        card = mc.model_card(_extras(task=task, parameters=PARAMETERS) if task is not None else _extras(parameters=PARAMETERS))
        assert (card["kind"], card["kind_label"]) == (None, "")


def test_simulation_outputs_and_no_inputs():
    card = mc.model_card(_seir_extras())
    assert card["inputs"] == []
    labels = {c["where"]: (c["role"], c["role_label"]) for c in card["outputs"][0]["columns"]}
    assert labels["replicate"] == ("replicate", "Number of the run")
    assert labels["day"] == ("time", "Time step of the simulation")
    assert labels["S"] == ("state", "Number in a compartment")
    assert labels["new_infections"] == ("flow", "Transitions during the time step")


def test_forecast_keeps_forecast_words():
    card = mc.model_card(_extras(task={"type": "forecast"}, outputs=[{"file": "p.tsv", "columns": [
        {"name": "date", "role": "time"}, {"name": "S", "role": "state"}]}]))
    cols = card["outputs"][0]["columns"]
    assert cols[0]["role_label"] == "Time of the forecast step"
    assert cols[1]["role_label"] == "" and cols[1]["role"] == "state"


def test_parameters_linked_to_a_pathogen_card():
    rows = {r["name"]: r for r in mc.model_card(_seir_extras())["parameters"]}
    assert rows["r0"]["pathogen"] == {"parameter": "reproduction_number", "details": "mean, basic"}
    assert rows["latent_period"]["pathogen"] == {"parameter": "latent_period", "details": "mean"}
    assert rows["population"]["pathogen"] is None
    assert mc.pathogen_link({"pathogenParameter": "latent_period"}) is None
    assert mc.pathogen_link({"pathogenParameter": {"statistic": "mean"}}) is None


def _render(card, **kw):
    from pathlib import Path
    from types import SimpleNamespace

    import jinja2

    templates = Path(mc.__file__).parent / "templates"
    from test_forecast_template import Snippets

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(templates), extensions=[Snippets], autoescape=True)
    h = SimpleNamespace(render_markdown=lambda text: f"<p>{text}</p>")
    return env.get_template("package/snippets/model_card.html").render(card=card, h=h, _=lambda t: t, **kw)


def test_technical_details_of_a_forecast_model():
    card = mc.model_card(_extras(
        task={"type": "forecast", "frequency": "weekly", "probabilistic": True, "covariates": True, "maxHorizon": 660,
              "parameterRoles": {"horizon": "prediction_length"}},
        parameters=PARAMETERS,
        resources={"cpu": "8", "memory": "24Gi", "gpu": 0, "network": True, "typicalRuntimeSeconds": 7200},
    ) + [{"key": "docker_image", "value": "ghcr.io/x/model"}, {"key": "docker_tag", "value": "latest"}])
    assert [(r["label"], r["value"]) for r in card["technical"]] == [
        ("Parameters", "5 (1 required)"),
        ("Compute", "8 CPUs, 24Gi memory, no GPU, internet access"),
        ("Container", "model:latest"),
    ]
    assert [(c["label"], c["value"]) for c in card["capabilities"]] == [
        ("Task", "Forecast · probabilistic"), ("Max. horizon", "660 steps"), ("Time step", "Weekly"),
        ("Covariates", "Supported"), ("Execution", "CPU only · internet"), ("Runtime", "about 2 h")]
    assert card["technical"][-1]["full"] == "ghcr.io/x/model:latest"
    assert mc._runtime(5400) == "about 1.5 h" and mc._runtime(90) == "about 2 min" and mc._runtime(None) == ""


def test_summary_and_glance_stand_side_by_side_and_technical_details_close_the_page():
    card = mc.model_card(_extras(task={"type": "forecast", "frequency": "daily", "maxHorizon": 30}, card_valid="true",
                                 card_validation={"issues": [{"severity": "warning", "path": "description", "message": "too long"}]},
                                 documentation={"trainingData": "None.", "method": "Zero-shot.",
                                                "references": ["https://example.org/paper"]}))
    html = _render(card, notes="Forecasts the flu.", source="https://github.com/org/model__x")
    top = html.split('<div class="epi-card-top">', 1)[1]
    side = top.split('<div class="epi-model-side">', 1)[1].split("<h3>Model at a glance</h3>", 1)[0]
    assert side.index("<h3>Summary</h3>") < side.index("Forecasts the flu.") < side.index("</section>") \
        < side.index("<h3>Status</h3>") < side.index("Model card valid") < side.index("too long")
    assert "<h3>Model at a glance</h3>" in top
    without_notes = _render(card, notes="", source="").split('<div class="epi-model-side">', 1)[1]
    assert "<h3>Summary</h3>" not in without_notes and "<h3>Status</h3>" in without_notes
    glance = top.split("<h3>Model at a glance</h3>", 1)[1].split("</section>", 1)[0]
    assert glance.index("fa-gear") < glance.index("Zero-shot.") < glance.index("fa-database") < glance.index("None.") \
        < glance.index('<a href="https://example.org/paper"')
    assert glance.index("Max. horizon") < glance.index("30 steps") < glance.index("epi-cap-docs") < glance.index("fa-gear")
    assert glance.rstrip().split("References", 1)[1].index("Source code") > 0
    assert "Technical details" not in html  # its task rows moved up; nothing else to show for this card
    with_params = _render(mc.model_card(_extras(task={"type": "forecast", "maxHorizon": 30}, parameters=PARAMETERS)), notes="", source="")
    assert with_params.index("<h3>Technical details</h3>") > with_params.index(">Parameters</h2>")  # the last panel
    assert "Max. horizon" not in with_params.split("Technical details", 1)[1]
    assert "Status &amp; Warnings" not in html and "<h3>Resources</h3>" not in html and "<h3>Documentation</h3>" not in html
    assert "Source code" not in _render(card, notes="", source="https://example.org/x")



def test_template_shows_pathogen_links():
    html = _render(mc.model_card(_seir_extras()))
    assert "Simulation · " in html
    assert "From a pathogen card: <code>reproduction_number</code> (mean, basic)" in html
    assert "Number in a compartment" in html and "The model reads no input files." in html


def test_capabilities_come_from_structured_fields_only():
    assert [c["value"] for c in mc.capabilities({"type": "forecast", "maxHorizon": 1024, "probabilistic": False}, {})] == [
        "Forecast · point", "1,024 steps", "Not supported"]
    assert [c["value"] for c in mc.capabilities({"type": "simulation", "stochastic": True}, {"gpu": 1})] == [
        "Simulation · stochastic", "1 GPU"]
    assert mc.capabilities({}, {}) == []
    assert [r["label"] for r in mc.glance({"limitations": "l", "method": "m"})] == ["Method", "Limitations"]


def test_parameters_then_inputs_and_outputs_as_lists_that_open():
    card = mc.model_card(_extras(
        task={"type": "forecast"}, parameters=PARAMETERS,
        inputs=[{"file": "input.parquet", "description": "One series.", "minRows": 3,
                 "columns": [{"position": 0, "role": "time", "type": "date"},
                             {"position": 2, "role": "covariate", "type": "number", "required": False, "nullable": True,
                              "description": "Context."}]}],
        outputs=[{"file": "predictions.tsv", "columns": [{"name": "y_q10", "role": "quantile", "level": 0.1, "type": "number"}]}]))
    html = _render(card)
    assert html.index(">Parameters</h2>") < html.index(">Inputs and outputs</h2>") < html.index(">Input files<") \
        < html.index(">Output files<")
    # a file: name and description in the row, its columns when opened; the column name first, its role below
    assert '<span class="epi-fl-name">input.parquet</span><span class="epi-fl-desc">One series. <span class="epi-io-hint">(at least 3 rows)</span></span>' in html
    assert '<code>column 3</code> <span class="epi-fl-opt">optional</span><span class="epi-fl-role">Extra predictor</span>' in html
    assert "Context. <span class=\"epi-io-hint\">(gaps allowed)</span>" in html
    assert '<code>y_q10</code><span class="epi-fl-role">10th percentile</span>' in html
    # a parameter: name, required, default and type in the row, its description when opened
    assert '<code>history_length</code><span class="epi-pl-req">required</span>' in html
    assert '<span class="epi-pl-val">&#34;mean&#34;</span>' in html or '<span class="epi-pl-val">"mean"</span>' in html
    assert "parameters · 1 required" in html and "data-epi-pl" not in html  # no toggle on a model
    assert "keys not listed here are rejected" in html and "history_length + prediction_offset &lt;= rows" in html
    assert '<i class="fa' not in html.split(">Inputs and outputs</h2>")[0].rsplit("<section", 1)[1]  # no icon in the heading
