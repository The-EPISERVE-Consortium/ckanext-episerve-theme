"""The Overview tab of datasets and benchmarks.

The browser reads the facts itself from the files on the DOIP gateway: for a dataset only the end of its Parquet
file (the metadata: rows, the columns with their types, ranges and missing values, the size) and its FDO record,
for a benchmark its ``benchmark-definition.json`` and the target column of ``input.parquet`` for the chart. This
module only says which files those are. Nothing here imports CKAN.
"""

from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from .entry_head import head, is_draft_benchmark


def _name(res):
    return str(res.get("name") or res.get("url") or "").split("?")[0].rsplit("/", 1)[-1]


def _record_url(file_link):
    """The DOIP record of the object a DOIP file link belongs to (same version), or '' for any other link.

    The record DOIP serves is current; the fdo.json uploaded to CKAN can be older.
    """
    parts = urlsplit(file_link or "")
    if "/doip/retrieve/" not in parts.path or parts.path.count("/") < 4:
        return ""
    version = parse_qs(parts.query).get("version")
    query = urlencode({"version": version[0]}) if version else ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rsplit("/", 1)[0], query, ""))


def view(pkg, file_url):
    """What the Overview tab of a dataset or benchmark reads, or None (no such tab).

    Args:
        pkg: CKAN package dict.
        file_url: Function giving a resource's link for this visitor and page version.

    Returns:
        ``{"kind": "dataset", "file", "url", "fdo_url"}`` for a dataset with a Parquet file (the first one; the
        FDO record, from DOIP or else the uploaded fdo.json, gives the credit line, the source and the provenance),
        ``{"kind": "benchmark", "definition_url", "input_url"}`` for a benchmark with both files that is not a
        draft, otherwise None.
    """
    kind = head(pkg, "")["kind"]
    resources = [r for r in pkg.get("resources") or [] if isinstance(r, dict)]
    if kind == "dataset":
        res = next((r for r in resources if _name(r).lower().endswith(".parquet")), None)
        if not res:
            return None
        url = file_url(res)
        fdo = next((r for r in resources if _name(r) == "fdo.json"), None)
        return {"kind": kind, "file": _name(res), "url": url,
                "fdo_url": _record_url(url) or (file_url(fdo) if fdo else "")}
    if kind == "benchmark" and not is_draft_benchmark(pkg):
        by_name = {_name(r): r for r in resources}
        if "benchmark-definition.json" in by_name and "input.parquet" in by_name:
            return {"kind": kind, "definition_url": file_url(by_name["benchmark-definition.json"]),
                    "input_url": file_url(by_name["input.parquet"])}
    return None
