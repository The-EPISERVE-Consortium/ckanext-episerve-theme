"""Turn the model card extras of a CKAN model entry into rows for the "Overview" tab of a model.

The sync flow (workflow-prefect__sync-lakefs-ckan) stores each section of a model's card
(spec model-card v1 of episerve_specs) as a JSON extra: model_task, model_parameters,
model_inputs, model_outputs, model_resources, model_documentation, plus model_card_valid
and model_card_validation. Nothing here imports CKAN, so it can be tested on its own.
Every function tolerates a missing or malformed section: the tab shows what is there.
The task section is not shown as such: for readers it repeats the other sections, and it is
meant for programs (e.g. parameterRoles). Only its type (forecast or simulation) is used,
for the label of the model and the words for its output columns.
"""

import json

SECTIONS = ("task", "parameters", "inputs", "outputs", "resources", "documentation")
CARD_EXTRAS = {f"model_{s}" for s in SECTIONS} | {"model_card_valid", "model_card_validation"}


def _json(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


def _text(value) -> str:
    """A value as shown on the page: JSON-ish for lists and booleans, plain otherwise."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(_text(v) for v in value)
    if isinstance(value, (dict,)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _quoted(values) -> str:
    return ", ".join(json.dumps(v, ensure_ascii=False) for v in values)


def param_type(spec: dict) -> str:
    """E.g. "integer (steps)", "string or null"."""
    types = spec.get("type")
    text = " or ".join(types) if isinstance(types, list) else (types or "any")
    return f"{text} ({spec['unit']})" if spec.get("unit") else text


def param_range(spec: dict) -> str:
    """The allowed values: "1 – 512", "≥ 3", "one of …", length or pattern limits; "" when unrestricted."""
    if "enum" in spec and isinstance(spec["enum"], list):
        return "one of " + _quoted(spec["enum"])
    parts = []
    low = ("≥", spec["minimum"]) if "minimum" in spec else (">", spec["exclusiveMinimum"]) if "exclusiveMinimum" in spec else None
    high = ("≤", spec["maximum"]) if "maximum" in spec else ("<", spec["exclusiveMaximum"]) if "exclusiveMaximum" in spec else None
    if low and high and low[0] == "≥" and high[0] == "≤":
        parts.append(f"{_text(low[1])} – {_text(high[1])}")
    else:
        parts += [f"{bound[0]} {_text(bound[1])}" for bound in (low, high) if bound]
    if "multipleOf" in spec:
        parts.append(f"multiple of {_text(spec['multipleOf'])}")
    if "minLength" in spec or "maxLength" in spec:
        parts.append(f"length {_text(spec.get('minLength', 0))} – {_text(spec.get('maxLength', '…'))}")
    if "pattern" in spec:
        parts.append(f"matches {spec['pattern']}")
    return ", ".join(parts)


def pathogen_link(spec: dict) -> dict | None:
    """The pathogen card parameter that supplies a model parameter (pathogenParameter), or None."""
    link = spec.get("pathogenParameter")
    if not isinstance(link, dict) or not isinstance(link.get("parameter"), str):
        return None
    details = [link[k] for k in ("statistic", "reproductionType") if isinstance(link.get(k), str)]
    return {"parameter": link["parameter"], "details": ", ".join(details)}


def parameter_rows(parameters) -> list[dict]:
    if not isinstance(parameters, dict) or not isinstance(parameters.get("properties"), dict):
        return []
    required = set(parameters.get("required") or [])
    rows = []
    for name, spec in parameters["properties"].items():
        spec = spec if isinstance(spec, dict) else {}
        rows.append({
            "name": name,
            "required": name in required,
            "type": param_type(spec),
            "default": json.dumps(spec["default"], ensure_ascii=False) if "default" in spec else "",
            "range": param_range(spec),
            "description": spec.get("description") or spec.get("title") or "",
            "examples": _quoted(spec["examples"]) if isinstance(spec.get("examples"), list) else "",
            "pathogen": pathogen_link(spec),
        })
    return rows


# Plain words for the column roles of spec model-card v1; a role without one is shown as its code.
INPUT_ROLES = {
    "time": "Time axis",
    "target": "Series to forecast",
    "group": "Splits the data into separate series",
    "covariate": "Extra predictor",
    "filter": "Selects the rows used",
    "other": "Other",
}
OUTPUT_ROLES = {
    "time": "Time of the forecast step",
    "group": "Series the row belongs to",
    "mean": "Mean forecast",
    "median": "Median forecast",
    "point": "Point forecast",
    "quantile": "Quantile of the forecast",
    "sample": "One simulated outcome",
    "other": "Other",
}
# The same roles in the words of a simulation model, and the roles only simulation models use.
SIMULATION_OUTPUT_ROLES = {
    "time": "Time step of the simulation",
    "group": "Series the row belongs to",
    "mean": "Mean over the runs",
    "median": "Median over the runs",
    "point": "Value",
    "quantile": "Quantile over the runs",
    "sample": "One simulated outcome",
    "replicate": "Number of the run",
    "state": "Number in a compartment",
    "flow": "Transitions during the time step",
    "other": "Other",
}
KINDS = {"forecast": "Forecast model", "simulation": "Simulation model"}


def _ordinal(number) -> str:
    """10 -> "10th", 2.5 -> "2.5th", 1 -> "1st"."""
    if isinstance(number, float) and number.is_integer():
        number = int(number)
    if isinstance(number, int) and number % 100 not in (11, 12, 13):
        return f"{number}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th') }"
    return f"{number}th"


def _percentile(level) -> str:
    """0.1 -> "10th percentile"."""
    if not isinstance(level, (int, float)) or isinstance(level, bool):
        return ""
    return f"{_ordinal(round(level * 100, 6))} percentile"


def _input_column(col: dict) -> dict:
    notes = []
    if col.get("nullable"):
        notes.append("gaps allowed")
    if col.get("required") is False:
        notes.append("optional")
    if isinstance(col.get("requiredValues"), list):
        notes.append("must contain " + _quoted(col["requiredValues"]))
    if isinstance(col.get("values"), list):
        notes.append("values " + _quoted(col["values"]))
    return {
        "where": col["name"] if col.get("name") else (f"column {col['position'] + 1}" if isinstance(col.get("position"), int) else ""),
        "role": col.get("role", ""),
        "role_label": INPUT_ROLES.get(col.get("role"), ""),
        "type": _text(col.get("type")),
        "notes": "; ".join(notes),
        "description": col.get("description", ""),
    }


def _output_column(col: dict, labels: dict = OUTPUT_ROLES) -> dict:
    if col.get("name"):
        name = col["name"]
    elif isinstance(col.get("nameFrom"), dict):
        name = f"<{col['nameFrom'].get('inputRole', '?')} column>{col['nameFrom'].get('suffix', '')}"
    else:
        name = ""
    role = col.get("role", "")
    label = labels.get(role, "")
    if role == "quantile" and _percentile(col.get("level")):
        label = _percentile(col.get("level"))
        role = f"quantile {_text(col['level'])}"
    return {"where": name, "role": role, "role_label": label, "type": _text(col.get("type")),
            "notes": "optional" if col.get("required") is False else "", "description": col.get("description", "")}


def file_rows(files, output: bool = False, simulation: bool = False) -> list[dict]:
    if not isinstance(files, list):
        return []
    rows = []
    for f in files:
        if not isinstance(f, dict):
            continue
        columns = [c for c in f.get("columns") or [] if isinstance(c, dict)]
        notes = []
        if f.get("required") is False:
            notes.append("optional file")
        if "minRows" in f:
            notes.append(f"at least {_text(f['minRows'])} rows")
        if not output and f.get("additionalColumns") is False:
            notes.append("no further columns")
        rows.append({
            "file": f.get("file", ""),
            "format": f.get("format", ""),
            "description": f.get("description", ""),
            "notes": "; ".join(notes),
            "columns": [_output_column(c, SIMULATION_OUTPUT_ROLES if simulation else OUTPUT_ROLES) if output
                        else _input_column(c) for c in columns],
        })
    return rows


# The documentation section, shown as "Model at a glance": label and icon of each field, in this order.
_DOC_FIELDS = {"method": ("Method", "fa-gear"), "intendedUse": ("Intended use", "fa-bullseye"),
               "limitations": ("Limitations", "fa-triangle-exclamation"), "trainingData": ("Training data", "fa-database")}


_FREQUENCIES = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly", "any": "Any (taken from the data)"}


def _runtime(seconds) -> str:
    """7200 -> "about 2 h", 90 -> "about 2 min"."""
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds <= 0:
        return ""
    if seconds >= 3600:
        return f"about {_text(round(seconds / 3600, 1)).removesuffix('.0')} h"
    return f"about {max(1, round(seconds / 60))} min"


def _compute(resources: dict) -> str:
    """E.g. "8 CPUs, 24Gi memory, no GPU, internet access"."""
    parts = []
    if resources.get("cpu") not in (None, ""):
        parts.append(f"{_text(resources['cpu'])} CPU{'' if str(resources['cpu']) == '1' else 's'}")
    if resources.get("memory") not in (None, ""):
        parts.append(f"{_text(resources['memory'])} memory")
    gpu = resources.get("gpu")
    if isinstance(gpu, (int, float)) and not isinstance(gpu, bool):
        parts.append("no GPU" if gpu == 0 else f"{_text(gpu)} GPU{'' if gpu == 1 else 's'}")
    if resources.get("network") is True:
        parts.append("internet access")
    return ", ".join(parts)


def capabilities(task: dict, resources: dict) -> list[dict]:
    """The facts at the top of "Model at a glance", from the card's structured fields only (never from its texts).

    Each item has ``icon``, ``label``, ``value`` and ``muted`` (True for something the model cannot do); items
    without a value are left out.
    """
    items = []
    if task.get("type") == "simulation":
        runs = {True: "stochastic", False: "deterministic"}.get(task.get("stochastic"))
        items.append(("fa-diagram-project", "Task", "Simulation" + (f" · {runs}" if runs else ""), False))
    elif task.get("type") == "forecast":
        kind = {True: "probabilistic", False: "point"}.get(task.get("probabilistic"))
        items.append(("fa-chart-area", "Task", "Forecast" + (f" · {kind}" if kind else ""), False))
        horizon = task.get("maxHorizon")
        if isinstance(horizon, int) and not isinstance(horizon, bool):
            items.append(("fa-arrows-left-right", "Max. horizon", f"{horizon:,} step{'' if horizon == 1 else 's'}", False))
        items.append(("fa-calendar-days", "Time step", _FREQUENCIES.get(task.get("frequency"), ""), False))
        items.append(("fa-layer-group", "Covariates", "Supported" if task.get("covariates") else "Not supported",
                      not task.get("covariates")))
    gpu = resources.get("gpu")
    execution = []
    if isinstance(gpu, (int, float)) and not isinstance(gpu, bool):
        execution.append("CPU only" if gpu == 0 else f"{_text(gpu)} GPU{'' if gpu == 1 else 's'}")
    if resources.get("network") is True:
        execution.append("internet")
    items.append(("fa-microchip", "Execution", " · ".join(execution), False))
    items.append(("fa-clock", "Runtime", _runtime(resources.get("typicalRuntimeSeconds")), False))
    return [{"icon": i, "label": l, "value": v, "muted": m} for i, l, v, m in items if v]


def glance(documentation: dict) -> list[dict]:
    """The texts of "Model at a glance": the card's documentation, in a fixed order."""
    return [{"icon": icon, "label": label, "value": _text(documentation[key])}
            for key, (label, icon) in _DOC_FIELDS.items() if documentation.get(key) not in (None, "")]


def technical(parameters: list[dict], resources: dict, image: str, tag: str) -> list[dict]:
    """The rows of "Technical details": what a run of the model needs; rows without a value are left out.

    What the model can do (task, horizon, time step, covariates, runtime) is in "Model at a glance".
    """
    rows = []
    if parameters:
        required = sum(1 for p in parameters if p["required"])
        rows.append(("fa-sliders", "Parameters", f"{len(parameters)}" + (f" ({required} required)" if required else "")))
    rows.append(("fa-microchip", "Compute", _compute(resources)))
    rows.append(("fa-box", "Container", f"{image}:{tag}" if image and tag else image or ""))
    rows = [{"icon": icon, "label": label, "value": value} for icon, label, value in rows if value]
    if rows and rows[-1]["label"] == "Container":
        # the image's name repeats the model's; the registry path is in the tooltip
        rows[-1]["full"] = rows[-1]["value"]
        rows[-1]["value"] = rows[-1]["value"].rsplit("/", 1)[-1]
    return rows


def model_card(extras) -> dict | None:
    """Everything the model's "Overview" tab shows, or None when the entry has no card extras.

    ``extras`` is CKAN's list of ``{"key", "value"}`` dicts (or a plain dict).
    """
    if isinstance(extras, list):
        extras = {e.get("key"): e.get("value") for e in extras if isinstance(e, dict)}
    extras = extras or {}
    if not any(k in extras for k in CARD_EXTRAS):
        return None
    sections = {s: _json(extras.get(f"model_{s}")) for s in SECTIONS}
    validation = _json(extras.get("model_card_validation")) or {}
    issues = [i for i in validation.get("issues") or [] if isinstance(i, dict)]
    valid = {"true": True, "false": False}.get(str(extras.get("model_card_valid", "")).lower())
    parameters = sections["parameters"] if isinstance(sections["parameters"], dict) else {}
    documentation = sections["documentation"] if isinstance(sections["documentation"], dict) else {}
    refs = documentation.get("references")
    task = sections["task"] if isinstance(sections["task"], dict) else {}
    kind = task.get("type") if task.get("type") in KINDS else None
    resources = sections["resources"] if isinstance(sections["resources"], dict) else {}
    params = parameter_rows(parameters)
    return {
        "kind": kind,
        "kind_label": KINDS.get(kind, ""),
        "valid": valid,
        "errors": [i for i in issues if i.get("severity") == "error"],
        "warnings": [i for i in issues if i.get("severity") == "warning"],
        "parameters": params,
        "technical": technical(params, resources, extras.get("docker_image") or "", extras.get("docker_tag") or ""),
        "capabilities": capabilities(task, resources),
        "unknown_keys_rejected": parameters.get("additionalProperties") is False,
        "rules": [r for r in parameters.get("rules") or [] if isinstance(r, str)],
        "inputs": file_rows(sections["inputs"]),
        "outputs": file_rows(sections["outputs"], output=True, simulation=kind == "simulation"),
        "documentation": glance(documentation),
        "references": [r for r in (refs if isinstance(refs, list) else []) if isinstance(r, str)],
    }
