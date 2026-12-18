"""The Simulation tab: chart options and the summary across replicates (in Node), the layout from the model card."""

from pathlib import Path
import shutil
import subprocess

import pytest

SOURCE = Path(__file__).parents[1] / 'ckanext/episerve_theme/fanstatic/simulation_preview.js'
TEMPLATE = Path(__file__).parents[1] / 'ckanext/episerve_theme/templates/package/snippets/simulation_preview.html'
TEMPLATES = Path(__file__).parents[1] / 'ckanext/episerve_theme/templates'


@pytest.mark.skipif(not shutil.which('node'), reason='Node is needed to exercise browser chart functions')
def test_each_column_gets_a_band_and_a_median_line_in_the_same_colour():
    """Replicated runs show a 5–95 % band and a median per column; a single run only the median."""
    script = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const source = fs.readFileSync(process.argv[1], 'utf8').replace('}());', 'window.chartOptions = chartOptions;}());');
const context = {window:{}, document:{readyState:'complete', getElementById:()=>null}};
vm.runInNewContext(source, context);
const options = context.window.chartOptions;
const column = (name, m) => ({name, role:'state', median:m, lower:m.map(v => v - 1), upper:m.map(v => v + 1)});
const result = {time:{name:'day', values:[0, 1, 2]}, replicates:10, quantiles:[0.05, 0.95]};
let chart = options(result, [column('S', [9, 8, 7]), column('I', [1, 2, 3])], 0);
assert.deepEqual(chart.series.map(s => s.name), ['S 5–95 %', 'S', 'I 5–95 %', 'I']);
assert.deepEqual(chart.series.map(s => s.type), ['rangeArea', 'line', 'rangeArea', 'line']);
assert.deepEqual(JSON.parse(JSON.stringify(chart.series[2].data[1])), {x:1, y:[1, 3]});
assert.deepEqual(JSON.parse(JSON.stringify(chart.series[3].data[2])), {x:2, y:3});
assert.equal(chart.colors[0], chart.colors[1]);
assert.notEqual(chart.colors[1], chart.colors[2]);
assert.deepEqual(Array.from(chart.stroke.width), [0, 2, 0, 2]);
chart = options({...result, replicates:1}, [column('I', [1, 2, 3])], 2);
assert.deepEqual(chart.series.map(s => s.type), ['line']);
assert.equal(chart.chart.type, 'line');
'''
    subprocess.run(['node', '-e', script, str(SOURCE)], check=True, capture_output=True, text=True)


@pytest.mark.skipif(not shutil.which('node'), reason='Node is needed to exercise browser functions')
def test_summary_gives_median_and_band_per_time_step_across_replicates():
    """Quantiles interpolate linearly (as pandas); BigInt values from Parquet are numbers; time steps are sorted."""
    script = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const source = fs.readFileSync(process.argv[1], 'utf8').replace('}());', 'window.summarise = summarise; window.thin = thin;}());');
const context = {window:{}, document:{readyState:'complete', getElementById:()=>null}, Map, Set};
vm.runInNewContext(source, context);
const col = (name, role) => ({name, role, description:''});
const spec = {time:col('day', 'time'), replicate:col('replicate', 'replicate'), series:[col('I', 'state')]};
const rows = [];
for (let r = 0; r < 11; r++) { rows.push({replicate:BigInt(r), day:1n, I:BigInt(r * 10)}); rows.push({replicate:BigInt(r), day:0n, I:5n}); }
const result = context.window.summarise(rows, spec);
assert.deepEqual(Array.from(result.time.values), [0, 1]);
assert.equal(result.replicates, 11);
assert.equal(result.rows, 22);
const I = result.series[0];
assert.deepEqual(Array.from(I.median), [5, 50]);
assert.deepEqual(Array.from(I.lower), [5, 5]);   // 0.05 * 10 steps = 0.5 → 0 + 0.5 * 10
assert.deepEqual(Array.from(I.upper), [5, 95]);
const keep = context.window.thin(2000);
assert.equal(keep.length, 750); assert.equal(keep[0], 0); assert.equal(keep[749], 1999);
'''
    subprocess.run(['node', '-e', script, str(SOURCE)], check=True, capture_output=True, text=True)


def test_snippet_loads_its_own_asset_and_hands_over_the_layout():
    text = TEMPLATE.read_text()
    assert "{% asset 'episerve_theme/simulation_preview' %}" in text
    assert "data-simulation='{{ simulation | tojson }}'" in text


def test_bundle_ships_the_parquet_reader_before_the_tab_script():
    assets = (SOURCE.parent / 'webassets.yaml').read_text()
    assert '- vendor/hyparquet.min.js\n    - simulation_preview.js' in assets
    assert (SOURCE.parent / 'vendor/hyparquet.min.js').read_text().startswith('/*! hyparquet 1.25.6')


SEIR_OUTPUTS = [{'file': 'states.parquet', 'columns': [
    {'name': 'replicate', 'role': 'replicate'}, {'name': 'day', 'role': 'time', 'description': 'Day'},
    {'name': 'S', 'role': 'state'}, {'name': 'I', 'role': 'state'}, {'name': 'new_infections', 'role': 'flow'}]}]


def test_layout_takes_the_roles_from_the_model_card():
    from ckanext.episerve_theme import simulation
    spec = simulation.layout(SEIR_OUTPUTS)
    assert spec['file'] == 'states.parquet' and spec['time']['name'] == 'day' and spec['replicate']['name'] == 'replicate'
    assert [c['name'] for c in spec['series']] == ['S', 'I', 'new_infections']
    assert simulation.layout([{'file': 'out.csv', 'columns': SEIR_OUTPUTS[0]['columns']}]) is None
    assert simulation.layout([{'file': 'x.parquet', 'columns': [{'name': 'day', 'role': 'time'}]}]) is None
    assert simulation.layout('nonsense') is None


def test_view_links_the_run_files_only_for_simulation_models():
    import json
    from ckanext.episerve_theme import simulation
    extras = {'model_task': json.dumps({'type': 'simulation'}), 'model_outputs': json.dumps(SEIR_OUTPUTS)}
    base = 'https://doip.example/doip/retrieve/Q1/'
    resources = [{'url': base + 'output/states.parquet'}, {'url': base + 'input/config.json'}, {'url': base + 'output/run.log'}]
    view = simulation.view(extras, resources, lambda res: res['url'] + '?version=abc')
    assert view['output_url'] == base + 'output/states.parquet?version=abc'
    assert view['config_url'] == base + 'input/config.json?version=abc'
    assert simulation.view(extras, [], str)['output_url'] is None
    assert simulation.view({'model_task': '{"type": "forecast"}'}, resources, str) is None
    assert simulation.view({}, resources, str) is None


def test_translated_text_has_no_percent_sign():
    """CKAN's _() formats its string with %, so a literal % in the text breaks it ("5–95 % range" → "5–95 {}ange")."""
    import re
    for template in TEMPLATES.rglob('*.html'):
        for _, text in re.findall(r"""\b_\(\s*(['"])((?:\\.|(?!\1).)*)\1""", template.read_text()):
            assert '%' not in re.sub(r'%\(\w+\)s|%%', '', text), f'{template.name}: {text}'
