"""The "Overview" tab of a pathogen card: turn a card, as the API returns it, into rows for the page.

The page asks ``/pathogen-card-view/<QID>`` (plugin.py), which fetches ``GET /pathogen-cards/{qid}`` from the
API server inside the cluster and renders ``view(...)``. A card is written by hand and may be invalid: every
function tolerates a missing or malformed value and shows what is there. Nothing here imports CKAN, so it can be
tested on its own.
"""

import re
from urllib.parse import quote

_QID = re.compile(r"[Qq]\d{6,}")
GROUP = "type-pathogen-card"
DATASET_TYPE = "pathogen-card"
# Extras of the CKAN entry that are only for programs; the "Additional Info" tab leaves them out.
from .card_versions import status_of, versions_view

HIDDEN_EXTRAS = {"card_releases", "unpublished_changes", "card_checksum", "fdo_checksum", "pathogen_card_valid", "pathogen_card_validation"}
_FAMILIES = {"lnorm": "Lognormal", "gamma": "Gamma", "weibull": "Weibull", "nbinom": "Negative binomial"}
_INTERVALS = {"confidence_interval": "CI", "credible_interval": "CrI"}


def qid_for(pkg: dict) -> str | None:
    """The QID of a pathogen card entry, or None for any other entry."""
    extras = {e.get("key"): e.get("value") for e in pkg.get("extras") or [] if isinstance(e, dict)}
    is_card = extras.get("dataset_type") == DATASET_TYPE or any(
        (g or {}).get("name") == GROUP for g in pkg.get("groups") or [])
    name = pkg.get("name") or ""
    return name.upper() if is_card and _QID.fullmatch(name) else None


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _dicts(value) -> list:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _text(value) -> str:
    """A string or number as shown; anything else is empty."""
    if isinstance(value, str):
        return value
    return str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else ""


def _name(key: str) -> str:
    return re.sub(r"\bicu\b", "ICU", key.replace("_", " ").capitalize().replace("Icu ", "ICU "))


# What each parameter of the pathogen card spec means (after the spec's README), shown as a tooltip on its name.
DEFINITIONS = {
    "incubation_period": "Time from infection to the first symptoms.",
    "latent_period": "Time from infection until the person becomes infectious.",
    "infectious_period": "Time during which an infected person can pass the infection on.",
    "generation_time": "Time between the infection of a person and the infection of someone they infect.",
    "serial_interval": "Time between the first symptoms of a person and the first symptoms of someone they infect. "
                       "Easier to observe than the generation time; it can be negative.",
    "onset_to_hospitalisation": "Time from the first symptoms to admission to hospital, among those admitted.",
    "onset_to_death": "Time from the first symptoms to death, among those who died.",
    "onset_to_discharge": "Time from the first symptoms to discharge from hospital, among those discharged.",
    "onset_to_ventilation": "Time from the first symptoms to the start of mechanical ventilation, among those ventilated.",
    "hospitalisation_to_death": "Time from admission to hospital to death, among patients who died.",
    "hospitalisation_to_discharge": "Time from admission to hospital to discharge, among patients discharged alive.",
    "notification_to_death": "Time from the report of a case to the health authorities to death, among cases who died.",
    "notification_to_discharge": "Time from the report of a case to the health authorities to discharge from hospital, among those discharged.",
    "hospitalisation_to_icu": "Time from admission to hospital to the start of intensive care, among patients treated in "
                              "intensive care.",
    "icu_length_of_stay": "Time spent in intensive care.",
    "ventilation_duration": "Time on mechanical ventilation.",
    "hospital_length_of_stay": "Time in hospital from admission to discharge or death, whatever the outcome.",
    "reproduction_number": "Average number of people one infected person infects. Basic (R0): in a population without "
                           "immunity or measures; effective (Rt): under the conditions at the time; mixed: a summary over "
                           "estimates of both kinds.",
    "offspring_distribution": "How the number of people one infected person infects varies between people; a small "
                              "dispersion (k) means a few people cause most infections.",
    "case_fatality_risk": "Share of cases who died. Depends on which cases were detected.",
    "hospitalisation_risk": "Share of cases who were admitted to hospital. Depends on which cases were detected.",
    "icu_risk": "Share of hospitalised patients who were treated in intensive care.",
    "ventilation_risk": "Share of hospitalised patients who were mechanically ventilated.",
    "hospital_fatality_risk": "Share of hospitalised patients who died in hospital.",
    "icu_fatality_risk": "Share of patients in intensive care who died.",
    "ventilation_fatality_risk": "Share of mechanically ventilated patients who died.",
    "presymptomatic_transmission_proportion": "Share of transmissions that happened before the infecting person had "
                                              "symptoms.",
}

_POPULATIONS = {"icu": "ICU patients", "no_icu": "without ICU", "ventilated": "ventilated",
                "not_ventilated": "not ventilated", "died": "died", "survived": "survived"}


def _years(value) -> str:
    number = _number(value)
    if number is None:
        return ""
    return str(int(number)) if number == int(number) else str(number)


def _group(context: dict) -> str:
    """The group of people a record describes: age group, sex, clinical group; empty for everyone."""
    lower, upper = _years(context.get("age_min")), _years(context.get("age_max"))
    age = f"{lower}–{upper}" if lower and upper else f"{lower}+" if lower else f"up to {upper}" if upper else ""
    sex, population = (context.get(k) if isinstance(context.get(k), str) else "" for k in ("sex", "population"))
    parts = [f"age {age}" if age else "", sex, _POPULATIONS.get(population, population)]
    return ", ".join(p for p in parts if p)


def _interval(entry: dict) -> str:
    limits = entry.get("limits")
    if not isinstance(limits, list) or len(limits) != 2:
        return ""
    level = _text(entry.get("level"))
    kind = _INTERVALS.get(_text(entry.get("type")), "interval")
    return f"{level + '% ' if level else ''}{kind} {_text(limits[0])}–{_text(limits[1])}"


def _estimate(record: dict) -> list[str]:
    """The reported numbers, one line each."""
    summary = _dict(record.get("summary"))
    unit = {"days": " days", "%": "%"}.get(_text(record.get("unit")), "")
    intervals: dict[str, list[str]] = {}
    for entry in _dicts(summary.get("uncertainty")):
        text = _interval(entry)
        if text:
            intervals.setdefault(_text(entry.get("statistic")), []).append(text)
    lines = []
    for key, suffix in (("mean", unit), ("median", unit), ("sd", unit), ("dispersion", "")):
        value, around = _text(summary.get(key)), intervals.get(key, [])
        if value:
            lines.append(f"{key} {value}{suffix}" + (f" ({', '.join(around)})" if around else ""))
        elif around:
            lines.append(f"{key}: {', '.join(around)}")
    quantiles = [f"{k}% {_text(v)}" for k, v in _dict(summary.get("quantiles")).items() if _text(v)]
    if quantiles:
        lines.append("quantiles: " + ", ".join(quantiles))
    bounds = _dict(summary.get("range"))
    if _text(bounds.get("lower")) and _text(bounds.get("upper")):
        lines.append(f"range {_text(bounds['lower'])}–{_text(bounds['upper'])}{unit}")
    return lines


def _distribution(distribution: dict) -> str:
    family = _FAMILIES.get(_text(distribution.get("family")), _text(distribution.get("family")))
    parameters = ", ".join(f"{k} {_text(v)}" for k, v in _dict(distribution.get("parameters")).items())
    return f"{family} ({parameters})" if family and parameters else family


def _context(context: dict) -> list[str]:
    place = ", ".join(t for t in (_text(context.get("region")), _text(context.get("country"))) if t)
    dates = " to ".join(t for t in (_text(context.get("start_date")), _text(context.get("end_date"))) if t)
    age = _text(context.get("age"))
    size = _text(context.get("sample_size"))
    return [t for t in (place, dates, f"age {age}" if age else "", f"n = {size}" if size else "") if t]


def _source(source: dict, publications: dict | None = None) -> dict:
    """The publication: its title (or DOI, or URL) and a link.

    A publication that is in the catalog links to its catalog page (``internal``); otherwise only DOIs and web
    addresses become links. ``publications`` maps a DOI (in the spelling of ``_doi``) to the catalog page.
    """
    doi, url, title, year = (_text(source.get(k)) for k in ("doi", "url", "title", "year"))
    label = title or doi or url
    if label and year:
        label = f"{label} ({year})"
    page = (publications or {}).get(_doi(doi)) if doi else None
    if page:
        return {"label": label, "url": page, "internal": True}
    if doi.startswith("10."):
        link = "https://doi.org/" + quote(doi, safe="/():;.-_")
    else:
        link = url if url.startswith(("https://", "http://")) else None
    return {"label": label, "url": link}


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _values(found: list, usable: int) -> list[str]:
    """Per statistic, the lowest and highest value over the usable records of one parameter and subtype.

    ``found`` holds (statistic, unit, number); nothing is pooled or weighted. The number of records behind a value is
    added only when it differs from ``usable``, the count the table already shows for the row.
    """
    groups: dict = {}
    for statistic, unit, number in found:
        groups.setdefault((statistic, unit), []).append(number)
    lines = []
    for (statistic, unit), numbers in sorted(groups.items(), key=lambda g: g[0][0] != "mean"):
        low, high = min(numbers), max(numbers)
        suffix = {"days": " days", "%": "%"}.get(unit, "")
        text = f"{statistic} {_text(low)}" + (f"–{_text(high)}" if high != low else "") + suffix
        count = len(numbers)
        lines.append(text + (f" ({count} record{'s' if count > 1 else ''})" if count != usable else ""))
    return lines


def publication_pages(packages: list, page_url) -> dict:
    """The catalog page of each publication by its DOI (spelled as ``_doi``), for the Source column.

    Args:
        packages: CKAN entries of publications (the ones a card cites); each has its DOI in the extra ``doi``.
        page_url: Turns an entry's name into the URL of its page.
    """
    pages = {}
    for package in _dicts(packages):
        extras = {e.get("key"): e.get("value") for e in _dicts(package.get("extras"))}
        doi, name = _doi(extras.get("doi")), _text(package.get("name"))
        if doi and name:
            pages.setdefault(doi, page_url(name))
    return pages


def _doi(value) -> str:
    """A DOI in one spelling: lower case, without a resolver prefix."""
    text = _text(value).strip().lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", text)


def parameters_by_doi(answer) -> dict:
    """The parameters a card takes from each publication, for its "Related Publications" tab.

    Args:
        answer: The API's answer for the card (``GET /pathogen-cards/{qid}``).

    Returns:
        ``{doi: [parameter name, ...]}`` with the DOI spelled as ``_doi`` and the names in the order the card
        lists its records, each name once; no values.
    """
    found: dict[str, list] = {}
    for record in _dicts(_dict(_dict(answer).get("card")).get("records")):
        doi, key = _doi(_dict(record.get("source")).get("doi")), _text(record.get("parameter"))
        if doi and key and _name(key) not in found.setdefault(doi, []):
            found[doi].append(_name(key))
    return found


def with_parameters(entries: list, answer) -> list:
    """The cited publications of a card, each with ``parameters``: the names of what the card takes from it."""
    by_doi = parameters_by_doi(answer)
    return [{**entry, "parameters": by_doi.get(_doi(entry.get("doi")), [])} for entry in _dicts(entries)]


def cited_parameters(answer, doi: str) -> dict | None:
    """What a pathogen card takes from one publication: its records whose source has ``doi``, by parameter.

    Args:
        answer: The API's answer for the card (``GET /pathogen-cards/{qid}``).
        doi: DOI of the publication.

    Returns:
        ``{"pathogen": short name or species, "parameters": [{"name", "subtypes", "count", "record", "values"}]}``
        in the order the card lists them, or None. ``record`` is the id of the first such record (the anchor in
        the card); ``values`` has one item per record: ``id``, ``label`` (subtype and group of people),
        ``estimate`` (the reported numbers, as in the card) and ``note`` (first sentence of its notes).
    """
    card = _dict(_dict(answer).get("card"))
    wanted = _doi(doi)
    if not card or not wanted:
        return None
    subtypes = {_text(s.get("id")): _text(s.get("name")) or _text(s.get("id")) for s in _dicts(card.get("subtypes"))}
    found: dict[str, dict] = {}
    for record in _dicts(card.get("records")):
        if _doi(_dict(record.get("source")).get("doi")) != wanted or not _text(record.get("parameter")):
            continue
        key = _text(record.get("parameter"))
        entry = found.setdefault(key, {"name": _name(key), "subtypes": [], "count": 0, "record": _text(record.get("id")),
                                       "values": []})
        entry["count"] += 1
        subtype = _text(record.get("subtype"))
        label = subtypes.get(subtype, subtype) if subtype else ""
        if label and label not in entry["subtypes"]:
            entry["subtypes"].append(label)
        note = re.split(r"(?<=[.!?])\s", _text(record.get("notes")).strip(), maxsplit=1)[0]
        entry["values"].append({"id": _text(record.get("id")), "estimate": "; ".join(_estimate(record)),
                                "label": ", ".join(p for p in (label, _group(_dict(record.get("context")))) if p), "note": note})
    pathogen = _dict(card.get("pathogen"))
    return {"pathogen": _text(pathogen.get("short_name")) or _text(pathogen.get("species")), "parameters": list(found.values())}


def _subtype_options(records: list, subtypes: dict) -> list[dict]:
    """The subtypes that records belong to (declared ones first, in their order), with record counts."""
    counts: dict = {}
    for record in records:
        counts[record["subtype_id"]] = counts.get(record["subtype_id"], 0) + 1
    order = [k for k in subtypes if k in counts] + sorted(k for k in counts if k and k not in subtypes)
    options = [{"id": k, "label": subtypes.get(k, k), "count": counts[k]} for k in order]
    if "" in counts:
        options.append({"id": "", "label": "Not specified", "count": counts[""]})
    return options


# "Pathogen facts": label of the identity row -> Font Awesome 6 icon
FACT_ICONS = {"Species": "fa-virus", "Short name": "fa-tag", "NCBI Taxonomy ID": "fa-dna", "ICD-11": "fa-notes-medical",
              "Family": "fa-sitemap", "Genus": "fa-share-nodes", "Diseases": "fa-stethoscope",
              "Subtypes": "fa-layer-group"}


def _identity(card: dict, subtypes: dict) -> list[tuple]:
    pathogen = _dict(card.get("pathogen"))
    identifiers = _dict(pathogen.get("identifiers"))
    taxon = _text(identifiers.get("ncbi_taxon"))
    rows = [
        ("Species", _text(pathogen.get("species")), None),
        ("Short name", _text(pathogen.get("short_name")), None),
        ("NCBI Taxonomy ID", taxon,
         f"https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id={taxon}" if taxon.isdigit() else None),
        ("ICD-11", _text(identifiers.get("icd11")), None),
        ("Family", _text(pathogen.get("family")), None),
        ("Genus", _text(pathogen.get("genus")), None),
        ("Diseases", ", ".join(_text(d.get("name")) for d in _dicts(card.get("diseases"))), None),
        ("Subtypes", ", ".join(subtypes.values()), None),
    ]
    return [row for row in rows if row[1]]


def api_examples(pkg: dict, api_url: str) -> dict | None:
    """What the "API Access" tab needs for its pathogen card examples; None for any other entry.

    The first subtype and parameter of the card make the examples concrete.
    """
    qid = qid_for(pkg)
    if not qid:
        return None
    extras = {e.get("key"): e.get("value") for e in pkg.get("extras") or [] if isinstance(e, dict)}

    def first(key):
        values = [v.strip() for v in str(extras.get(key) or "").split(",") if v.strip()]
        return values[0] if values else None

    return {"qid": qid, "api": api_url.rstrip("/"), "subtype": first("subtypes"), "parameter": first("parameters"),
            "draft": extras.get("card_status") == "draft"}


def _categories(answer: dict) -> tuple[list, dict]:
    """The categories the API names, in display order, and the category of each parameter.

    The API takes them from the pathogen card spec. Parameters it does not place (or an answer without
    categories) go to a last category "Other parameters".
    """
    order, of = [], {}
    for category in _dicts(answer.get("categories")):
        key = _text(category.get("id"))
        if not key or any(key == k for k, _ in order):
            continue
        order.append((key, _text(category.get("label")) or _name(key)))
        for parameter in category.get("parameters") if isinstance(category.get("parameters"), list) else []:
            if isinstance(parameter, str):
                of.setdefault(parameter, key)
    return order, of


def _bounds(context: dict) -> tuple[float, float]:
    lower, upper = _number(context.get("age_min")), _number(context.get("age_max"))
    return (float("-inf") if lower is None else lower, float("inf") if upper is None else upper)


def _covers(head: dict, other: dict) -> bool:
    """``head`` describes everyone ``other`` describes: no sex or clinical group, and a wider age group."""
    if head.get("sex") or head.get("population"):
        return False
    (low, high), (other_low, other_high) = _bounds(head), _bounds(other)
    return low <= other_low and high >= other_high


def _fold(records: list) -> None:
    """Put the rows of subgroups (age group, sex, clinical group) under the row of the whole group.

    Records with the same data_group, parameter, subtype and reproduction type are one table of a
    source. If one of them covers all the others (no sex, no clinical group, the widest age group),
    it is the head; the others get ``parent`` and are shown only when the head is opened.
    """
    sets: dict = {}
    for record in records:
        if record["data_group"]:
            sets.setdefault((record["data_group"], record["key"], record["subtype_id"], record["kind"]), []).append(record)
    for members in sets.values():
        if len(members) < 2:
            continue
        head = next((m for m in members if all(_covers(m["_context"], o["_context"]) for o in members)), None)
        if head is None:
            continue
        # rows of the same group as the head (e.g. another period or method) stay rows of their own
        children = [m for m in members if m["group"] != head["group"]]
        head["subgroups"] = len(children)
        for child in children:
            child["parent"] = head


def view(answer, publications: dict | None = None) -> dict | None:
    """What the tab shows, from the API's answer; None when the answer holds no card.

    ``publications`` maps the DOIs of the publications in the catalog to their pages (see ``_source``).
    """
    if not isinstance(answer, dict) or not isinstance(answer.get("card"), dict) or "status" not in answer:
        return None
    card = answer["card"]
    subtypes = {_text(s.get("id")): _text(s.get("name")) or _text(s.get("id")) for s in _dicts(card.get("subtypes"))}
    category_order, category_of = _categories(answer)
    records, overview, found = [], {}, {}
    for record in _dicts(card.get("records")):
        key = _text(record.get("parameter"))
        excluded = _text(record.get("excluded_reason"))
        superseded_by = "" if excluded else _text(record.get("superseded_by"))
        checked = record.get("review") == "checked"
        subtype = _text(record.get("subtype"))
        row = overview.setdefault((key, subtype), {
            "key": key, "parameter": _name(key), "definition": DEFINITIONS.get(key, ""),
            "subtype": subtypes.get(subtype, subtype), "subtype_id": subtype,
            "records": 0, "checked": 0, "excluded": 0, "ranges": [], "evidence": []})
        if excluded or superseded_by:
            row["excluded"] += 1
        else:
            row["records"] += 1
            row["checked"] += checked
            summary = _dict(record.get("summary"))
            statistic = "mean" if _number(summary.get("mean")) is not None else "median"
            if _number(summary.get(statistic)) is not None:
                found.setdefault((key, subtype), []).append((statistic, _text(record.get("unit")), summary[statistic]))
        kind = _text(record.get("reproduction_type"))
        distribution = _dict(record.get("distribution"))
        context = _dict(record.get("context"))
        records.append({
            "key": key,
            "kind": kind,
            "id": _text(record.get("id")),
            "parameter": _name(key) + (f" ({kind})" if kind else ""),
            "definition": DEFINITIONS.get(key, ""),
            "subtype": subtypes.get(subtype, subtype),
            "subtype_id": subtype,
            "estimate": _estimate(record),
            "distribution": _distribution(distribution),
            "derivation": _text(distribution.get("derivation")),
            "context": _context(context),
            "group": _group(context),
            "data_group": _text(record.get("data_group")),
            "_context": context,
            "source": _source(_dict(record.get("source")), publications),
            "checked": checked,
            "excluded": excluded,
            "superseded_by": superseded_by,
            "notes": _text(record.get("notes")),
            "parent": None,
            "subgroups": 0,
        })
    options = _subtype_options(records, subtypes)
    place = {o["id"]: n for n, o in enumerate(options)}
    # parameters in the order of their category and of the spec; unknown ones after, in the order they appear
    known = [p for c, _ in category_order for p in category_of if category_of[p] == c]
    rank = {p: n for n, p in enumerate(known)}
    for record in records:
        rank.setdefault(record["key"], len(rank))
    usable = [r for r in records if not r["excluded"] and not r["superseded_by"]]
    _fold(usable)
    position = {id(r): n for n, r in enumerate(records)}
    heads = sorted((r for r in usable if r["parent"] is None),
                   key=lambda r: (rank[r["key"]], place[r["subtype_id"]], position[id(r)]))
    ordered = []
    for head in heads:
        ordered.append(head)
        ordered += [r for r in usable if r["parent"] is head]
    unused = [r for r in records if r["excluded"] or r["superseded_by"]]
    # each record keeps one number however the table is sorted or filtered: records in use first, then the others
    for number, record in enumerate(ordered + unused, start=1):
        record["number"] = number
    # the records in use of each parameter and subtype, shown when its row of the Parameters table is opened
    for record in ordered:
        overview[(record["key"], record["subtype_id"])]["evidence"].append(record)
    by_id = {r["id"]: r for r in records if r["id"]}
    for record in records:
        record["category"] = category_of.get(record["key"], "other")
        record["parent"] = record["parent"]["number"] if record["parent"] else None
        target = by_id.get(record["superseded_by"])
        record["superseded_by_number"] = target["number"] if target else None
        del record["_context"]
    rows = []
    for key in sorted(overview, key=lambda k: (rank[k[0]], place[k[1]])):
        overview[key]["ranges"] = _values(found.get(key, []), overview[key]["records"])
        overview[key]["category"] = category_of.get(key[0], "other")
        rows.append(overview[key])
    sections = []
    for category, label in category_order + [("other", "Other parameters" if category_order else "Parameters")]:
        parameters = [r for r in rows if r["category"] == category]
        if parameters:
            sections.append({"id": category, "label": label, "parameters": parameters,
                             "records": [r for r in ordered if r["category"] == category]})
    issues = _dicts(answer.get("issues"))
    return {
        "status": status_of(answer),
        **versions_view(answer),
        "valid": answer.get("valid") is True,
        "version": _text(answer.get("version")),
        "card_version": _text(answer.get("card_version")) or _text(_dict(card.get("card")).get("card_version")),
        "notes": _text(card.get("notes")),
        "identity": _identity(card, subtypes),
        "facts": [{"icon": FACT_ICONS.get(label, "fa-circle-info"), "label": label, "value": value, "url": url}
                  for label, value, url in _identity(card, subtypes)],
        "parameters": rows,
        "categories": sections,
        "subtype_options": options,
        "has_groups": any(r["group"] for r in records),
        "records": records,
        "unused": unused,
        "usable_count": len(usable),
        **{f"{severity}s": [{"path": _text(i.get("path")), "message": _text(i.get("message"))}
                            for i in issues if i.get("severity") == severity]
           for severity in ("error", "warning")},
    }
