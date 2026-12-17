"""The published versions of a card on its catalog page."""

import pytest

from ckanext.episerve_theme import pathogen_card as pc, scenario_card as sc
from ckanext.episerve_theme.card_versions import versions_view
import test_pathogen_card as P
import test_scenario_card as S

C10, C11 = "b" * 64, "c" * 64
RELEASES = [
    {"version": "1.0", "commit": C10, "sha256": "d" * 64, "published_at": "2026-12-16T10:00:00Z",
     "withdrawn": {"at": "2026-12-20T10:00:00Z", "reason": "wrong <table>"}},
    {"version": "1.1", "commit": C11, "sha256": "e" * 64, "published_at": "2026-12-18T10:00:00Z"},
]


def test_versions_newest_first_with_the_one_shown_marked():
    v = versions_view({"version": C11, "card_version": "1.1", "releases": RELEASES, "unpublished_changes": True})
    assert [r["version"] for r in v["versions"]] == ["1.1", "1.0"]
    assert v["versions"][0] == {"version": "1.1", "commit": C11, "short": "cccccccc", "date": "2026-12-18",
                                "withdrawn": "", "shown": True, "has_previous": False}
    assert v["versions"][1]["withdrawn"] == "wrong <table>"
    assert v["unpublished_changes"] is True and v["withdrawn"] == ""


@pytest.mark.parametrize("releases", [None, "x", [1], [{"version": "1.0"}]])
def test_malformed_releases_give_no_versions(releases):
    assert versions_view({"releases": releases})["versions"] == []


@pytest.mark.parametrize("render", [
    lambda a: P.render_body(pc.view(P.answer(**a))),
    lambda a: S.render_body(sc.view(S.answer(**a))),
], ids=["pathogen", "scenario"])
def test_a_published_card_shows_its_version_and_the_others(render):
    html = render({"status": "published", "version": C11, "card_version": "1.1", "releases": RELEASES,
                   "unpublished_changes": True})
    assert "Version 1.1" in html and f'?version={C10}' in html
    assert "changed since" in html
    assert "wrong &lt;table&gt;" in html and "wrong <table>" not in html


@pytest.mark.parametrize("render", [
    lambda a: P.render_body(pc.view(P.answer(**a))),
    lambda a: S.render_body(sc.view(S.answer(**a))),
], ids=["pathogen", "scenario"])
def test_a_withdrawn_version_says_so(render):
    html = render({"status": "withdrawn", "version": C10, "card_version": "1.0", "releases": RELEASES})
    assert ">Withdrawn</span>" in html and ">Published</span>" not in html and ">Draft</span>" not in html


@pytest.mark.parametrize("render", [
    lambda a: P.render_body(pc.view(P.answer(**a))),
    lambda a: S.render_body(sc.view(S.answer(**a))),
], ids=["pathogen", "scenario"])
def test_a_card_that_was_never_published_is_a_draft_without_versions(render):
    html = render({"status": "draft"})
    assert ">Draft</span>" in html and "Versions" not in html


THREE = [
    {"version": v, "commit": c * 64, "sha256": "d" * 64, "published_at": "2026-12-16T10:00:00Z"}
    for v, c in (("1.0", "1"), ("1.1", "2"), ("1.2", "3"))
]


def test_only_a_version_with_an_older_usable_one_has_a_previous():
    assert [r["has_previous"] for r in versions_view({"releases": THREE})["versions"]] == [True, True, False]
    withdrawn = [{**THREE[0], "withdrawn": {"reason": "wrong"}}, *THREE[1:]]
    assert [r["has_previous"] for r in versions_view({"releases": withdrawn})["versions"]] == [True, False, False]


def test_a_pathogen_card_links_the_changes_of_a_version():
    from jinja2 import DictLoader, Environment
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1]
              / "ckanext/episerve_theme/templates/package/snippets/card_state.html").read_text()
    env = Environment(loader=DictLoader({"t": source}), autoescape=True)
    env.globals["_"] = lambda text: text
    view = {"status": "published", "valid": True, **versions_view({"releases": THREE[:2]})}
    html = env.get_template("t").render(view=view, diff_base="https://api.example/pathogen-cards/Q1")
    assert html.count("Show changes") == 1
    assert 'href="https://api.example/pathogen-cards/Q1/diff?to=1.1"' in html
    assert "commit <code" not in html


def test_a_scenario_card_keeps_the_commit():
    html = S.render_body(sc.view(S.answer(status="published", version=C11, card_version="1.1", releases=RELEASES)))
    assert "Show changes" not in html and "commit <code" in html
