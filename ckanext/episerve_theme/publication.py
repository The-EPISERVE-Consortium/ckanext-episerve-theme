"""The "Overview" tab of a publication: turn the CKAN entry of a publication into what the page shows.

Everything the page needs is in the entry itself (the sync flow writes it as extras, the keywords as tags), so
nothing is fetched. A publication is written by hand or imported by DOI and may be sparse: every value may be
empty. Nothing here imports CKAN, so it can be tested on its own.
"""

import json
import re
from urllib.parse import quote, urlencode

_QID = re.compile(r"[Qq]\d{6,}")
GROUP = "type-publication"
DATASET_TYPE = "publication"
# Extras of the CKAN entry the "Additional Info" tab leaves out: they are for programs, or shown in the tab.
HIDDEN_EXTRAS = {"cites_publications", "cited_by", "record_checksum", "fdo_checksum", "publication_valid", "publication_validation", "keywords",
                 "abstract", "publication_id", "authors", "doi", "venue", "year", "publication_type"}
TYPES = {"article": "Article", "preprint": "Preprint", "report": "Report", "book": "Book", "chapter": "Book chapter",
         "thesis": "Thesis", "other": "Other"}


def _extras(pkg: dict) -> dict:
    return {e.get("key"): e.get("value") for e in pkg.get("extras") or [] if isinstance(e, dict)}


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]


def qid_for(pkg) -> str | None:
    """The QID of a publication entry, or None for any other entry."""
    if not isinstance(pkg, dict):
        return None
    is_publication = _extras(pkg).get("dataset_type") == DATASET_TYPE or any(
        (g or {}).get("name") == GROUP for g in pkg.get("groups") or [])
    name = pkg.get("name") or ""
    return name.upper() if is_publication and _QID.fullmatch(name) else None


def view(pkg) -> dict | None:
    """What the Publication tab shows, or None when the entry is not a publication.

    Keys: ``title``, ``authors`` (list), ``year``, ``type``, ``venue``, ``doi``, ``doi_url``, ``url``
    (where to read the paper), ``abstract`` (paragraphs), ``keywords`` (``name`` and a ``url`` to the
    publications with that tag), ``version`` (of the record), ``valid`` and the ``errors`` and ``warnings``
    of its validation.
    """
    if qid_for(pkg) is None:
        return None
    extras = _extras(pkg)
    doi = (extras.get("doi") or "").strip()
    url = (pkg.get("url") or "").strip()
    try:
        validation = json.loads(extras.get("publication_validation") or "{}")
    except ValueError:
        validation = {}
    issues = [i for i in (validation.get("issues") if isinstance(validation, dict) else None) or [] if isinstance(i, dict)]
    tags = [t.get("name") for t in pkg.get("tags") or [] if isinstance(t, dict) and t.get("name")]
    authors = [a for a in (extras.get("authors") or "").split("; ") if a]
    return {
        "title": pkg.get("title") or "",
        "authors": authors,
        "year": extras.get("year") or "",
        "type": TYPES.get(extras.get("publication_type") or "", ""),
        "venue": extras.get("venue") or "",
        "doi": doi,
        "doi_url": f"https://doi.org/{quote(doi, safe='/()')}" if doi else "",
        "url": url if url.startswith(("http://", "https://")) else "",
        "abstract": _paragraphs(extras.get("abstract") or ""),
        "keywords": [{"name": t, "url": "/dataset/?" + urlencode({"groups": GROUP, "tags": t})} for t in tags],
        "version": extras.get("record_version") or "",
        "valid": extras.get("publication_valid") != "false",
        "errors": [i for i in issues if i.get("severity") == "error"],
        "warnings": [i for i in issues if i.get("severity") != "error"],
    }


CITES, CITED_BY = "cites_publications", "cited_by"


def index_qids(pkg, key: str) -> list[str]:
    """The QIDs in the citation index extra ``key`` of an entry (``cites_publications`` or ``cited_by``)."""
    if not isinstance(pkg, dict):
        return []
    return [q for q in (v.strip().upper() for v in (_extras(pkg).get(key) or "").split(",")) if _QID.fullmatch(q)]


def search_query(qids: list[str]) -> str | None:
    """The CKAN search that finds the entries of ``qids``, or None when there are none."""
    return "extras_qid:(" + " OR ".join(qids) + ")" if qids else None


def cited(packages: list[dict], wanted: list[str]) -> dict:
    """The publications an entry cites: ``entries`` found in the catalog, in the order of ``wanted``, and ``missing``.

    Each item has ``name``, ``title``, ``citation`` (the catalog description), ``year`` and ``doi``.
    """
    by_qid = {}
    for package in packages:
        qid = (_extras(package).get("qid") or "").upper()
        if qid:
            by_qid[qid] = package
    entries = [{"name": by_qid[q].get("name") or "", "title": by_qid[q].get("title") or by_qid[q].get("name") or "",
              "citation": by_qid[q].get("notes") or "", "year": _extras(by_qid[q]).get("year") or "",
              "doi": (_extras(by_qid[q]).get("doi") or "").strip()}
             for q in wanted if q in by_qid]
    return {"entries": entries, "missing": len([q for q in wanted if q not in by_qid])}


def related(packages: list[dict], heads: dict, cards: dict) -> list[dict]:
    """The "Related EPISERVE resources" of a publication: the entries that cite it, sorted by title.

    Args:
        packages: The citing CKAN entries.
        heads: ``{name: entry_head.head(...)}`` of each entry (type label, icon and display title).
        cards: ``{name: pathogen_card.cited_parameters(...)}`` for the pathogen cards that could be read.

    Returns:
        ``[{"name", "title", "label", "icon", "parameters"}]``; ``parameters`` is empty unless the entry is a
        pathogen card with records from this publication.
    """
    rows = []
    for p in packages:
        name = p.get("name") or ""
        head = heads.get(name) or {}
        card = cards.get(name) or {}
        rows.append({"name": name, "title": card.get("pathogen") or head.get("title") or p.get("title") or name,
                     "label": head.get("label") or "", "icon": head.get("icon") or "fa-file-lines",
                     "parameters": card.get("parameters") or []})
    return sorted(rows, key=lambda r: r["title"].lower())

