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
                                "withdrawn": "", "shown": True}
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
