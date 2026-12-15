"""The "Publication" tab: the view of a publication entry and its templates."""

import json

import jinja2
import pytest

from ckanext.episerve_theme import pathogen_card as pc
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


def render_head(view):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    return env.get_template("package/snippets/publication_head.html").render(view=view, _=lambda text: text)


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
    assert "Open the paper" not in html and "10.1503/cmaj.091807" not in html          # the DOI is in the header
    assert "<h3>Keywords</h3>" in html and "Record version" not in html
    assert "<p class=\"epi-license-p\">First paragraph.</p>" in html and "Second paragraph." in html
    assert 'class="epi-pub-keyword" href="/dataset/?groups=type-publication&amp;tags=Influenza"' in html
    assert "Estimated parameters" not in html and "Tuite" not in html              # title and authors are in the header
    assert "No keywords yet" in render_body(pub.view(package(tags=[])))


def test_the_head_has_authors_then_journal_and_doi():
    html = render_head(pub.view(package()))
    assert "Estimated parameters" not in html                                                  # the title is the header's
    assert "Tuite, A. R.; Greer, A. L." in html
    assert '<p class="epi-pub-doi">Canadian Medical Association Journal · DOI <a href="https://doi.org/10.1503/cmaj.091807"' in html
    assert html.index("Tuite") < html.index("epi-pub-doi")                                   # under the authors
    assert 'href="https://example.org/p"' in render_head(pub.view(package(url="https://example.org/p", extras={"doi": ""})))
    assert "epi-pub-doi" not in render_head(pub.view(package(url="", extras={"doi": "", "venue": ""})))
    assert '<p class="epi-pub-doi">Canadian Medical Association Journal</p>' in render_head(
        pub.view(package(url="", extras={"doi": ""})))                                          # journal alone
    def head(count):
        names = "; ".join(f"Author {n:02d}" for n in range(1, count + 1))
        return render_head(pub.view(package(extras={"authors": names})))

    ten = head(10)
    assert "; ".join(f"Author {n:02d}" for n in range(1, 11)) in ten and "..." not in ten     # up to ten: all
    for count in (11, 40):
        shown = [f"Author {n:02d}" for n in range(1, 6)] + ["..."] + [f"Author {n:02d}" for n in range(count - 4, count + 1)]
        html = head(count)
        assert "; ".join(shown) in html and "Author 06" not in html                           # the first and last five
        assert "<details" not in html and "All authors" not in html                           # nothing to unfold


def test_the_body_escapes_what_the_record_says():
    view = pub.view(package(title="<script>alert(1)</script>", extras={"abstract": "<img src=x onerror=1>"}))
    html = render_body(view) + render_head(view) + render_page(package=package(title=view["title"]), publication=view)
    assert "<script>alert" not in html and "<img src=x" not in html


def test_the_page_opens_the_publication_tab():
    html = render_page(package=package(), publication=pub.view(package()))
    assert "epi-ds-tab active\" type=\"button\" onclick=\"epiTab(this,'tab-publication')" in html
    assert 'id="tab-publication"' in html and "Open the paper" not in html


def test_other_pages_have_no_publication_tab():
    assert "tab-publication" not in render_page("raw-data")


def test_internal_extras_are_not_listed_twice():
    for key in ("record_checksum", "publication_validation", "keywords", "abstract", "authors", "doi"):
        assert key in pub.HIDDEN_EXTRAS
    assert "record_version" not in pub.HIDDEN_EXTRAS


def test_the_page_header_is_the_shared_entry_header():
    html = render_page(package=package(), publication=pub.view(package()))
    assert 'class="epi-entry-head epi-entry-publication' in html and "Estimated parameters" in html
    assert 'epi-entry-subtype">Article</span>' in html and 'epi-entry-date">2009</span>' in html
    assert 'class="epi-pub-authors">Tuite, A. R.; Greer, A. L.</p>' in html
    assert "Canadian Medical Association Journal · DOI <a" in html
    assert html.index("epi-entry-title") < html.index('id="tab-publication"') < html.index("epi-pub-keyword")


def test_the_citation_index_of_an_entry():
    assert pub.index_qids(package(extras={"cited_by": "q1111111, Q2222222 ,junk,,Q3333333"}), "cited_by") == ["Q1111111", "Q2222222", "Q3333333"]
    assert pub.index_qids(package(), "cites_publications") == [] and pub.index_qids(None, "cited_by") == []
    assert pub.search_query(["Q1", "Q2"]) == "extras_qid:(Q1 OR Q2)" and pub.search_query([]) is None


def test_cited_publications_keep_their_order_and_count_the_missing():
    def entry(qid, title, year):
        return {"name": qid.lower(), "title": title, "notes": "Citation " + title,
                "extras": [{"key": "qid", "value": qid}, {"key": "year", "value": year}]}
    found = pub.cited([entry("Q2", "Second", "2021"), entry("Q1", "First", "2020")], ["Q1", "Q3", "Q2"])
    assert [i["title"] for i in found["entries"]] == ["First", "Second"] and found["missing"] == 1
    assert found["entries"][0] == {"name": "q1", "title": "First", "citation": "Citation First", "year": "2020", "doi": ""}


def test_related_entries_are_sorted_by_title_and_a_card_shows_its_pathogen():
    heads = {"b": {"title": "beta", "label": "Pathogen card", "icon": "fa-virus"}, "a": {"title": "Alpha", "label": "Model", "icon": "fa-cube"}}
    cards = {"b": {"pathogen": "SARS-CoV-2", "parameters": [{"name": "Generation time", "subtypes": [], "count": 1, "record": "ev-1"}]}}
    rows = pub.related([{"name": "b", "title": "Pathogen card: beta"}, {"name": "a", "title": "Alpha"}], heads, cards)
    assert [r["title"] for r in rows] == ["Alpha", "SARS-CoV-2"]
    assert rows[0]["parameters"] == [] and rows[1]["icon"] == "fa-virus" and rows[1]["parameters"][0]["record"] == "ev-1"


def test_a_card_lists_the_parameters_it_takes_from_a_paper():
    answer = {"card": {"pathogen": {"species": "Betacoronavirus pandemicum", "short_name": "SARS-CoV-2"},
                       "subtypes": [{"id": "alpha", "name": "Alpha (B.1.1.7)"}, {"id": "delta", "name": "Delta"}],
                       "records": [
                           {"id": "ev-1", "parameter": "serial_interval", "source": {"doi": "10.1/other"}},
                           {"id": "ev-2", "parameter": "generation_time", "subtype": "alpha", "unit": "days", "context": {"age_min": 15},
                            "notes": "Intrinsic generation time. Household study.",
                            "summary": {"mean": 5.5, "uncertainty": [{"statistic": "mean", "limits": [4.7, 6.5], "level": 95, "type": "credible_interval"}]},
                            "source": {"doi": "10.1016/S1473-3099(22)00001-9"}},
                           {"id": "ev-3", "parameter": "generation_time", "subtype": "delta", "source": {"doi": "https://doi.org/10.1016/s1473-3099(22)00001-9"}},
                           {"id": "ev-4", "parameter": "serial_interval", "subtype": "alpha", "source": {"doi": "10.1016/S1473-3099(22)00001-9"}}]}}
    found = pc.cited_parameters(answer, "10.1016/S1473-3099(22)00001-9")
    assert found["pathogen"] == "SARS-CoV-2"
    assert [(p["name"], p["subtypes"], p["count"], p["record"]) for p in found["parameters"]] == [
        ("Generation time", ["Alpha (B.1.1.7)", "Delta"], 2, "ev-2"), ("Serial interval", ["Alpha (B.1.1.7)"], 1, "ev-4")]
    first = found["parameters"][0]["values"][0]
    assert first == {"id": "ev-2", "label": "Alpha (B.1.1.7), age 15+", "estimate": "mean 5.5 days (95% CrI 4.7–6.5)",
                     "note": "Intrinsic generation time."}
    assert pc.cited_parameters(answer, "") is None and pc.cited_parameters({}, "10.1/x") is None


def test_a_publication_page_shows_related_resources_next_to_the_abstract():
    citing = [{"name": "q5", "title": "SARS-CoV-2", "label": "Pathogen card", "icon": "fa-virus",
               "parameters": [{"name": "Generation time", "subtypes": ["Alpha"], "count": 2, "record": "ev-0107",
                               "values": [{"id": "ev-0107", "label": "Alpha", "estimate": "mean 5.5 days", "note": "Intrinsic <i>time</i>."}]}]},
              {"name": "q6", "title": "A <b>model</b>", "label": "Model", "icon": "fa-cube", "parameters": []}]
    html = render_page(package=package(), publication=pub.view(package()), citing=citing)
    assert "epi-pub-grid-2" in html and html.index(">Abstract</h3>") < html.index("Related EPISERVE resources")
    assert 'href="/dataset/q5#ev-0107" title="Intrinsic &lt;i&gt;time&lt;/i&gt;."><span class="epi-rel-sub">Alpha</span>mean 5.5 days</a>' in html
    assert '<span class="epi-rel-param">Generation time</span>' in html
    assert "A &lt;b&gt;model&lt;/b&gt;" in html and "Cited by" not in html
    plain = render_page(package=package(), publication=pub.view(package()))
    assert "Related EPISERVE resources" not in plain and "epi-pub-grid-2" not in plain


def test_a_citing_entry_gets_a_publications_tab():
    cited = {"entries": [{"name": "q9", "title": "A paper", "citation": "Tuite (2009).", "year": "2009"}], "missing": 2}
    html = render_page("raw-data", cited=cited)
    assert "tab-publications" in html and "A paper" in html and "2 more cited publications" in html
    # the number of cited publications is a badge on the tab
    assert '<span>Related Publications</span><span class="epi-tab-count">1</span>' in html
    assert "epi-pub-list" in html and "epi-pub-table" not in html
    assert "tab-publications" not in render_page("raw-data")


def test_a_pathogen_card_lists_its_publications_with_what_it_takes_from_them():
    import json as _json
    from ckanext.episerve_theme import pathogen_card as pc
    answer = {"card": {"records": [
        {"parameter": "basic_reproduction_number", "source": {"doi": "https://doi.org/10.1/A"}},
        {"parameter": "incubation_period", "source": {"doi": "10.1/a"}},
        {"parameter": "basic_reproduction_number", "source": {"doi": "10.1/a"}},
        {"parameter": "serial_interval", "source": {"doi": "10.2/b"}}, {"parameter": "", "source": {"doi": "10.3/c"}}]}}
    assert pc.parameters_by_doi(answer) == {"10.1/a": [pc._name("basic_reproduction_number"), pc._name("incubation_period")],
                                            "10.2/b": [pc._name("serial_interval")]}
    entries = [{"name": "q9", "title": "A paper", "citation": "Tuite (2009).", "year": "2009", "doi": "10.1/A"},
               {"name": "q8", "title": "Not on the card", "citation": "", "year": "", "doi": ""}]
    rows = pc.with_parameters(entries, answer)
    assert rows[0]["parameters"] == [pc._name("basic_reproduction_number"), pc._name("incubation_period")]
    assert rows[1]["parameters"] == [] and pc.with_parameters(entries, None)[0]["parameters"] == []
    html = render_page("pathogen-card", cited={"entries": rows, "missing": 0, "card": True})
    table = html.split('class="epi-card-table epi-pub-table"', 1)[1].split("</table>", 1)[0]
    assert '<td class="epi-pub-n">1.</td>' in table and '<td class="epi-pub-n">2.</td>' in table
    assert table.index("A paper") < table.index("Tuite (2009).") < table.index(
        f'<ul><li>{pc._name("basic_reproduction_number")}</li><li>{pc._name("incubation_period")}</li></ul>')
    assert '<span class="epi-card-hint">–</span>' in table and "epi-pub-list" not in html


def test_the_index_extras_are_hidden_from_additional_info():
    assert {"cites_publications", "cited_by"} <= pub.HIDDEN_EXTRAS


def test_a_publication_page_has_no_license_tab():
    """The licence field is that of the catalogue record, not of the paper, so the tab is left out."""
    html = render_page(package=package(), publication=pub.view(package()))
    assert "License Information" not in html and 'id="tab-license"' not in html
    assert "License Information" in render_page()
