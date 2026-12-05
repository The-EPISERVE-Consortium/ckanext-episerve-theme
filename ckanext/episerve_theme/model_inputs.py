"""The "Model inputs" tab of a pathogen card: what the card gives a compartmental model (SIR, SEIR).

The page asks ``/model-inputs-view/<QID>`` (plugin.py), which fetches ``GET /pathogen-cards/{qid}/model-parameters``
and ``…/model-parameters/{formalism}`` for each formalism from the API server and renders ``view(...)``. Only what
the API derives from the card is shown; nothing is computed here. Nothing here imports CKAN.
"""

import re

from ckanext.episerve_theme.pathogen_card import _context, _dict, _dicts, _name, _source, _text, DEFINITIONS

STATUS = {
    "ready_from_evidence": ("ready", "One usable estimate"),
    "ambiguous": ("choice", "Several usable estimates; choose one"),
    "invalid": ("invalid", "Estimates exist, none usable"),
    "missing": ("missing", "No estimate in the card"),
}
LABELS = {css: label for css, label in STATUS.values()}
SYMBOLS = {"beta": "β", "sigma": "σ", "gamma": "γ"}


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _format(value, unit: str = "") -> str:
    number = _number(value)
    if number is None:
        return ""
    text = f"{number:.4g}"
    return text + (" days" if unit == "days" else "")


def _anchor(*parts: str) -> str:
    return "epi-mi-" + "-".join(re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-") or "x" for p in parts)


def _formula(formula: str) -> str:
    for name, symbol in SYMBOLS.items():
        formula = formula.replace(name, symbol)
    return formula


def _input_name(item: dict) -> str:
    """Basic reproduction number, Latent period, ..."""
    name, kind = _name(_text(item.get("parameter"))), _text(item.get("reproduction_type"))
    return f"{kind.capitalize()} {name.lower()}" if kind else name


def _input_title(item: dict) -> str:
    """Tooltip of an input symbol: what it is and which records can fill it."""
    key = _text(item.get("parameter"))
    kind = _text(item.get("reproduction_type"))
    text = f"{_text(item.get('symbol'))}: {_input_name(item)}"
    if DEFINITIONS.get(key):
        text += f". {DEFINITIONS[key]}"
    unit = " in days" if _text(item.get("unit")) == "days" else ""
    of = f"records with reproduction_type {kind}" if kind else "records"
    return text + f" Taken from the card: the mean{unit} of {of} of the subtype."


def _formalism_title(name: str, inputs: list[dict], rates: list[dict]) -> str:
    """Tooltip of a formalism column: its compartments, the inputs it needs and the rates they give."""
    compartments = {"sir": "S → I → R", "seir": "S → E → I → R"}.get(name, "")
    needs = ", ".join(f"{_text(i.get('symbol'))} ({_input_name(i).lower()})" for i in inputs)
    text = f"{name.upper()} model" + (f": {compartments}" if compartments else "") + "."
    if needs:
        text += f" Needs {needs}."
    if rates:
        text += " Rates: " + "; ".join(f"{r['symbol']} = {r['formula']}" for r in rates) + "."
    return text


def _candidate(candidate: dict, unit: str) -> dict:
    """A record that matches an input; ``value`` is in the unit of the input."""
    record = _dict(candidate.get("record"))
    return {"id": _text(candidate.get("id")), "value": _format(candidate.get("value"), unit),
            "usable": candidate.get("usable") is True,
            "problems": [_text(p) for p in candidate.get("problems") or [] if _text(p)],
            "warnings": [_text(w) for w in candidate.get("warnings") or [] if _text(w)],
            "data_group": _text(candidate.get("data_group")),
            "kind": _text(record.get("reproduction_type")),
            "source": _source(_dict(record.get("source"))), "context": _context(_dict(record.get("context"))),
            "notes": _text(record.get("notes"))}


def _input(item: dict) -> dict:
    key = _text(item.get("parameter"))
    status = _text(item.get("status"))
    css, label = STATUS.get(status, ("missing", status))
    unit = _text(item.get("unit"))
    kind = _text(item.get("reproduction_type"))
    return {"key": key, "symbol": _text(item.get("symbol")),
            "label": _name(key) + (f" ({kind})" if kind else ""), "definition": DEFINITIONS.get(key, ""),
            "status": status, "css": css, "status_label": label, "unit": unit,
            "suggestion": _text(item.get("suggestion")), "value": _format(item.get("value"), unit),
            "warnings": [_text(w) for w in item.get("warnings") or [] if _text(w)],
            "candidates": [_candidate(c, unit) for c in _dicts(item.get("candidates"))]}


def _panel(formalism: dict, result: dict) -> dict:
    subtype = _text(result.get("subtype"))
    derived = _dict(result.get("derived"))
    rates = [{"symbol": SYMBOLS.get(r["name"], r["name"]), "formula": _formula(_text(r.get("formula"))),
              "value": _format(derived.get(r["name"]))}
             for r in _dicts(formalism.get("rates")) if _text(r.get("name"))]
    unused: dict = {}
    for record in _dicts(result.get("unused")):
        key = _text(record.get("parameter"))
        unused[key] = unused.get(key, 0) + 1
    return {"id": _anchor(_text(formalism.get("formalism")), subtype), "subtype": subtype,
            "subtype_label": _text(result.get("name")) or subtype,
            "formalism": _text(formalism.get("formalism")).upper(),
            "complete": result.get("complete") is True, "rates": rates,
            "inputs": [_input(i) for i in _dicts(result.get("parameters"))],
            "warnings": [_text(w) for w in result.get("warnings") or [] if _text(w)],
            "unused": [{"label": _name(k), "count": n} for k, n in unused.items()]}


def view(overview, details) -> dict | None:
    """What the tab shows; None when the overview holds no formalism.

    Args:
        overview: Answer of ``GET /pathogen-cards/{qid}/model-parameters``.
        details: Answer of ``GET …/model-parameters/{formalism}`` (all subtypes) by formalism name.
    """
    if not isinstance(overview, dict) or not _dicts(overview.get("formalisms")):
        return None
    formalisms, rows, panels = [], {}, []
    for formalism in _dicts(overview.get("formalisms")):
        name = _text(formalism.get("formalism"))
        if not name:
            continue
        inputs = _dicts(formalism.get("inputs"))
        rates = [{"symbol": SYMBOLS.get(_text(r.get("name")), _text(r.get("name"))),
                  "formula": _formula(_text(r.get("formula")))} for r in _dicts(formalism.get("rates"))]
        formalisms.append({
            "name": name, "label": name.upper(), "title": _formalism_title(name, inputs, rates),
            "inputs": [{"symbol": _text(i.get("symbol")), "label": _name(_text(i.get("parameter"))),
                        "title": _input_title(i)} for i in inputs],
            "rates": rates})
        symbols = {_text(i.get("parameter")): _text(i.get("symbol")) for i in inputs}
        for readiness in _dicts(formalism.get("subtypes")):
            subtype = _text(readiness.get("subtype"))
            row = rows.setdefault(subtype, {"subtype": subtype, "label": _text(readiness.get("name")) or subtype,
                                            "cells": []})
            states = []
            for key, css in (("ready", "ready"), ("ambiguous", "choice"), ("invalid", "invalid"),
                             ("missing", "missing")):
                for parameter in readiness.get(key) or []:
                    states.append((parameter, css))
            order = list(symbols)
            states.sort(key=lambda s: order.index(s[0]) if s[0] in order else len(order))
            row["cells"].append({"formalism": name, "target": _anchor(name, subtype),
                                 "complete": readiness.get("complete") is True,
                                 "inputs": [{"symbol": symbols.get(p, p), "css": css, "label": LABELS[css]}
                                            for p, css in states]})
        detail = _dict((details or {}).get(name))
        panels.extend(_panel(formalism, result) for result in _dicts(detail.get("subtypes")))
    return {"status": _text(overview.get("status")), "card_version": _text(overview.get("card_version")),
            "rules": _text(_dicts(overview.get("formalisms"))[0].get("rules")),
            "formalisms": formalisms, "rows": list(rows.values()), "panels": panels,
            "complete": sum(c["complete"] for r in rows.values() for c in r["cells"])}
