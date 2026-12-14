"""Hide the runs of chosen models from the dataset search.

Each model run is indexed with its model (the extra ``model``) as one whole
value in the Solr field ``vocab_model``; the search page lists the models with
their run counts in the sidebar section "Hide runs from model". Hiding a model
adds the URL parameter ``ext_hide_model=<model>``, which CKAN passes to the
search as an extra; the search then leaves out that model's runs.
"""

import re

FIELD = "vocab_model"
PARAM = "ext_hide_model"
_MODEL = re.compile(r"^[A-Za-z0-9_.\-]+$")


def index(pkg_dict):
    """Add the model of a model run to the search index as one whole value.

    Args:
        pkg_dict: Dataset as CKAN indexes it, with the extras as ``extras_<key>``.

    Returns:
        The same dict; with ``vocab_model`` when the dataset names a model.
    """
    model = pkg_dict.get("extras_model")
    if isinstance(model, str) and _MODEL.match(model.strip()):
        pkg_dict[FIELD] = [model.strip()]
    return pkg_dict


def hidden(values):
    """The models to hide, from the values of the URL parameter.

    Args:
        values: One value, a list of values, or None.

    Returns:
        The valid model names, without repeats, in the given order.
    """
    if values is None:
        return []
    names = []
    for value in values if isinstance(values, (list, tuple)) else [values]:
        value = str(value).strip()
        if _MODEL.match(value) and value not in names:
            names.append(value)
    return names


def exclude(search_params):
    """Leave the runs of the hidden models out of a dataset search.

    Args:
        search_params: The ``package_search`` parameters; the hidden models
            are in ``extras[ext_hide_model]``.

    Returns:
        The same dict, with one "not this model" clause per hidden model in ``fq``.
    """
    names = hidden((search_params.get("extras") or {}).get(PARAM))
    if names:
        clauses = " ".join(f'-{FIELD}:"{name}"' for name in names)
        search_params["fq"] = f"{search_params.get('fq') or ''} {clauses}".strip()
    return search_params


def only(names):
    """A search clause that keeps only the runs of the given models.

    Args:
        names: Valid model names.

    Returns:
        The clause, for counting the hidden runs.
    """
    return f"+{FIELD}:(" + " OR ".join(f'"{name}"' for name in names) + ")"


def label(name):
    """The short name of a model: the part after its last ``__``.

    Args:
        name: Model name, e.g. ``model__prediction__generic__timesfm``.

    Returns:
        E.g. ``timesfm``.
    """
    return name.rsplit("__", 1)[-1]


def items(facet_items, names):
    """The rows of the sidebar section: the hidden models first, then the others.

    Args:
        facet_items: The facet items of ``vocab_model`` (name, count), as CKAN
            returns them for the current search.
        names: The hidden models.

    Returns:
        One dict per row: name, label, count (None for a hidden model) and hidden.
    """
    rows = [{"name": name, "label": label(name), "count": None, "hidden": True} for name in names]
    rows += [{"name": item["name"], "label": label(item["name"]), "count": item["count"], "hidden": False}
             for item in facet_items if item["name"] not in names]
    return rows
