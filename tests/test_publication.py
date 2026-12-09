"""The "Publication" tab: the view of a publication entry and its templates."""

import json

import jinja2
import pytest

from ckanext.episerve_theme import publication as pub
from test_forecast_template import TEMPLATES, render_page

QID = "Q1892357895797"


def package(**changes):
    """A publication entry as CKAN returns it."""
    extras = {"dataset_type": "publication", "qid": QID, "authors": "Tuite, A. R.; Greer, A. L.", "year": "2009",
              "venue": "Canadian Medical Association Journal", "doi": "10.1503/cmaj.091807", "publication_type": "article",
              "record_version": "0.1.0", "publication_valid": "true", "keywords": "epidemiological-parameters,influenza",
              "abstract": "First paragraph.\n\nSecond paragraph.", "access": "open", "record_checksum": "x", "fdo_checksum": "y",
              "publication_validation": json.dumps({"issues": []})}
    extras.update(changes.pop("extras", {}))
    pkg = {"id": "id", "type": "dataset", "state": "active", "notes": "", "resources": [],
           "name": QID.lower(), "title": "Estimated parameters", "url": "https://doi.org/10.1503/cmaj.091807",
           "groups": [{"name": "type-publication"}],
           "tags": [{"name": "Epidemiological parameters"}, {"name": "Influenza"}],
           "extras": [{"key": k, "value": v} for k, v in extras.items()]}
    pkg.update(changes)
    return pkg


def render_body(view):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    return env.get_template("package/snippets/publication.html").render(view=view, _=lambda text: text)


def test_qid_of_a_publication_entry():
    assert pub.qid_for(package()) == QID
    assert pub.qid_for(package(groups=[], extras={"dataset_type": "raw-data"})) is None
    assert pub.qid_for(package(name="not-a-qid")) is None
    assert pub.qid_for(None) is None and pub.view({"name": "q1"}) is None


def test_the_view():
    view = pub.view(package())
    assert view["authors"] == ["Tuite, A. R.", "Greer, A. L."] and view["year"] == "2009"
    assert view["type"] == "Article" and view["venue"] == "Canadian Medical Association Journal"
    assert view["doi"] == "10.1503/cmaj.091807" and view["doi_url"] == "https://doi.org/10.1503/cmaj.091807"
    assert view["abstract"] == ["First paragraph.", "Second paragraph."]
    assert [k["name"] for k in view["keywords"]] == ["Epidemiological parameters", "Influenza"]
    assert view["keywords"][1]["url"] == "/dataset/?groups=type-publication&tags=Influenza"
    assert view["valid"] is True and view["errors"] == [] and view["version"] == "0.1.0"


def test_a_sparse_publication():
    view = pub.view(package(url="", tags=[], extras={"authors": "", "year": "", "venue": "", "doi": "", "abstract": "",
                                                    "publication_type": "", "keywords": ""}))
    assert view["authors"] == [] and view["doi_url"] == "" and view["abstract"] == [] and view["keywords"] == []
    html = render_body(view)
    assert "No abstract is stored" in html and "Open the paper" not in html


def test_a_doi_is_encoded_and_a_url_must_be_http():
    assert pub.view(package(extras={"doi": "10.1002/(SICI)1097<x>"}))["doi_url"] == "https://doi.org/10.1002/(SICI)1097%3Cx%3E"
    assert pub.view(package(url="javascript:alert(1)"))["url"] == ""


def test_validation_issues():
    issues = [{"severity": "error", "path": "keywords/0", "message": "'x' is not in the keyword vocabulary"},
              {"severity": "warning", "path": "fdo:profile/license", "message": "missing"}]
    view = pub.view(package(extras={"publication_valid": "false", "publication_validation": json.dumps({"issues": issues})}))
    assert view["valid"] is False and len(view["errors"]) == 1 and len(view["warnings"]) == 1
    html = render_body(view)
    assert "Publication record invalid" in html and "not in the keyword vocabulary" in html
    assert pub.view(package(extras={"publication_validation": "not json"}))["errors"] == []


def test_the_body():
    html = render_body(pub.view(package()))
    assert "Tuite, A. R., Greer, A. L." in html
    assert 'href="https://doi.org/10.1503/cmaj.091807"' in html and "Open the paper" in html
    assert "<p class=\"epi-license-p\">First paragraph.</p>" in html and "Second paragraph." in html
    assert "Keywords" not in html                       # the keywords are in the page header


def test_the_head_is_editorial():
    html = render_body(pub.view(package()))
    assert 'class="epi-pub-type">Article' in html and 'class="epi-pub-date">2009' in html
    assert 'class="epi-pub-date">Canadian Medical Association Journal' in html
    assert '<h2 class="epi-pub-title">Estimated parameters</h2>' in html
    assert "Tuite, A. R., Greer, A. L." in html and "[...]" not in html          # two authors: all shown
    many = pub.view(package(extras={"authors": "A. One; B. Two; C. Three; D. Four; E. Five"}))
    assert many["authors_short"] == ["A. One", "B. Two"] and many["authors_last"] == "E. Five"
    html = render_body(many)
    assert "A. One, B. Two, [...]<br>E. Five" in html and "All authors (5)" in html and "C. Three" in html
    other = render_body(pub.view(package(extras={"publication_type": "preprint", "year": "", "venue": ""})))
    assert "Preprint" in other and 'class="epi-pub-date"' not in other


def test_the_body_escapes_what_the_record_says():
    html = render_body(pub.view(package(title="<script>alert(1)</script>", extras={"abstract": "<img src=x onerror=1>"})))
    assert "<script>alert" not in html and "<img src=x" not in html


def test_the_page_opens_the_publication_tab():
    html = render_page(package=package(), publication=pub.view(package()))
    assert "epi-ds-tab active\" type=\"button\" onclick=\"epiTab(this,'tab-publication')" in html
    assert 'id="tab-publication"' in html and "Open the paper" in html


def test_other_pages_have_no_publication_tab():
    assert "tab-publication" not in render_page("raw-data")


def test_internal_extras_are_not_listed_twice():
    for key in ("record_checksum", "publication_validation", "keywords", "abstract", "authors", "doi"):
        assert key in pub.HIDDEN_EXTRAS
    assert "record_version" not in pub.HIDDEN_EXTRAS


def test_the_header_lists_the_keywords_instead_of_the_title():
    html = render_page(package=package(), publication=pub.view(package()))
    assert 'class="epi-pub-keyword" href="/dataset/?groups=type-publication&amp;tags=Influenza"' in html
    assert '<h1 class="epi-ds-title">' not in html
    assert '<h1 class="epi-ds-title">' in render_page("raw-data")
