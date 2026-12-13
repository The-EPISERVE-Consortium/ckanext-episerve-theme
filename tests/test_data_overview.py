"""The Overview tab of datasets and benchmarks: which files it reads, where it is on the page, and (in Node)
what the browser reads from the end of a Parquet file."""

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ckanext.episerve_theme import data_overview
from test_forecast_template import render_page

ROOT = Path(__file__).parents[1]
SOURCE = ROOT / 'ckanext/episerve_theme/fanstatic/data_overview.js'
HYPARQUET = ROOT / 'ckanext/episerve_theme/fanstatic/vendor/hyparquet.min.js'
DATA = Path(__file__).parent / 'data'


def package(group, *names):
    return {'groups': [{'name': group}], 'extras': [],
            'resources': [{'name': n, 'url': 'https://doip.example/doip/retrieve/Q1/' + n} for n in names]}


def signed(res):
    return res['url'] + '?sig=x'


def test_a_dataset_reads_its_first_parquet_file():
    pkg = package('type-raw-data', 'fdo.json', 'cases.parquet', 'more.parquet')
    assert data_overview.view(pkg, signed) == {
        'kind': 'dataset', 'file': 'cases.parquet', 'url': 'https://doip.example/doip/retrieve/Q1/cases.parquet?sig=x',
        'fdo_url': 'https://doip.example/doip/retrieve/Q1'}


def test_the_record_comes_from_doip_in_the_version_shown():
    """The record DOIP serves (the uploaded fdo.json can be older), without the signature, with the version."""
    pkg = package('type-raw-data', 'fdo.json', 'cases.parquet')
    at = lambda res: res['url'] + ('?version=abc&exp=1&sig=x' if res['name'].endswith('.parquet') else '')
    assert data_overview.view(pkg, at)['fdo_url'] == 'https://doip.example/doip/retrieve/Q1?version=abc'
    # a Parquet file elsewhere: the uploaded fdo.json, or nothing
    other = {'groups': [{'name': 'type-raw-data'}], 'extras': [], 'resources': [
        {'name': 'fdo.json', 'url': 'https://ckan.example/download/fdo.json'}, {'name': 'a.parquet', 'url': 'https://x.example/a.parquet'}]}
    assert data_overview.view(other, lambda r: r['url'])['fdo_url'] == 'https://ckan.example/download/fdo.json'
    assert data_overview.view({**other, 'resources': other['resources'][1:]}, lambda r: r['url'])['fdo_url'] == ''


def test_a_dataset_without_a_parquet_file_has_no_overview():
    assert data_overview.view(package('type-raw-data', 'fdo.json', 'cases.csv'), signed) is None


def test_a_benchmark_reads_its_definition_and_input():
    pkg = package('type-benchmark-data', 'fdo.json', 'input.parquet', 'reference.parquet', 'benchmark-definition.json')
    view = data_overview.view(pkg, signed)
    assert view['kind'] == 'benchmark'
    assert view['definition_url'].endswith('/benchmark-definition.json?sig=x')
    assert view['input_url'].endswith('/input.parquet?sig=x')
    assert data_overview.view(package('type-benchmark-data', 'input.parquet'), signed) is None


@pytest.mark.parametrize('group', ['type-model', 'type-model-run', 'type-pathogen-card', 'type-scenario-card',
                                   'type-publication'])
def test_other_types_have_no_data_overview(group):
    assert data_overview.view(package(group, 'output.parquet', 'input.parquet', 'benchmark-definition.json'),
                              signed) is None


def test_the_overview_tab_comes_first_and_opens():
    html = render_page('raw-data', overview={'kind': 'dataset', 'file': 'a.parquet', 'url': 'https://doip.example/a'})
    tabs = html[html.index('epi-ds-tabs'):html.index('epi-ds-tab-content')]
    assert tabs.index("tab-overview") < tabs.index("tab-resources")
    # the Overview has the type's icon (the header pill's), every other tab its own
    assert ("epi-ds-tab active\" type=\"button\" onclick=\"epiTab(this,'tab-overview')\">"
            "<i class=\"fa fa-database\" aria-hidden=\"true\"></i><span>Overview</span></button>") in html
    assert '<i class="fa fa-folder-open" aria-hidden="true"></i><span>Resources</span>' in html
    assert '<div class="epi-pane" id="tab-overview">' in html
    assert '<div class="epi-pane" id="tab-resources" style="display:none">' in html
    assert 'data-overview=' in html


def test_restricted_datasets_hide_the_overview_from_anonymous_visitors():
    overview = {'kind': 'dataset', 'file': 'a.parquet', 'url': 'https://doip.example/a'}
    assert 'tab-overview' not in render_page('raw-data', restricted=True, overview=overview)
    assert 'tab-overview' in render_page('raw-data', restricted=True, authenticated=True, overview=overview)


def test_the_page_links_only_within_ckan():
    """The Overview's links are CKAN dataset pages; the file links stay in data attributes for the script."""
    snippet = (ROOT / 'ckanext/episerve_theme/templates/package/snippets/data_overview.html').read_text()
    assert 'href=' not in snippet
    assert 'api.episerve' not in SOURCE.read_text()


@pytest.mark.skipif(not shutil.which('node'), reason='Node is needed to exercise browser functions')
@pytest.mark.parametrize('name,rows,columns,dates', [
    ('overview_text_dates.parquet', 60, 3, ['2020-01-01', '2020-01-03']),
    ('overview_typed_dates.parquet', 10, 2, ['2021-08-01', '2021-08-10']),
])
def test_the_facts_come_from_the_end_of_the_file(name, rows, columns, dates):
    """Rows, columns and the first and last date are read from the footer only (one small Range request)."""
    script = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const [source, hyparquet, file, rows, columns, dates] = process.argv.slice(1);
const bytes = fs.readFileSync(file), requests = [];
const fetch = async (url, options) => {
  const range = options.headers.Range; requests.push(range);
  // a suffix request gets at most 200 bytes, so a longer footer needs the second, exact request
  const suffix = /bytes=-(\d+)/.exec(range), exact = /bytes=(\d+)-(\d+)/.exec(range);
  const start = suffix ? Math.max(0, bytes.length - Math.min(Number(suffix[1]), 200)) : Number(exact[1]);
  const end = suffix ? bytes.length - 1 : Number(exact[2]);
  const part = bytes.subarray(start, end + 1);
  return {ok: true, status: 206, headers: {get: () => `bytes ${start}-${end}/${bytes.length}`},
          arrayBuffer: async () => part.buffer.slice(part.byteOffset, part.byteOffset + part.length)};
};
const context = {window: {}, document: {readyState: 'loading', addEventListener() {}}, fetch, DataView, Date, TextDecoder, ArrayBuffer, Uint8Array};
vm.runInNewContext(fs.readFileSync(hyparquet, 'utf8') + ';window.hyparquet = hyparquet;', context);
vm.runInNewContext(fs.readFileSync(source, 'utf8').replace("  function initialize()",
  "  window.parquetTail = parquetTail; window.dateRange = dateRange;\n  function initialize()"), context);
(async () => {
  const tail = await context.window.parquetTail('https://doip.example/f.parquet');
  assert.equal(Number(tail.metadata.num_rows), Number(rows));
  assert.equal(tail.metadata.schema.filter(s => !s.num_children).length, Number(columns));
  assert.equal(tail.size, bytes.length);
  assert.deepEqual(Array.from(context.window.dateRange(tail.metadata)), JSON.parse(dates));
  assert.ok(requests.every(r => r.startsWith('bytes=')), 'only Range requests');
  assert.ok(requests.length <= 2);
})().catch(e => { console.error(e); process.exit(1); });
'''
    result = subprocess.run(['node', '-e', script, str(SOURCE), str(HYPARQUET), str(DATA / name), str(rows),
                             str(columns), json.dumps(dates)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_a_benchmark_overview_has_the_layout_of_the_cards():
    """Summary and glance on top, then Target series, Data (input above reference) and Technical details last."""
    overview = {'kind': 'benchmark', 'definition_url': 'https://doip.example/d.json', 'input_url': 'https://doip.example/i'}
    html = render_page('benchmark-data', overview=overview)
    assert 'epi-model-page' in html
    order = ['>Summary</h3>', '>Benchmark at a glance</h3>', '>Target series</h2>', '>Data</h2>',
             'epi-io-file">input.parquet', 'epi-io-file">reference.parquet', '>Technical details</h3>']
    positions = [html.index(o) for o in order]
    assert positions == sorted(positions)
    for key in ('description', 'target', 'history', 'covariates', 'input_columns', 'reference_columns', 'rules',
                'created', 'commit', 'input_sha', 'recipe'):
        assert f'data-ov="{key}"' in html
    assert 'Where the data comes from' not in html and 'Benchmark ID' not in html


def test_a_dataset_overview_has_the_layout_of_the_cards():
    """Summary (description, no access or license pills) and glance on top, then Columns and Technical details; the header
    has no description."""
    overview = {'kind': 'dataset', 'file': 'a.parquet', 'url': 'https://doip.example/a', 'fdo_url': ''}
    html = render_page('raw-data', overview=overview)
    assert 'epi-model-page' in html
    order = ['>Summary</h3>', '>Dataset at a glance</h3>', '>Columns</h2>', '>Technical details</h3>']
    positions = [html.index(o) for o in order]
    assert positions == sorted(positions)
    for key in ('rows', 'columns', 'dates', 'column_rows', 'credit', 'source', 'format', 'generated'):
        assert f'data-ov="{key}"' in html
    assert '>Open</span>' not in html and 'epi-pc-state' not in html and 'Benchmark at a glance' not in html
