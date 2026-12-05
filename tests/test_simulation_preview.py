"""Exercise the simulation chart options without a chart-library dependency."""

from pathlib import Path
import shutil
import subprocess

import pytest

SOURCE = Path(__file__).parents[1] / 'ckanext/episerve_theme/fanstatic/simulation_preview.js'
TEMPLATE = Path(__file__).parents[1] / 'ckanext/episerve_theme/templates/package/snippets/simulation_preview.html'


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


def test_snippet_loads_its_own_asset_and_names_the_run():
    text = TEMPLATE.read_text()
    assert "{% asset 'episerve_theme/simulation_preview' %}" in text
    assert 'class="epi-simulation" data-qid="{{ qid }}"' in text


def test_translated_text_has_no_percent_sign():
    """CKAN's _() formats its string with %, so a literal % in the text breaks it ("5–95 % range" → "5–95 {}ange")."""
    import re
    for text in re.findall(r"_\('([^']*)'\)", TEMPLATE.read_text()):
        assert '%' not in text, text
