"""The Changes page of a pathogen card."""

from pathlib import Path

import jinja2
import pytest

from ckanext.episerve_theme.card_diff import text_diff, view

RELEASES = [{"version": "1.0", "published_at": "2026-12-16T10:00:00Z"},
            {"version": "1.1", "published_at": "2026-12-17T10:00:00Z"}]


def diff(records=(), fields=()):
    return {"qid": "Q1", "from": {"release": "1.0"}, "to": {"release": "1.1"},
            "records": list(records), "fields": list(fields)}


ADDED = {"id": "ev-0025", "change": "added", "record": {
    "parameter": "hospitalisation_risk", "unit": "%", "summary": {"mean": 10.8},
    "context": {"country": "United States", "sample_size": 7828},
    "source": {"url": "https://www.cdc.gov/measles/", "title": "CDC", "year": 2026}}}


def test_an_added_estimate():
    r = view(diff([ADDED]), RELEASES)["records"][0]
    assert r["kind"] == "added" and r["parameter"] == "Hospitalisation risk"
    assert r["estimate"] == ["mean 10.8%"] and "n = 7828" in r["context"]
    assert r["source"]["url"] == "https://www.cdc.gov/measles/"


def test_a_changed_value():
    entry = {"id": "ev-0001", "change": "changed", "about": {"parameter": "serial_interval"},
             "fields": [{"field": "summary.mean", "old": 11.2, "new": 11.6}]}
    r = view(diff([entry]), RELEASES)["records"][0]
    assert r["parameter"] == "Serial interval"
    assert r["fields"] == [{"label": "Mean", "old": "11.2", "new": "11.6"}]


def test_review_marks_are_one_line():
    entries = [{"id": f"ev-000{n}", "change": "changed", "fields": [{"field": "review", "old": "unchecked", "new": "checked"}]}
               for n in (1, 2)]
    v = view(diff(entries), RELEASES)
    assert v["records"] == [] and v["reviewed"] == [{"text": "2 estimates marked as checked", "ids": "ev-0001, ev-0002"}]


def test_text_is_compared_by_sentence_and_far_sentences_fold():
    old = "One. Two. Three. Four. Five. Six."
    new = "One. Two changed. Three. Four. Five. Six."
    assert text_diff(old, new) == [
        {"kind": "same", "lines": ["One."]}, {"kind": "del", "lines": ["Two."]}, {"kind": "add", "lines": ["Two changed."]},
        {"kind": "same", "lines": ["Three."]}, {"kind": "skip", "lines": ["Four.", "Five.", "Six."]},
    ]


def test_versions_for_the_picker_newest_first():
    assert [v["version"] for v in view(diff(), RELEASES)["versions"]] == ["1.1", "1.0"]


@pytest.mark.parametrize("answer", [None, "x", {}, {"records": None}])
def test_not_a_diff(answer):
    assert view(answer, RELEASES) is None


def render(**extra):
    templates = Path(__file__).resolve().parents[1] / "ckanext/episerve_theme/templates"
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(templates), autoescape=True)
    return env.get_template("package/snippets/card_changes_body.html").render(
        _=lambda text: text, title="Card", card_url="/dataset/q1", api_url="", message="", **extra)


def test_the_page_escapes_what_the_card_says():
    notes = {"field": "notes", "old": "a" * 130 + " <script>old()</script>.", "new": "b" * 130 + " <script>new()</script>."}
    html = render(view=view(diff([ADDED], [notes]), RELEASES))
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "1 estimate added" in html and "notes edited" in html and "ev-0025" in html


def test_the_page_without_changes():
    assert "No changes between these two versions" in render(view=view(diff(), RELEASES))


def test_the_page_says_why_there_is_nothing():
    assert "Card" in render(view=None)
