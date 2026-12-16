"""The shared header of every entry page: type pill, sub-category pill, status pill, one date, the title.

Everything comes from the CKAN package dict (groups and extras); nothing is fetched. Metadata the entry does not
have is left out, never filled in. Nothing here imports CKAN.
"""

import json
import re
from datetime import datetime

from .publication import TYPES as PUBLICATION_TYPES

# CKAN group -> type key, pill label, Font Awesome 6 icon. The icon file of a type is public/episerve_theme/icons/<key>.png.
TYPES = {
    "type-raw-data":       ("dataset",       "Dataset",       "fa-database"),
    "type-model":          ("model",         "Model",         "fa-cube"),
    "type-model-run":      ("model-run",     "Model run",     "fa-chart-line"),
    "type-benchmark-data": ("benchmark",     "Benchmark",     "fa-bullseye"),
    "type-pathogen-card":  ("pathogen-card", "Pathogen card", "fa-virus"),
    "type-scenario-card":  ("scenario-card", "Scenario card", "fa-layer-group"),
    "type-publication":    ("publication",   "Publication",   "fa-file-lines"),
}
# extra dataset_type -> group, for entries that are not (yet) in their type group
DATASET_TYPES = {"raw-data": "type-raw-data", "model": "type-model", "model-run": "type-model-run",
                 "benchmark-data": "type-benchmark-data", "pathogen-card": "type-pathogen-card",
                 "scenario-card": "type-scenario-card", "publication": "type-publication"}
MODEL_KINDS = {"forecast": "Forecast", "simulation": "Simulation"}
# value of the status extra -> (label, style of the pill)
STATUS = {"draft": ("Draft", "draft"), "success": ("Succeeded", "ok"), "failed": ("Failed", "bad")}
# the type pill says it already
TITLE_PREFIX = {"pathogen-card": "Pathogen card: ", "scenario-card": "Scenario card: "}
# The JSON link: the card file of a card type or the definition of a benchmark (a DOIP component), otherwise the FDO
# record itself (a publication has no component: its content is the profile of the record).
CARD_FILES = {"model": "model-card.json", "pathogen-card": "pathogen-card.json", "scenario-card": "scenario-card.json",
              "benchmark": "benchmark-definition.json"}
# The "Page guide" button: the page of the Resource Guide on the website for the entry's type
# (/guides/<type key>s/).
GUIDES_URL = "https://episerve.zib.de/guides/"
# The Schema link: the JSON Schema of what the JSON link shows (raw file of episerve_specs on GitHub).
SCHEMAS_URL = "https://raw.githubusercontent.com/The-EPISERVE-Consortium/episerve_specs/main/src/episerve_specs/specs/"
SCHEMAS = {"model": "model_card", "pathogen-card": "pathogen_card", "scenario-card": "scenario_card",
           "benchmark": "benchmark_definition"}
DOIP_URL = "https://doip.episerve.zib.de"


def result_noun(groups, search_facets=None, count=0):
    """What a search finds: 'benchmark', 'model run', ...; 'dataset' unless it is one type.

    Args:
        groups: The groups the search is filtered to.
        search_facets: The facets of the results; their group counts tell the type of a search without a type filter
            (e.g. all runs of one model).
        count: The number of results.
    """
    names = [g for g in groups or () if g in TYPES]
    if not names and count:
        items = ((search_facets or {}).get("groups") or {}).get("items") or ()
        names = [i["name"] for i in items if i.get("name") in TYPES and i.get("count") == count]
    types = [TYPES[g] for g in names]
    return types[0][1].lower() if len(types) == 1 else "dataset"


def is_draft_benchmark(pkg):
    """Whether the entry is a benchmark that is still a draft: it has its definition but no generated files yet."""
    extras = {e.get("key"): e.get("value") for e in pkg.get("extras") or [] if isinstance(e, dict)}
    return extras.get("benchmark_status") == "draft"


def _day(value):
    """'2026-12-08T12:56:36Z' -> '8 Dec 2026'; '' for anything unreadable."""
    try:
        day = datetime.fromisoformat(str(value)[:19])
    except (TypeError, ValueError):
        return ""
    return f"{day.day} {day:%b %Y}"


def _label(value):
    """'wastewater-surveillance' -> 'Wastewater surveillance'."""
    return (value or "").replace("-", " ").replace("_", " ").strip().capitalize()


def head(pkg, title, doip_url=DOIP_URL):
    """The header of one entry.

    Args:
        pkg: CKAN package dict.
        title: the title the page shows (for a model run the run header's title).
        doip_url: public URL of the DOIP server.

    Returns:
        dict with ``kind`` (type key, also the icon file name), ``label`` and ``icon`` of the type pill, ``subtype``
        (text of the second pill, or ''), ``status`` ({label, style} or None), ``date`` (the one date after the pills:
        the day of the last update, for a publication its year; '' if there is none) with ``date_prefix`` ("Updated"
        or '', translated in the template) and ``title`` (without the type prefix, and
        without "[draft]" when the status pill says so).
    """
    extras = {e.get("key"): e.get("value") for e in pkg.get("extras") or [] if isinstance(e, dict)}
    groups = [g.get("name") for g in pkg.get("groups") or [] if isinstance(g, dict)]
    group = next((g for g in groups if g in TYPES), DATASET_TYPES.get(extras.get("dataset_type"), "type-raw-data"))
    kind, label, icon = TYPES[group]
    subtype, status = "", None
    # the last change of the object itself (FDO "modified"), not of its catalog entry
    updated = extras.get("modified")

    if kind == "dataset":
        # surveillance, incidence, wastewater, ...; for the other types additional_type only repeats the type
        subtype = _label(extras.get("additional_type"))
    elif kind == "model":
        try:
            task = json.loads(extras.get("model_task") or "{}")
        except ValueError:
            task = {}
        subtype = MODEL_KINDS.get(task.get("type") if isinstance(task, dict) else None, "")
        # a model changes when its image is rebuilt
        updated = extras.get("docker_image_created") or updated
    elif kind == "model-run":
        status = extras.get("status")
        # a run never changes; its entry is made when the run has finished
        updated = updated or pkg.get("metadata_created")
    elif kind in ("pathogen-card", "scenario-card"):
        status = extras.get("card_status")
    elif kind == "benchmark":
        # only a draft is marked; whether a final benchmark is retired is in its Overview
        status = "draft" if is_draft_benchmark(pkg) else None
    elif kind == "publication":
        # Article, Preprint, Book chapter, ... (the labels of the Publication tab)
        subtype = PUBLICATION_TYPES.get(extras.get("publication_type") or "", _label(extras.get("publication_type")))

    if kind == "publication":
        date, date_prefix = (extras.get("year") or "").strip(), ""
    else:
        date, date_prefix = _day(updated), "Updated"

    status = {"label": STATUS[status][0], "style": STATUS[status][1]} if status in STATUS else None

    title = " ".join((title or "").split())
    prefix = TITLE_PREFIX.get(kind)
    if prefix and title.startswith(prefix):
        title = title[len(prefix):]
    if status and status["style"] == "draft":
        title = re.sub(r"\s*\[draft\]$", "", title, flags=re.I)
    if kind in ("pathogen-card", "scenario-card"):
        # the Summary of the card shows it
        status = None

    return {"kind": kind, "label": label, "icon": icon, "subtype": subtype, "status": status, "date": date,
            "date_prefix": date_prefix if date else "", "title": title,
            "json_url": json_url(pkg, kind, doip_url), "howto_url": f"{GUIDES_URL}{kind}s/",
            "howto_title": f"How to read a {label.lower()} page",
            "schema_url": f"{SCHEMAS_URL}{SCHEMAS.get(kind, 'fdo')}/v1.schema.json"}


def json_url(pkg, kind, doip_url=DOIP_URL):
    """The DOIP link of the entry's JSON: its card file, or its FDO record; '' when the name is not a QID."""
    qid = (pkg.get("name") or "").upper()
    if not re.fullmatch(r"Q\d+", qid):
        return ""
    url = f"{doip_url.rstrip('/')}/doip/retrieve/{qid}"
    return f"{url}/{CARD_FILES[kind]}" if kind in CARD_FILES else url
