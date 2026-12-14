"""Hide the runs of chosen models from the dataset search (hide_models.py, snippets/hide_models.html)."""

from pathlib import Path
from types import SimpleNamespace

import jinja2

from ckanext.episerve_theme import hide_models

TEMPLATES = Path(__file__).parents[1] / 'ckanext/episerve_theme/templates'
TIMESFM = 'model__prediction__generic__timesfm'
EPISIM = 'model__prediction__influenza__matsim-episim'


def test_index_adds_the_model_of_a_run_as_one_value():
    assert hide_models.index({'extras_model': f' {TIMESFM} '})['vocab_model'] == [TIMESFM]
    assert 'vocab_model' not in hide_models.index({'name': 'q1'})
    assert 'vocab_model' not in hide_models.index({'extras_model': 'a model" OR *:*'})


def test_hidden_keeps_valid_names_once_in_order():
    assert hide_models.hidden(None) == []
    assert hide_models.hidden(TIMESFM) == [TIMESFM]
    assert hide_models.hidden([EPISIM, TIMESFM, EPISIM, 'x" OR y', '']) == [EPISIM, TIMESFM]


def test_exclude_adds_one_not_clause_per_hidden_model():
    params = hide_models.exclude({'fq': 'groups:"type-model-run" +dataset_type:dataset',
                                  'extras': {'ext_hide_model': [EPISIM, TIMESFM]}})
    assert params['fq'] == (f'groups:"type-model-run" +dataset_type:dataset '
                            f'-vocab_model:"{EPISIM}" -vocab_model:"{TIMESFM}"')
    assert hide_models.exclude({'fq': 'a:b', 'extras': {}})['fq'] == 'a:b'
    assert hide_models.exclude({'extras': {'ext_hide_model': TIMESFM}})['fq'] == f'-vocab_model:"{TIMESFM}"'
    assert hide_models.exclude({'q': 'x'}) == {'q': 'x'}


def test_only_and_label():
    assert hide_models.only([EPISIM, TIMESFM]) == f'+vocab_model:("{EPISIM}" OR "{TIMESFM}")'
    assert hide_models.label(EPISIM) == 'matsim-episim'
    assert hide_models.label('plain') == 'plain'


def test_items_lists_the_hidden_models_first_without_a_count():
    rows = hide_models.items([{'name': TIMESFM, 'count': 33}], [EPISIM])
    assert rows == [{'name': EPISIM, 'label': 'matsim-episim', 'count': None, 'hidden': True},
                    {'name': TIMESFM, 'label': 'timesfm', 'count': 33, 'hidden': False}]


def _render(rows, limit=None, more=False):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES)), autoescape=True)
    h = SimpleNamespace(
        episerve_hide_field=lambda: 'vocab_model', episerve_hide_param=lambda: 'ext_hide_model',
        episerve_hide_rows=lambda search_facets: rows,
        add_url_param=lambda new_params: '/dataset/?hide=' + '&'.join(new_params.values()),
        remove_url_param=lambda key, value=None, replace=None: f'/dataset/?remove={key}:{value}:{replace}',
        get_param_int=lambda name: limit, has_more_facets=lambda field, search_facets: more)
    return env.get_template('snippets/hide_models.html').render(
        h=h, _=lambda text: text % {}, title='Hide runs from model', search_facets={})


def test_section_hides_and_shows_models():
    html = _render(hide_models.items([{'name': TIMESFM, 'count': 33}], [EPISIM]), limit=10, more=True)
    assert 'Hide runs from model' in html and 'epi-facet-group epi-hide-group' in html
    assert f'href="/dataset/?remove=ext_hide_model:{EPISIM}:None"' in html
    assert f'Show the runs of {EPISIM}' in html and 'fa-eye-slash' in html
    assert f'href="/dataset/?hide={TIMESFM}"' in html and '<span class="item-count badge ms-auto">33</span>' in html
    assert 'Show more models' in html


def test_section_is_left_out_without_models():
    assert _render([]).strip() == ''
