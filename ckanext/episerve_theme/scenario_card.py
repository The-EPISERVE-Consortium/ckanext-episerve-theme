"""The "Overview" tab of a scenario card: turn a scenario card, as the API returns it, into rows for the page.

The page asks ``/scenario-card-view/<QID>`` (plugin.py), which fetches ``GET /scenario-cards/{qid}`` from the
API server inside the cluster and renders ``view(...)``. A card is written by hand and may be invalid: every
function tolerates a missing or malformed value. A value taken from a pathogen card links to that card's entry
at the pinned commit, to the record. Nothing here imports CKAN, so it can be tested on its own.
"""

import re
from urllib.parse import quote

from ckanext.episerve_theme.pathogen_card import DEFINITIONS, _dict, _dicts, _distribution, _estimate, _name, _text

_QID = re.compile(r"[Qq]\d{6,}")
_COMMIT = re.compile(r"[0-9a-f]{64}")
_RECORD = re.compile(r"ev-\d+")
GROUP = "type-scenario-card"
DATASET_TYPE = "scenario-card"
# Extras of the CKAN entry that are only for programs; the "Additional Info" tab leaves them out.
from .card_versions import status_of, versions_view

HIDDEN_EXTRAS = {"card_releases", "unpublished_changes", "card_checksum", "fdo_checksum", "scenario_card_valid", "scenario_card_validation"}
PURPOSES = {
    "decision_making": "Decision making",
    "sensitivity_analysis": "Sensitivity analysis",
    "situational_awareness": "Situational awareness",
    "horizon_scanning": "Horizon scanning",
    "forecasting": "Forecasting",
    "value_of_information": "Value of information",
}
SCHEMES = {"ags": "AGS", "nuts": "NUTS", "iso3166": "ISO 3166"}


def qid_for(pkg: dict) -> str | None:
    """The QID of a scenario card entry, or None for any other entry."""
    extras = {e.get("key"): e.get("value") for e in pkg.get("extras") or [] if isinstance(e, dict)}
    is_card = extras.get("dataset_type") == DATASET_TYPE or any(
        (g or {}).get("name") == GROUP for g in pkg.get("groups") or [])
    name = pkg.get("name") or ""
    return name.upper() if is_card and _QID.fullmatch(name) else None


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _percent(value) -> str:
    number = _number(value)
    return "" if number is None else f"{number * 100:.4g}%"


def _pinned(pathogen: dict, releases: list | None = None) -> dict | None:
    """The pathogen card the scenario pins, with a link to its catalog entry at the pinned commit.

    ``version`` is the pinned release (``""`` for a pin made before releases existed); ``published`` is the day
    it was published, read from the pathogen card's ``releases`` (``""`` when they are not known).
    """
    card = _dict(pathogen.get("card"))
    qid, commit = _text(card.get("qid")), _text(card.get("commit"))
    if not _QID.fullmatch(qid):
        return None
    url = f"/dataset/{qid.lower()}" + (f"?version={commit}" if _COMMIT.fullmatch(commit) else "")
    version = _text(card.get("version"))
    release = next((r for r in _dicts(releases) if commit and _text(r.get("commit")) == commit), {})
    return {"qid": qid.upper(), "commit": commit, "sha256": _text(card.get("sha256")), "url": url,
            "version": version or _text(release.get("version")), "published": _text(release.get("published_at"))[:10]}


def pinned_qid(answer: dict) -> str:
    """The QID of the pathogen card the scenario card in ``answer`` pins; ``""`` when there is none."""
    pinned = _pinned(_dict(_dict(answer.get("card")).get("pathogen")))
    return pinned["qid"] if pinned else ""


_SHORT = 150


def _assumption(text: str) -> dict:
    """An assumption; a long one has a short form (cut at a word) to show first, the whole text on request."""
    if len(text) <= _SHORT + 40:
        return {"text": text, "short": ""}
    cut = text[:_SHORT].rsplit(" ", 1)[0].rstrip(" ,;:(")
    return {"text": text, "short": cut + " …"}


def _paragraphs(text: str) -> list[str]:
    """Text split at blank lines."""
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def _record_source(record: dict) -> dict:
    """Where a resolved record comes from: the DOI, and the country and period it describes."""
    doi = _text(record.get("doi"))
    context = _dict(record.get("context"))
    period = "–".join(p for p in (_text(context.get("start_date")), _text(context.get("end_date"))) if p)
    return {"doi": doi, "doi_url": f"https://doi.org/{quote(doi, safe='/()')}" if doi else None,
            "where": ", ".join(p for p in (_text(context.get("country")), period) if p)}


def _parameters(pathogen: dict, pinned: dict | None, resolved: dict | None = None) -> list[dict]:
    rows = []
    for key, value in _dict(pathogen.get("parameters")).items():
        value = _dict(value)
        row = {"key": key, "parameter": _name(key), "definition": DEFINITIONS.get(key, ""),
               "type": _text(value.get("type")), "record": "", "record_url": None,
               "estimate": [], "distribution": "", "source": "", "resolved": False, "not_found": False,
               "doi": "", "doi_url": None, "where": "", "flag": ""}
        if row["type"] == "record":
            record = _text(value.get("record"))
            row["record"] = record
            if pinned and _RECORD.fullmatch(record):
                row["record_url"] = f"{pinned['url']}#{quote(record)}"
            found = _dict(_dict(resolved).get(key))
            if found.get("found") is False:
                row["not_found"] = True
            elif found:
                row["resolved"] = True
                row["estimate"] = _estimate(found)
                kind = _text(found.get("reproduction_type"))
                if kind:
                    row["estimate"].append(kind)
                row["distribution"] = _distribution(_dict(found.get("distribution")))
                row.update(_record_source(found))
                if _text(found.get("excluded_reason")):
                    row["flag"] = f"excluded: {_text(found.get('excluded_reason'))}"
                elif _text(found.get("superseded_by")):
                    row["flag"] = f"superseded by {_text(found.get('superseded_by'))}"
        else:
            row["estimate"] = _estimate(value)
            kind = _text(value.get("reproduction_type"))
            if kind:
                row["estimate"].append(kind)
            row["distribution"] = _distribution(_dict(value.get("distribution")))
            row["source"] = _text(value.get("source"))
        rows.append(row)
    return rows


def _population(population: dict) -> dict:
    """The count, the age groups with their shares, and the initial fraction of each state (per age group)."""
    bounds = [b for b in population.get("age_groups") or [] if _number(b) is not None] \
        if isinstance(population.get("age_groups"), list) else []
    shares = population.get("age_shares") if isinstance(population.get("age_shares"), list) else []
    labels = []
    for n, lower in enumerate(bounds):
        upper = bounds[n + 1] if n + 1 < len(bounds) else None
        labels.append(f"{_text(lower)}–{_text(upper - 1)}" if upper is not None and upper == int(upper)
                      else f"{_text(lower)}+")
    groups = [{"label": label, "share": _percent(shares[n]) if n < len(shares) else ""}
              for n, label in enumerate(labels)]
    states = []
    for state, fraction in _dict(population.get("initial")).items():
        values = fraction if isinstance(fraction, list) else [fraction]
        states.append({"state": _name(state), "fractions": [_percent(v) for v in values],
                       "by_group": isinstance(fraction, list)})
    names = {"infection": "Protection against infection", "severe_disease": "Protection against severe disease"}
    protection = []
    for kind, fraction in _dict(population.get("protection")).items():
        values = fraction if isinstance(fraction, list) else [fraction]
        protection.append({"state": names.get(kind, _name(kind)), "fractions": [_percent(v) for v in values],
                           "by_group": isinstance(fraction, list)})
    count = _number(population.get("count"))
    return {"count": f"{int(count):,}".replace(",", " ") if count is not None else "",
            "groups": groups, "states": states, "protection": protection,
            "vaccination": _vaccination(_dict(population.get("vaccination")), names)}


def _vaccination(vaccination: dict, kinds: dict) -> dict | None:
    """Coverage and effectiveness of each vaccination level, one row each (per age group where given so)."""
    rows = []
    for level in vaccination.get("status") or []:
        level = _dict(level)
        name = _name(_text(level.get("name")))
        vaccine = _text(level.get("vaccine"))
        label = f"{name} ({vaccine})" if vaccine else name
        entries = [(f"{label}: coverage", level.get("coverage"))]
        entries += [(f"{label}: {kinds.get(kind, _name(kind)).lower().replace('protection', 'effectiveness')}", value)
                    for kind, value in _dict(level.get("effectiveness")).items()]
        for text, value in entries:
            values = value if isinstance(value, list) else [value]
            rows.append({"state": text, "fractions": [_percent(v) for v in values], "by_group": isinstance(value, list)})
    if not rows:
        return None
    return {"rows": rows, "as_of": _text(vaccination.get("as_of")), "source": _text(vaccination.get("source"))}


def _document(document: dict, card_document: dict, doip_url: str, version: str) -> dict | None:
    """The PDF of the card: its title, its link (the component on DOIP, at this version) and the preview image
    (the API's), or None. Without a DOIP link the page shows the preview without a link."""
    component = _text(card_document.get("component"))
    url = f"{doip_url.rstrip('/')}/{component}" + (f"?version={version}" if version else "") \
        if component and doip_url.startswith("https://") else ""
    preview = _text(document.get("preview_url"))
    preview = preview if preview.startswith(("https://", "http://")) else ""
    if not url and not preview:
        return None
    return {"title": _text(document.get("title")) or _text(card_document.get("title")), "url": url,
            "preview_url": preview}


# "Scenario at a glance": label of the identity row -> Font Awesome 6 icon
GLANCE = [("Location", "fa-location-dot"), ("Start (t₀)", "fa-calendar-day"),
          ("Purpose", "fa-compass"), ("Pathogen", "fa-virus"), ("NCBI Taxonomy ID", "fa-dna"),
          ("ICD-11", "fa-notes-medical")]


def view(answer, pathogen_releases: list | None = None) -> dict | None:
    """What the tab shows of the API's answer; None when it holds no card.

    ``pathogen_releases`` are the ``releases`` of the pinned pathogen card (they give the pin its publication date).
    """
    if not isinstance(answer, dict) or not isinstance(answer.get("card"), dict) or not answer["card"]:
        return None
    card = answer["card"]
    scenario, pathogen = _dict(card.get("scenario")), _dict(card.get("pathogen"))
    pinned = _pinned(pathogen, pathogen_releases)
    location = _dict(scenario.get("location"))
    place = name = _text(location.get("name"))
    code = _text(location.get("code"))
    if code:
        code = f"{SCHEMES.get(_text(location.get('scheme')), _text(location.get('scheme')))} {code}".strip()
        place = f"{place} ({code})" if place else code
    purpose = _text(scenario.get("purpose"))
    rows = [
        ("Name", _text(scenario.get("name"))),
        ("Identifier", _text(scenario.get("id"))),
        ("Start (t₀)", _text(scenario.get("start_date"))),
        ("Data until", _text(scenario.get("data_cutoff"))),
        ("Purpose", PURPOSES.get(purpose, purpose)),
        ("Location", place),
        ("Pathogen", " · ".join(v for v in (_text(pathogen.get("name")) or _text(answer.get("pathogen")),
                                             _text(pathogen.get("subtype")).capitalize()) if v)),
        ("NCBI Taxonomy ID", _text(pathogen.get("ncbi_taxon"))),
        ("ICD-11", _text(pathogen.get("disease_icd11"))),
    ]
    issues = _dicts(answer.get("issues"))
    identity = dict(row for row in rows if row[1])
    population = _population(_dict(card.get("population")))
    # the location by its name only; the code (ISO 3166, AGS, NUTS) only when there is no name
    glance = [{"icon": icon, "label": label, "value": name if label == "Location" and name else identity[label]}
              for label, icon in GLANCE if label in identity]
    return {
        "status": status_of(answer),
        **versions_view(answer),
        "valid": answer.get("valid") is True,
        "checked": answer.get("pathogen_card_checked") is True,
        "version": _text(answer.get("version")),
        "card_version": _text(answer.get("card_version")) or _text(_dict(card.get("card")).get("card_version")),
        "description": _paragraphs(_text(scenario.get("description"))),
        "notes": _paragraphs(_text(scenario.get("notes"))),
        "document": _document(_dict(answer.get("document")), _dict(scenario.get("document")),
                              _text(answer.get("doip_url")), _text(answer.get("version"))),
        "identity": [row for row in rows if row[1]],
        "assumptions": [_assumption(_text(a)) for a in scenario.get("assumptions") or [] if _text(a)]
        if isinstance(scenario.get("assumptions"), list) else [],
        "pinned": pinned,
        "parameters": _parameters(pathogen, pinned, _dict(answer.get("resolved"))),
        "population": population,
        "glance": glance,
        **{f"{severity}s": [{"path": _text(i.get("path")), "message": _text(i.get("message"))}
                            for i in issues if i.get("severity") == severity]
           for severity in ("error", "warning")},
    }
