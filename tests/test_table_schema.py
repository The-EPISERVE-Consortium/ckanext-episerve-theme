"""The "Columns" tab of a dataset page, built from the ``table_schema`` of its data resources."""

import json

import pytest

from ckanext.episerve_theme.table_schema import table_schemas
from test_forecast_template import render_page

SCHEMA = {"language": "de", "fields": [
    {"name": "Meldungen", "type": "number", "sourceType": "integer", "description": "Zahl <script>x</script>",
     "constraints": {"enum": ["a", 2]}},
    {"name": "Saison", "type": "string"},
]}


def resource(schema, name="a.parquet"):
    return {"name": name, "table_schema": json.dumps(schema) if isinstance(schema, dict) else schema}


def test_a_described_file_gives_one_entry():
    assert table_schemas([{"name": "fdo.json"}, resource(SCHEMA)]) == [{"file": "a.parquet", "language": "de", "fields": [
        {"name": "Meldungen", "type": "number", "source_type": "integer", "description": "Zahl <script>x</script>",
         "allowed": ["a", "2"]},
        {"name": "Saison", "type": "string", "source_type": "", "description": "", "allowed": []},
    ]}]


@pytest.mark.parametrize("value", ["", "not json", "[]", '{"fields": 1}', '{"fields": [null]}', None, 5])
def test_broken_values_give_nothing(value):
    assert table_schemas([{"name": "a.parquet", "table_schema": value}]) == []
    assert table_schemas([{"name": "a.parquet"}]) == []


def test_broken_parts_of_a_field_are_left_out():
    fields = table_schemas([resource({"language": 3, "fields": [
        "x", {"name": 1, "type": "string"}, {"name": "n"},
        {"name": "a", "type": "string", "description": 4, "sourceType": [], "constraints": "c"},
        {"name": "b", "type": "string", "constraints": {"enum": "abc"}},
    ]})])[0]
    assert fields["language"] == ""
    assert [(f["name"], f["description"], f["source_type"], f["allowed"]) for f in fields["fields"]] == [
        ("a", "", "", []), ("b", "", "", [])]


def page(schemas, **kwargs):
    return render_page("raw-data", table_schemas=schemas, **kwargs)


def test_the_tab_is_shown_with_a_schema_only():
    html = page(table_schemas([resource(SCHEMA)]))
    assert "epiTab(this,'tab-columns')" in html and 'id="tab-columns"' in html
    assert 'lang="de"' in html and "number (publisher: integer)" in html
    assert "<script>x</script>" not in html and "&lt;script&gt;x&lt;/script&gt;" in html
    assert html.index("tab-columns") < html.index("epiTab(this,'tab-resources')")
    assert "tab-columns" not in page([])


def test_the_tab_is_hidden_from_anonymous_visitors_of_a_restricted_dataset():
    schemas = table_schemas([resource(SCHEMA)])
    assert "tab-columns" not in page(schemas, restricted=True)
    assert "tab-columns" in page(schemas, restricted=True, authenticated=True)
