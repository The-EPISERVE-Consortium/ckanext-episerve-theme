"""The column descriptions of a dataset's files, for the "Columns" tab of its page.

The sync flow writes them as JSON to the ``table_schema`` field of each data resource (Table Schema,
copied from the FDO). The field can be set by hand, so anything unexpected in it is left out.
"""

import json


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _field(field) -> dict | None:
    if not isinstance(field, dict) or not isinstance(field.get("name"), str) or not isinstance(field.get("type"), str):
        return None
    constraints = field.get("constraints")
    allowed = constraints.get("enum") if isinstance(constraints, dict) else None
    return {
        "name": field["name"],
        "type": field["type"],
        "source_type": _text(field.get("sourceType")),
        "description": _text(field.get("description")),
        "allowed": [str(value) for value in allowed] if isinstance(allowed, list) else [],
    }


def table_schemas(resources: list) -> list:
    """One entry per described file: ``{"file", "language", "fields": [...]}``."""
    described = []
    for resource in resources:
        try:
            schema = json.loads(resource.get("table_schema") or "")
        except (TypeError, ValueError):
            continue
        fields = schema.get("fields") if isinstance(schema, dict) else None
        if not isinstance(fields, list):
            continue
        fields = [field for field in map(_field, fields) if field]
        if fields:
            described.append({"file": _text(resource.get("name")), "language": _text(schema.get("language")),
                              "fields": fields})
    return described
