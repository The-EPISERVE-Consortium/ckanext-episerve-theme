"""A draft benchmark (extra ``benchmark_status`` = ``draft``) is shown as a draft: a badge, its description and its
definition file; no leaderboard, no data preview, nothing that presumes the generated files."""

import urllib.request

import pytest

from ckanext.episerve_theme import data_overview, entry_head, labels
from ckanext.episerve_theme import leaderboard as lb
from test_forecast_proxy import proxy  # noqa: F401  (fixture: the plugin with CKAN and Flask stubs)
from test_forecast_template import TEMPLATES, render_page

QID = "Q1797400000123"
DRAFT_BADGE = '<span class="epi-card-badge epi-card-badge-bad">Draft</span>'


def benchmark(status, *files):
    """A benchmark's catalog entry; ``status`` None: the entry has no ``benchmark_status``."""
    extras = [{"key": "dataset_type", "value": "benchmark-data"}]
    if status:
        extras.append({"key": "benchmark_status", "value": status})
    title = "Influenza, 8 weeks" + (" [draft]" if status == "draft" else "")
    return {"id": "id", "name": QID.lower(), "type": "dataset", "state": "active", "title": title,
            "notes": "What the benchmark is about.", "groups": [{"name": "type-benchmark-data"}], "extras": extras,
            "resources": [{"name": f, "url": f"https://doip.example/doip/retrieve/{QID}/{f}"} for f in files]}


def overview(pkg):
    return data_overview.view(pkg, lambda res: res["url"])


def page(pkg):
    return render_page(package=pkg, leaderboard_qid=lb.qid_for(pkg), overview=overview(pkg))


def test_draft_head_shows_draft_badge():
    scenario = (TEMPLATES / "package/snippets/scenario_card_body.html").read_text(encoding="utf-8")
    assert "<span class=\"epi-card-badge epi-card-badge-bad\">{{ _('Draft') }}</span>" in scenario
    pkg = benchmark("draft", "benchmark-definition.json", "fdo.json")
    got = entry_head.head(pkg, pkg["title"])
    assert got["status"] == {"label": "Draft", "style": "draft"}
    assert got["title"] == "Influenza, 8 weeks"
    header = page(pkg).split("</header>", 1)[0]
    assert DRAFT_BADGE in header and "epi-entry-status" not in header
    # a draft has no Overview tab, so the header shows its description
    assert "What the benchmark is about." in header


def test_draft_has_no_leaderboard_tab_and_no_api_call(monkeypatch, proxy):
    pkg = benchmark("draft", "benchmark-definition.json", "fdo.json")
    assert lb.qid_for(pkg) is None
    html = page(pkg)
    assert "tab-leaderboard" not in html and "/leaderboard-view/" not in html
    module, state = proxy
    state["package"] = pkg
    fetched = []
    monkeypatch.setattr(module.urllib.request, "urlopen", lambda *a, **k: fetched.append(a))
    assert module.leaderboard_view(QID.lower()).status_code == 404
    assert not fetched


# the sync adds the generated files of a benchmark being finalized before it lifts the draft marker
@pytest.mark.parametrize("files", [("benchmark-definition.json", "fdo.json"),
                                   ("benchmark-definition.json", "fdo.json", "input.parquet", "reference.parquet")])
def test_draft_has_no_data_preview(files):
    pkg = benchmark("draft", *files)
    assert overview(pkg) is None
    html = page(pkg)
    assert "tab-overview" not in html and "data-overview" not in html
    assert "reference.parquet</code>" not in html


@pytest.mark.parametrize("status", ["final", None])
def test_final_and_unmarked_benchmarks_unchanged(status):
    pkg = benchmark(status, "benchmark-definition.json", "fdo.json", "input.parquet", "reference.parquet")
    assert lb.qid_for(pkg) == QID
    assert overview(pkg)["kind"] == "benchmark"
    assert entry_head.head(pkg, pkg["title"])["status"] is None
    html = page(pkg)
    header = html.split("</header>", 1)[0]
    assert "Draft" not in header and "What the benchmark is about." not in header
    assert 'id="tab-overview"' in html and 'id="tab-leaderboard"' in html


def test_status_label():
    assert labels.label("benchmark_status", "benchmark-data") == "Status"
    assert labels.value("benchmark_status", "draft") == "Draft"
    assert labels.value("benchmark_status", "final") == "Final"
    assert labels.value("benchmark_status", "retired") == "Retired"
    # "modified" of a draft is its last edit: no files have been generated
    assert labels.label("modified", "benchmark-draft") == "Last changed"
    info = (TEMPLATES / "package/snippets/additional_info.html").read_text(encoding="utf-8")
    assert "'benchmark-draft' if h.get_pkg_dict_extra(pkg_dict, 'benchmark_status') == 'draft'" in info
