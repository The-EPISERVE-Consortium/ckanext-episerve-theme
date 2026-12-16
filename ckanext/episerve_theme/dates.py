"""The "Created" date of an entry: when the object was made, not when its CKAN entry was (re)created.

The sync flow stores the FDO's own creation time as the extra ``created`` (a model's first registration, a model
run's start). An older model run has no ``created``; its ``run_timestamp`` (when the run finished) is used instead.
CKAN's ``metadata_created`` is the time the entry was created and changes when it is recreated.
Nothing here imports CKAN.
"""

import re

_ISO = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(\.\d+)?(Z|[+-]00:?00)?")


def created_for(pkg: dict) -> str | None:
    """The extra ``created``, else ``run_timestamp``, as CKAN's datetime form (``YYYY-MM-DDTHH:MM:SS``, UTC);
    None if neither is there and readable."""
    extras = {e.get("key"): e.get("value") for e in pkg.get("extras") or [] if isinstance(e, dict)}
    for key in ("created", "run_timestamp"):
        match = _ISO.fullmatch((extras.get(key) or "").strip()) if isinstance(extras.get(key), str) else None
        if match:
            return f"{match.group(1)}T{match.group(2)}"
    return None


def with_created(pkg: dict) -> dict:
    """The entry with ``metadata_created`` replaced by the object's own creation time when the sync stored one."""
    created = created_for(pkg)
    return {**pkg, "metadata_created": created} if created else pkg


def as_datetime(value) -> str | None:
    """A date-time extra (``2026-10-30T00:00:14Z``, also with fractions of seconds) as CKAN's datetime form, so it
    is shown like CKAN's own dates; None for anything else."""
    match = _ISO.fullmatch((value or "").strip()) if isinstance(value, str) else None
    return f"{match.group(1)}T{match.group(2)}" if match else None


SORT_FIELD = "created_date"
SORT = f"{SORT_FIELD} desc"


# The pages that list entries. The API (package_search) is not among them and keeps CKAN's order.
LISTINGS = {"dataset.search", "organization.read", "group.read"}


def default_order(search_params: dict, endpoint: str | None, args) -> dict:
    """Order a listing by "Created" unless an order was chosen; a text search keeps CKAN's order by relevance.

    Args:
        search_params: The parameters of the search, changed in place.
        endpoint: The endpoint of the current request, None outside a request.
        args: The query string of the current request.

    Returns:
        The same parameters.
    """
    if endpoint in LISTINGS and not args.get("sort") and not (args.get("q") or "").strip():
        search_params["sort"] = SORT
    return search_params


def index_created(pkg_dict: dict) -> dict:
    """Index the "Created" date as the Solr date ``created_date``, so the search can be ordered by it.

    Same choice as ``created_for``: the extra ``created``, else ``run_timestamp``, else CKAN's ``metadata_created``.
    At indexing time the extras are flat keys (``extras_created``) and the CKAN dates already end in ``Z``.

    Args:
        pkg_dict: Dataset as CKAN indexes it.

    Returns:
        The same dict, with ``created_date`` (``YYYY-MM-DDTHH:MM:SSZ``) when one of the dates is readable.
    """
    for value in (pkg_dict.get("extras_created"), pkg_dict.get("extras_run_timestamp"), pkg_dict.get("metadata_created")):
        match = _ISO.fullmatch(value.strip()) if isinstance(value, str) else None
        if match:
            pkg_dict[SORT_FIELD] = f"{match.group(1)}T{match.group(2)}Z"
            break
    return pkg_dict
