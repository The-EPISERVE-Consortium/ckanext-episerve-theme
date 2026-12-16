"""The Overview of a model run, in the layout of the cards: Summary, Run at a glance, the results (the forecast or
simulation charts, drawn by the browser), Parameters, Data and Technical details.

Everything comes from the run's catalog entry, its FDO record at the version shown, its ``config.json`` and the
model card of the model that made it. Values the run does not record are left out, never filled in. Nothing here
imports CKAN.
"""

import json
import re
from datetime import datetime
from urllib.parse import parse_qs, urlencode, urlsplit

from .model_card import model_card

_QID = re.compile(r"Q\d+", re.IGNORECASE)
STATUS = {"success": ("Succeeded", "ok", "The run finished without errors."),
          "failed": ("Failed", "bad", "The run stopped with an error.")}
# Glance rows taken from config.json when the run has them: key -> (label, icon)
CONFIG_GLANCE = {
    "forecast": {"history_length": ("History", "fa-clock-rotate-left"),
                 "prediction_length": ("Forecast length", "fa-arrows-left-right")},
    "simulation": {"population": ("Population", "fa-users"), "days": ("Days", "fa-calendar-days"),
                   "replicates": ("Replicates", "fa-clone")},
}


def _json(value, default):
    try:
        value = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return default
    return value if isinstance(value, type(default)) else default


def _time(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _when(moment, seconds=False):
    """'17 Oct 2026, 22:23 UTC' (with seconds: '22:23:56 UTC')."""
    return f"{moment.day} {moment:%b %Y, %H:%M{':%S' if seconds else ''}} UTC" if moment else ""


def _duration(start, end):
    """'25 s', '3 min 5 s', '2 h 4 min'; '' when unknown."""
    if not start or not end or end < start:
        return ""
    total = round((end - start).total_seconds())
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min {secs} s" if minutes else f"{secs} s"


def _value(value, unit):
    """A config value with the card's unit: '10,000 persons', '3.9 days', '2.5'."""
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, int):
        text = f"{value:,}"
    elif isinstance(value, (float, str)):
        text = str(value)
    else:
        text = json.dumps(value, ensure_ascii=False)
    return f"{text} {unit}" if unit and unit != "1" and not isinstance(value, (bool, dict, list)) else text


def _inputs(extras, sources):
    """The files the run read: file name, the entry it belongs to (QID, title, version) and whether that entry is a
    benchmark."""
    titles = {s["qid"]: s for s in sources or []}
    inputs = []
    for url in _json(extras.get("input_sources"), []):
        parts = urlsplit(url if isinstance(url, str) else "")
        path = parts.path.split("/doip/retrieve/", 1)
        if len(path) != 2 or "/" not in path[1]:
            continue
        qid, file = path[1].split("/", 1)
        if not _QID.fullmatch(qid):
            continue
        qid = qid.upper()
        version = (parse_qs(parts.query).get("version") or [""])[0]
        source = titles.get(qid, {})
        inputs.append({"qid": qid, "file": file.rsplit("/", 1)[-1], "version": version, "version_short": version[:8],
                       "title": source.get("title") or qid, "benchmark": bool(source.get("benchmark"))})
    return inputs


def view(pkg, header, fdo, model_extras, config, commit=None):
    """What the Overview of a model run shows.

    Args:
        pkg: The run's CKAN package dict.
        header: run_header.header() with pinned links (title, model, sources, sql, model_snapshot).
        fdo: The run's FDO record at the version shown, or None.
        model_extras: Extras of the model's catalog entry (its model card), or {}.
        config: The run's config.json, or {}.
        commit: The run artifact version shown, or None.

    Returns:
        dict with ``kind`` ('forecast' or 'simulation'), ``status``, ``model``, ``inputs``, ``benchmark`` (the
        benchmark whose input file the run read, else None), ``glance``, ``parameters``, ``config_url`` (the
        run's config.json, '' if it is not a resource), ``sql``, ``outputs``, ``technical``, ``failed`` and ``log``
        (a failed run's run.log among ``outputs``, else None).
    """
    extras = {e.get("key"): e.get("value") for e in pkg.get("extras") or [] if isinstance(e, dict)}
    card = model_card(model_extras or {}) or {}
    kind = "simulation" if card.get("kind") == "simulation" else "forecast"
    config = config if isinstance(config, dict) else {}
    prov = (fdo or {}).get("provenance") or {}
    start, end = _time(prov.get("prov:startedAtTime")), _time(prov.get("prov:endedAtTime"))
    snapshot = (header or {}).get("model_snapshot") or {}
    status = STATUS.get(extras.get("status"))

    model_name = (header or {}).get("model") or extras.get("model") or ""
    model = {"name": model_name.rsplit("__", 1)[-1], "full": model_name, "qid": (header or {}).get("model_qid"),
             "version": (header or {}).get("model_version"), "tag": snapshot.get("tag") or extras.get("docker_tag") or ""}
    if re.fullmatch(r"[0-9a-f]{64}", model["tag"]):
        model["tag"] = ""  # a digest, shown in Technical details

    sources = (header or {}).get("sources") or []
    # older runs record only the entries they read (input_dataset_qids), not the files
    inputs = _inputs(extras, sources) or [
        {"qid": src["qid"], "file": "", "version": src.get("version") or "", "version_short": (src.get("version") or "")[:8],
         "title": src.get("title") or src["qid"], "benchmark": bool(src.get("benchmark"))} for src in sources]
    benchmark = inputs[0] if len(inputs) == 1 and inputs[0]["benchmark"] and inputs[0]["file"] == "input.parquet" else None

    # Parameters: every parameter of the card the run set, then the defaults it ran with; keys the card does not
    # declare at the end, without a description. ``default``: the run did not set it; ``changed``: the run set a value
    # other than the card's default (``model_default`` shows that default).
    specs = {p["name"]: p for p in card.get("parameters") or []}
    raw = _json(model_extras.get("model_parameters"), {}) if model_extras else {}
    units = {k: (v or {}).get("unit", "") for k, v in (raw.get("properties") or {}).items() if isinstance(v, dict)}
    parameters = []
    for name, spec in specs.items():
        has_default = spec.get("default") not in ("", None)
        default = json.loads(spec["default"]) if has_default else None
        if name in config:
            changed = has_default and config[name] != default
            parameters.append({"name": name, "value": _value(config[name], units.get(name)), "default": False,
                               "changed": changed, "model_default": _value(default, units.get(name)) if changed else "",
                               "description": spec.get("description", "")})
        elif has_default:
            parameters.append({"name": name, "value": _value(default, units.get(name)), "default": True,
                               "changed": False, "model_default": "", "description": spec.get("description", "")})
    parameters += [{"name": k, "value": _value(v, ""), "default": False, "changed": False, "model_default": "",
                    "description": ""} for k, v in config.items() if k not in specs]

    glance = [{"icon": icon, "label": label, "value": _value(config[key], units.get(key))}
              for key, (label, icon) in CONFIG_GLANCE[kind].items() if key in config]

    # the run's files among its resources: name -> resource (an output file is under output/, the first one wins)
    resources = {}
    for r in sorted(pkg.get("resources") or [], key=lambda r: "/output/" not in str(r.get("url") or "")):
        resources.setdefault(str(r.get("url") or "").split("?")[0].rsplit("/", 1)[-1], r)
    names = set(resources)
    outputs = [dict(f) for f in card.get("outputs") or [] if f.get("file") in names]
    for f in outputs:
        for c in f.get("columns") or []:
            if not c.get("description") and c.get("role", "").startswith("quantile "):
                c["description"] = f"The forecast's {c['role_label']}: the value stays below it with this probability."
            elif not c.get("description") and c.get("role") == "time":
                c["description"] = "The date of the forecast step, named like the date column of the input."
    if "run.log" in names:
        outputs.append({"file": "run.log", "description": "What the model printed while it ran.", "notes": "",
                        "columns": []})
    # each output links its resource page (preview) and its file (download); a forecast opens predictions.tsv
    for f in outputs:
        res = resources.get(f["file"]) or {}
        f.update(resource_id=res.get("id") or "", url=res.get("url") or "",
                 open=kind == "forecast" and f["file"] == "predictions.tsv")
    config_url = str((resources.get("config.json") or {}).get("url") or "").split("?")[0]
    if config_url and commit:
        config_url += "?" + urlencode({"version": commit})

    agent = prov.get("prov:wasAssociatedWith") if isinstance(prov.get("prov:wasAssociatedWith"), dict) else {}
    image = agent.get("@id") or snapshot.get("image") or ""
    technical = []
    if image:
        technical.append({"icon": "fa-box", "label": "Container", "value": image.rsplit("/", 1)[-1], "full": image})
    if snapshot.get("source_revision"):
        technical.append({"icon": "fa-code-branch", "label": "Source revision", "value": snapshot["source_revision"][:8],
                          "full": snapshot["source_revision"]})
    if start:
        technical.append({"icon": "fa-play", "label": "Started", "value": _when(start, True)})
    if end:
        technical.append({"icon": "fa-flag-checkered", "label": "Ended", "value": _when(end, True)})
    if commit:
        technical.append({"icon": "fa-code-commit", "label": "Run artifact version", "value": commit[:12], "full": commit})
    files = [n for n in ("ro-crate-metadata.json", "config.json", "config_prefect.json") if n in names]
    if files:
        technical.append({"icon": "fa-file-code", "label": "Recorded files", "value": ", ".join(files)})

    return {"kind": kind, "status": {"label": status[0], "style": status[1], "hint": status[2]} if status else None,
            "model": model, "inputs": inputs, "benchmark": benchmark,
            "started": _when(start), "duration": _duration(start, end), "glance": glance,
            "parameters": parameters, "config_url": config_url, "sql": (header or {}).get("sql") or [],
            "outputs": outputs,
            "failed": extras.get("status") == "failed",
            "log": next((f for f in outputs if f["file"] == "run.log"), None)
                   if extras.get("status") == "failed" else None,
            "technical": technical}
