"""The Simulation tab of a run of a simulation model.

The browser reads the run's output file itself (Parquet, from the DOIP gateway)
and summarises it across the replicates. This module only tells it where the
output and the config are and which column has which role, from the card of the
model that made the run (``model_task`` and ``model_outputs`` extras of the
model's catalog entry). Nothing is model-specific.
"""

import json

MAX_SERIES = 12


def _json(value, default):
    try:
        return json.loads(value) if value else default
    except (TypeError, ValueError):
        return default


def is_simulation(model_extras):
    """Whether the model card of a model's catalog entry has a simulation task."""
    task = _json((model_extras or {}).get("model_task"), {})
    return isinstance(task, dict) and task.get("type") == "simulation"


def layout(outputs):
    """The output file to chart and its columns by role.

    Args:
        outputs: ``episerve:outputs`` of the model card.

    Returns:
        ``{"file", "time", "replicate", "series"}``, each column as its card entry
        (``name``, ``role``, ``description``), or None if no Parquet output has a
        time column and at least one state or flow column.
    """
    for output in outputs if isinstance(outputs, list) else []:
        if not isinstance(output, dict) or not str(output.get("file", "")).endswith(".parquet"):
            continue
        columns = [{"name": c["name"], "role": c.get("role"), "description": c.get("description") or ""}
                   for c in output.get("columns") or [] if isinstance(c, dict) and c.get("name")]
        time = next((c for c in columns if c["role"] == "time"), None)
        replicate = next((c for c in columns if c["role"] == "replicate"), None)
        series = [c for c in columns if c["role"] in ("state", "flow")][:MAX_SERIES]
        if time and series:
            return {"file": output["file"], "time": time, "replicate": replicate, "series": series}
    return None


def view(model_extras, resources, file_url):
    """What the Simulation tab of a run needs, or None for a run of another kind of model.

    Args:
        model_extras: Catalog extras of the model that made the run.
        resources: Resources of the run's catalog entry.
        file_url: Function giving a resource's link for this visitor and page version.

    Returns:
        The layout from ``layout`` (empty when the card declares no chartable output) with
        ``output_url`` and ``config_url`` (None when the run has no such file).
    """
    if not is_simulation(model_extras):
        return None
    spec = layout(_json(model_extras.get("model_outputs"), [])) or {}

    def url(suffix):
        resource = next((r for r in resources or [] if str(r.get("url") or "").split("?")[0].endswith(suffix)), None)
        return file_url(resource) if resource else None

    return {**spec,
            "output_url": url(f"/output/{spec['file']}") if spec else None,
            "config_url": url("/input/config.json")}
