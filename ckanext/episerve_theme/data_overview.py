"""The Overview tab of datasets and benchmarks.

The browser reads the facts itself from the files on the DOIP gateway: for a dataset only the end of its Parquet
file (the metadata: rows, columns, the date column's first and last value, and the size), for a benchmark its
``benchmark-definition.json`` and the target column of ``input.parquet`` for the chart. This module only says
which files those are. Nothing here imports CKAN.
"""

from .entry_head import head


def _name(res):
    return str(res.get("name") or res.get("url") or "").split("?")[0].rsplit("/", 1)[-1]


def view(pkg, file_url):
    """What the Overview tab of a dataset or benchmark reads, or None (no such tab).

    Args:
        pkg: CKAN package dict.
        file_url: Function giving a resource's link for this visitor and page version.

    Returns:
        ``{"kind": "dataset", "file", "url"}`` for a dataset with a Parquet file (the first one),
        ``{"kind": "benchmark", "definition_url", "input_url"}`` for a benchmark with both files,
        otherwise None.
    """
    kind = head(pkg, "")["kind"]
    resources = [r for r in pkg.get("resources") or [] if isinstance(r, dict)]
    if kind == "dataset":
        res = next((r for r in resources if _name(r).lower().endswith(".parquet")), None)
        return {"kind": kind, "file": _name(res), "url": file_url(res)} if res else None
    if kind == "benchmark":
        by_name = {_name(r): r for r in resources}
        if "benchmark-definition.json" in by_name and "input.parquet" in by_name:
            return {"kind": kind, "definition_url": file_url(by_name["benchmark-definition.json"]),
                    "input_url": file_url(by_name["input.parquet"])}
    return None
