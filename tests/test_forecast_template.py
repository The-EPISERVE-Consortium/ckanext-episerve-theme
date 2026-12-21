"""Render the real run page with minimal CKAN snippet and helper fixtures."""

from pathlib import Path
from types import SimpleNamespace

import json
import jinja2
from jinja2 import nodes
from jinja2.ext import Extension
from markupsafe import Markup
import pytest

from ckanext.episerve_theme import entry_head, pathogen_card, run_overview

TEMPLATES = Path(__file__).parents[1] / 'ckanext/episerve_theme/templates'


class Snippets(Extension):
    """Implement the two CKAN tags needed to render the unmodified page."""

    tags = {'snippet', 'asset', 'link_for'}

    def parse(self, parser):
        """Parse a CKAN snippet call and its keyword arguments.

        Args:
            parser: Jinja parser positioned on a custom tag.

        Returns:
            Output node rendering a fixture asset or the actual snippet template.
        """
        token = next(parser.stream)
        filename = parser.parse_expression()
        keywords = []
        while parser.stream.skip_if('comma'):
            key = parser.stream.expect('name').value
            parser.stream.expect('assign')
            keywords.append(nodes.Keyword(key, parser.parse_expression()))
        call = self.call_method('render', [nodes.ContextReference(), nodes.Const(token.value), filename], keywords)
        return nodes.Output([call]).set_lineno(token.lineno)

    def render(self, context, tag, filename, **kwargs):
        """Render actual forecast snippets while stubbing unrelated tab content.

        Args:
            context: Parent template context.
            tag: Asset or snippet tag.
            filename: Requested template or bundle.
            **kwargs: Snippet variables.

        Returns:
            Safe HTML produced by the template or asset fixture.
        """
        if tag == 'asset':
            return Markup('<script src="/static/forecast_preview.js"></script>')
        if filename not in ('package/snippets/forecast_preview.html', 'package/snippets/simulation_preview.html',
                            'package/snippets/pathogen_card.html', 'package/snippets/scenario_card.html',
                            'package/snippets/pathogen_card_api.html', 'package/snippets/model_inputs.html',
                            'package/snippets/leaderboard.html',
                            'package/snippets/publication.html', 'package/snippets/publication_links.html',
                            'package/snippets/publication_head.html', 'package/snippets/entry_head_row.html', 'package/snippets/entry_head_actions.html',
                            'package/snippets/version_banner.html', 'package/snippets/data_overview.html',
                            'package/snippets/model_card.html', 'package/snippets/run_overview.html',
                            'package/snippets/param_list.html', 'package/snippets/file_list.html', 'package/snippets/columns.html'):
            return ''
        return Markup(self.environment.get_template(filename).render({**context.get_all(), **kwargs}))


def render_page(entry_type='model-run', restricted=False, authenticated=False, package=None, run_header=None,
                card_qid=None, simulation=None, scenario_qid=None, publication=None, cited=None, citing=None,
                can_edit=False, overview=None, model_card=None, leaderboard_qid=None, table_schemas=None):
    """Render package/read.html using the real forecast tab markup.

    Args:
        entry_type: Catalog entry kind.
        restricted: Whether anonymous file access is hidden.
        authenticated: Whether the fixture visitor is signed in.
        package: Optional real catalog metadata for header validation.
        run_header: Optional prepared run header for template validation.
        simulation: What the ``episerve_simulation`` helper reports (None: not a simulation run).
        publication: What the ``episerve_publication`` helper reports (None: not a publication).
        overview: What the ``episerve_data_overview`` helper reports (None: no Overview tab of a dataset).

    Returns:
        Complete page HTML suitable for unit and browser validation.
    """
    loader = jinja2.ChoiceLoader([
        jinja2.DictLoader({'package/read_base.html': '{% block primary %}{% endblock %}'}),
        jinja2.FileSystemLoader(TEMPLATES),
    ])
    env = jinja2.Environment(loader=loader, extensions=[Snippets], autoescape=True)
    pkg = {'id': 'id', 'name': 'q1793997474911', 'type': 'dataset', 'state': 'active', 'notes': '',
           'resources': [], 'groups': [{'name': 'type-model-run'}] if entry_type == 'group-only-model-run' else [], 'extras': [{'key': 'dataset_type', 'value': entry_type},
                                      {'key': 'access', 'value': 'restricted' if restricted else 'open'}]}
    pkg = package if package is not None else pkg
    helpers = SimpleNamespace(
        episerve_version=lambda pkg: None, episerve_run_header=lambda pkg: run_header,
        episerve_simulation=lambda pkg: simulation, episerve_run_overview=lambda pkg, header: run_overview.view(pkg, header, None, {}, {}), episerve_data_overview=lambda pkg: overview, episerve_entry_head=entry_head.head,
        url_for_static=lambda path: '/static' + path, episerve_signed_url=lambda url: url,
        render_markdown=lambda text: Markup('<p>' + text + '</p>'), get_translated=lambda pkg, key: pkg.get(key) or '',
        url_for=lambda route, id=None, **kwargs: (
            "/api/3/action/" + kwargs["logic_function"] if route == "api.action"
            else "/dataset/?q=" + kwargs["q"] + ("&groups=" + kwargs["groups"] if "groups" in kwargs else "") if route == "dataset.search"
            else "/dataset/" + id + ("?version=" + kwargs["version"] if kwargs.get("version") else "")),
        get_pkg_dict_extra=lambda pkg, key: next((e['value'] for e in pkg['extras'] if e['key'] == key), None),
        episerve_model_card=lambda extras: model_card, episerve_lineage_qid=lambda pkg: None,
        episerve_leaderboard_qid=lambda pkg: leaderboard_qid,
        episerve_table_schemas=lambda pkg: table_schemas or [],
        check_access=lambda *args: can_edit, dataset_display_name=lambda pkg: 'Model run fixture',
        episerve_with_created=lambda pkg: pkg, episerve_pathogen_card_qid=lambda pkg: card_qid,
        episerve_scenario_card_qid=lambda pkg: scenario_qid, episerve_publication=lambda pkg: publication,
        episerve_cited_publications=lambda pkg: cited or {'entries': [], 'missing': 0}, episerve_citing_entries=lambda pkg: citing or [],
        episerve_pathogen_card_examples=lambda pkg: pathogen_card.api_examples(pkg, 'https://api.example'),
    )
    return env.get_template('package/read.html').render(pkg=pkg, h=helpers, _=lambda text: text,
                                                        current_user=SimpleNamespace(is_authenticated=authenticated))


@pytest.mark.parametrize('entry_type,restricted,authenticated,visible', [
    ('model-run', False, False, True), ('group-only-model-run', False, False, True), ('model-run', True, False, False),
    ('model-run', True, True, True), ('raw-data', False, False, False), ('model', False, False, False),
])
def test_forecast_tab_is_scoped_to_permitted_model_run_pages(entry_type, restricted, authenticated, visible):
    """Keep other entry kinds and anonymous restricted runs unchanged.

    Args:
        entry_type: Entry kind under test.
        restricted: Whether source file tabs require authentication.
        authenticated: Fixture login state.
        visible: Expected presence of the forecast tab.
    """
    html = render_page(entry_type, restricted, authenticated)
    # the run's own tab is called "Overview", like the first tab of every type
    assert ("epiTab(this,'tab-forecast'); epiForecast()\"><i class=\"fa fa-chart-line\" aria-hidden=\"true\"></i>"
            "<span>Overview</span></button>" in html) is visible
    assert ('id="tab-forecast"' in html) is visible
    if visible:
        assert 'style="display:none"' in html
        assert 'data-qid="q1793997474911"' in html
        assert 'epiForecast()' in html
        assert html.index("epiTab(this,'tab-forecast')") < html.index("epiTab(this,'tab-resources')")
        assert "epi-ds-tab active\" type=\"button\" onclick=\"epiTab(this,'tab-forecast')" in html
        assert '<div class="epi-pane" id="tab-forecast">' in html
        assert '<div class="epi-pane" id="tab-resources" style="display:none">' in html


def test_run_header_retains_links_and_escapes_recorded_sql():
    """Render linked provenance and collapsed SQL without interpreting source text."""
    header = {'title': 'Test model run', 'model': 'model__test', 'model_qid': 'Q123', 'model_version': 'a' * 64,
              'sources': [{'qid': 'Q456', 'title': '<script>source</script>', 'version': 'b' * 64}],
              'sql': ['SELECT \'<script>alert(1)</script>\''], 'notes': ''}
    html = render_page(run_header=header)
    assert '/dataset/q123?version=' + 'a' * 64 in html
    assert '/dataset/q456?version=' + 'b' * 64 in html
    assert '<details class="epi-run-sql' in html
    assert '&lt;script&gt;source&lt;/script&gt;' in html
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in html
    assert '<script>source</script>' not in html


def test_the_forecast_chart_gets_the_titles_of_the_run_inputs_as_escaped_json():
    """The chart shows the input's title above it; the title stays inert text inside the attribute."""
    header = {'title': 'Test model run', 'model': 'model__test', 'model_qid': 'Q123', 'model_version': 'a' * 64,
              'sources': [{'qid': 'Q456', 'title': "Berlin's <b>COVID</b>", 'version': 'b' * 64}], 'sql': [], 'notes': ''}
    html = render_page(run_header=header)
    attribute = html.split("data-inputs='", 1)[1].split("'", 1)[0]
    assert '<' not in attribute and '\\u0027' in attribute  # the quote cannot end the attribute
    data = json.loads(attribute)
    assert data[0]['qid'] == 'Q456' and data[0]['title'] == "Berlin's <b>COVID</b>"


@pytest.mark.parametrize('entry_type,restricted,authenticated,visible', [
    ('model-run', False, False, True), ('model-run', True, False, False), ('model', False, False, False),
])
def test_simulation_runs_get_a_simulation_tab_instead_of_input_and_forecast(entry_type, restricted, authenticated, visible):
    """A run of a simulation model opens on its Simulation tab and has no Input & Forecast tab.

    Args:
        entry_type: Entry kind under test.
        restricted: Whether source file tabs require authentication.
        authenticated: Fixture login state.
        visible: Expected presence of the simulation tab.
    """
    html = render_page(entry_type, restricted, authenticated, simulation={'file': 'states.parquet', 'output_url': "https://doip.example/Q1/output/it's.parquet"})
    assert 'Input &amp; Forecast' not in html and 'id="tab-forecast"' not in html
    assert ('id="tab-simulation"' in html) is visible
    if visible:
        assert "epi-ds-tab active\" type=\"button\" onclick=\"epiTab(this,'tab-simulation'); epiSimulation()" in html
        assert '<div class="epi-pane" id="tab-simulation">' in html
        assert 'class="epi-simulation" data-qid="q1793997474911"' in html
        assert "data-simulation='{\"file\": \"states.parquet\", \"output_url\": \"https://doip.example/Q1/output/it\\u0027s.parquet\"}'" in html
        assert '<div class="epi-pane" id="tab-resources" style="display:none">' in html


def _entry(group, notes):
    """A catalog entry of the type ``group`` with the description ``notes``."""
    return {'id': 'id', 'name': 'q1793997474911', 'type': 'dataset', 'state': 'active', 'notes': notes,
            'title': 'T', 'resources': [], 'groups': [{'name': group}], 'extras': []}


def test_a_long_description_shows_its_first_lines_and_a_show_more_button():
    html = render_page(package=_entry('type-raw-data', 'Daily weather of Berlin.'))
    assert '<div class="epi-ds-desc" data-epi-clamp><p>Daily weather of Berlin.</p></div>' in html
    assert 'class="epi-desc-more" hidden' in html and "line * 4.5" in html  # shown only when longer than four lines


@pytest.mark.parametrize('group', ['type-benchmark-data', 'type-scenario-card'])
def test_benchmarks_and_scenario_cards_have_no_description_in_the_header(group):
    """Their Overview says it: the benchmark's target and windows, the scenario card's Summary."""
    html = render_page(package=_entry(group, 'Generated model input.'))
    assert 'Generated model input' not in html and 'data-epi-clamp' not in html


def test_a_model_links_all_its_runs_within_ckan():
    html = render_page(package=_entry('type-model', 'Zero-shot forecast.'))
    nav = html.split('class="epi-entry-nav"', 1)[1].split('</div>', 1)[0]
    assert '<a href="/dataset/?q=extras_model_qid:Q1793997474911&amp;groups=type-model-run">' in nav and 'All runs of this model</a>' in nav
    assert 'All runs of this model' not in render_page(package=_entry('type-raw-data', 'x'))


@pytest.mark.parametrize('group,kind', [('type-pathogen-card', 'pathogen-card'), ('type-raw-data', 'dataset'),
                                        ('type-model', 'model'), ('type-benchmark-data', 'benchmark')])
def test_every_type_has_its_icon_and_the_waves(group, kind):
    html = render_page(package=_entry(group, 'Text.'))
    assert "--epi-waves: url('/static/episerve_theme/icons/waves.svg')" in html
    assert f'src="/static/episerve_theme/icons/{kind}.png"' in html
    icons = Path(TEMPLATES).parent / 'public' / 'episerve_theme' / 'icons'
    assert (icons / f'{kind}.png').is_file() and (icons / 'waves.svg').is_file()


def test_a_model_with_a_card_shows_its_description_in_the_summary_not_the_header():
    from ckanext.episerve_theme import model_card as mc

    card = mc.model_card([{"key": "model_task", "value": '{"type": "forecast", "frequency": "weekly"}'}])
    html = render_page(package=_entry('type-model', 'Zero-shot forecast.'), model_card=card)
    assert 'data-epi-clamp' not in html and 'All runs of this model' in html
    summary = html.split('<h3>Summary</h3>', 1)[1].split('Model at a glance', 1)[0]
    assert '<p>Zero-shot forecast.</p>' in summary
