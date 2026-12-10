/* Overview tab of datasets and benchmarks (snippets/data_overview.html).
 * Dataset: reads only the end of the Parquet file (HTTP Range) for rows, columns, the date column's first and last
 * value (row group statistics) and the size. Benchmark: reads benchmark-definition.json and the target column of
 * input.parquet for a small chart of the history with the forecast window marked. Values are set as text. */
(function () {
  'use strict';
  var TAIL = 64 * 1024, MAX_INPUT = 16 * 1024 * 1024;
  var SVG = 'http://www.w3.org/2000/svg';

  function el(tag, text, parent, cls) {
    var node = document.createElement(tag);
    if (text !== null && text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    if (parent) parent.appendChild(node);
    return node;
  }

  function svg(tag, attrs, parent, text) {
    var node = document.createElementNS(SVG, tag);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text !== undefined) node.textContent = text;
    if (parent) parent.appendChild(node);
    return node;
  }

  function set(root, key, text) {
    var node = root.querySelector('[data-ov="' + key + '"]');
    if (node) node.textContent = text;
  }

  function number(n) { return Number(n).toLocaleString('en-US'); }

  function day(value) {
    if (value instanceof Date) return value.toISOString().slice(0, 10);
    return String(value).slice(0, 10);
  }

  function size(bytes) {
    return bytes >= 1e6 ? (bytes / 1e6).toFixed(1) + ' MB' : Math.max(1, Math.round(bytes / 1e3)) + ' kB';
  }

  async function get(url, headers) {
    var response = await fetch(url, {credentials: 'omit', headers: headers || {}});
    if (!response.ok) throw new Error('The file could not be read (HTTP ' + response.status + ').');
    return response;
  }

  /** The metadata of a Parquet file and its size, from the last bytes only (or the whole file without Range). */
  async function parquetTail(url) {
    var response = await get(url, {Range: 'bytes=-' + TAIL});
    var buffer = await response.arrayBuffer();
    var range = /\/(\d+)$/.exec(response.headers.get('Content-Range') || '');
    var total = response.status === 206 && range ? Number(range[1]) : buffer.byteLength;
    var footer = new DataView(buffer).getUint32(buffer.byteLength - 8, true) + 8;
    if (footer > buffer.byteLength) {
      buffer = await (await get(url, {Range: 'bytes=' + (total - footer) + '-' + (total - 1)})).arrayBuffer();
    }
    return {metadata: window.hyparquet.parquetMetadata(buffer), size: total};
  }

  /** First and last value of the date column: a DATE/TIMESTAMP column, else a text column of ISO dates. */
  function dateRange(metadata) {
    var leaves = metadata.schema.filter(function (s) { return !s.num_children; });
    var groups = metadata.row_groups || [];
    function stats(i) {
      var lo = null, hi = null;
      groups.forEach(function (g) {
        var s = ((g.columns[i] || {}).meta_data || {}).statistics || {};
        var a = s.min_value !== undefined ? s.min_value : s.min, b = s.max_value !== undefined ? s.max_value : s.max;
        if (a !== undefined && a !== null && (lo === null || a < lo)) lo = a;
        if (b !== undefined && b !== null && (hi === null || b > hi)) hi = b;
      });
      return lo === null || hi === null ? null : [lo, hi];
    }
    var typed = leaves.findIndex(function (s) {
      var logical = (s.logical_type || {}).type, converted = s.converted_type || '';
      return logical === 'DATE' || logical === 'TIMESTAMP' || converted === 'DATE' || converted.indexOf('TIMESTAMP') === 0;
    });
    var candidates = typed >= 0 ? [typed] : leaves.map(function (s, i) { return s.type === 'BYTE_ARRAY' ? i : -1; })
      .filter(function (i) { return i >= 0; });
    for (var k = 0; k < candidates.length; k++) {
      var range = stats(candidates[k]);
      if (range && (typed >= 0 || range.every(function (v) { return /^\d{4}-\d{2}-\d{2}/.test(String(v)); }))) {
        return range.map(day);
      }
    }
    return null;
  }

  async function datasetOverview(root, spec) {
    var tail = await parquetTail(spec.url), meta = tail.metadata;
    set(root, 'rows', number(meta.num_rows));
    set(root, 'columns', number(meta.schema.filter(function (s) { return !s.num_children; }).length));
    set(root, 'size', size(tail.size));
    var dates = dateRange(meta);
    if (dates) set(root, 'dates', dates[0] + ' – ' + dates[1]);
    else root.querySelector('[data-ov-optional="dates"]').remove();
    root.querySelector('.epi-ov-facts').hidden = false;
  }

  /** The target over the history as a line, and the forecast window after it as a dashed band. */
  function chart(parent, values, testDays, first, testFirst, testLast, label) {
    var w = 800, h = 170, left = 44, bottom = 22, top = 8, n = values.length + testDays;
    var finite = values.filter(function (v) { return v !== null && Number.isFinite(v); });
    var high = Math.max.apply(null, finite.concat([0])), raw = high / 3 || 1;
    var mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var step = [1, 2, 2.5, 5, 10].map(function (m) { return m * mag; }).find(function (s) { return s >= raw; });
    var max = step * Math.ceil(high / step || 1);
    function x(i) { return left + i * (w - left - 4) / Math.max(n - 1, 1); }
    function y(v) { return top + (1 - v / max) * (h - top - bottom); }
    var root = svg('svg', {viewBox: '0 0 ' + w + ' ' + h, role: 'img', 'aria-label': label,
      'font-size': '11', fill: '#526781'}, parent);
    for (var t = 0; t <= max + step / 2; t += step) {
      svg('line', {x1: left, x2: w - 4, y1: y(t), y2: y(t), stroke: '#edf1f6'}, root);
      svg('text', {x: left - 6, y: y(t) + 4, 'text-anchor': 'end'}, root, number(Math.round(t)));
    }
    var x0 = x(values.length - 0.5), x1 = x(n - 1);
    svg('rect', {x: x0, y: top, width: Math.max(x1 - x0, 1), height: h - top - bottom,
      fill: '#dce7f3', stroke: '#8da6bf', 'stroke-dasharray': '4 3'}, root);
    var points = [];
    values.forEach(function (v, i) { if (v !== null && Number.isFinite(v)) points.push(x(i).toFixed(1) + ',' + y(v).toFixed(1)); });
    svg('polyline', {points: points.join(' '), fill: 'none', stroke: '#4a76a8', 'stroke-width': '1.8',
      'stroke-linejoin': 'round'}, root);
    svg('text', {x: left, y: h - 5}, root, first);
    svg('text', {x: x0, y: h - 5, 'text-anchor': 'middle'}, root, testFirst);
    svg('text', {x: w - 4, y: h - 5, 'text-anchor': 'end'}, root, testLast);
  }

  async function title(root, qid) {
    try {
      var r = await fetch(root.dataset.apiUrl + '?id=' + encodeURIComponent(qid.toLowerCase()), {credentials: 'same-origin'});
      var body = await r.json();
      return (body.result && body.result.title) || qid;
    } catch (e) { return qid; }
  }

  async function sourceRow(root, body, heading, qid, chips) {
    var row = el('tr', null, body);
    el('th', heading, row).scope = 'row';
    var cell = el('td', null, row);
    var link = el('a', await title(root, qid), cell);
    link.href = root.dataset.datasetUrl.replace(/QID$/, encodeURIComponent(qid.toLowerCase()));
    el('span', qid, cell, 'epi-ov-qid');
    chips.forEach(function (c) { el('span', c, cell, 'epi-ov-chip'); });
  }

  async function benchmarkOverview(root, spec) {
    var definition = await (await get(spec.definition_url)).json();
    var b = definition.benchmark || {}, files = definition.generated_files || {};
    var historyDays = (files.input || {}).rows, testDays = (files.reference || {}).rows || b.truth_points || 0;
    var days = root.dataset.days, steps = root.dataset.steps;
    set(root, 'target', b.target_column || '');
    set(root, 'history', (b.history_start || '') + ' – ' + (b.history_end || ''));
    set(root, 'history_days', historyDays ? number(historyDays) + ' ' + days : '');
    set(root, 'test', (b.test_start || '') + ' – ' + (b.test_end || ''));
    set(root, 'test_days', testDays ? number(testDays) + ' ' + days : '');
    set(root, 'length', b.prediction_length ? number(b.prediction_length) + ' ' + steps : '');
    root.querySelector('.epi-ov-facts').hidden = false;

    var body = root.querySelector('[data-ov="sources"]'), rows = [];
    if (b.dataset_qid) {
      rows.push(sourceRow(root, body, body.dataset.series, b.dataset_qid,
        (b.filters || []).map(function (f) { return f[0] + ' = ' + f[1]; })));
    }
    (b.covariates || []).forEach(function (c, i) {
      if (!c.dataset_qid) return;
      rows.push(sourceRow(root, body, i === 0 ? body.dataset.covariates : '', c.dataset_qid,
        (c.columns || []).concat((c.filters || []).map(function (f) { return f[0] + ' = ' + f[1]; }))));
    });
    // rows are appended as they are created, so the order stays series first, then covariates
    await Promise.all(rows);
    if (rows.length) root.querySelector('.epi-ov-sources').hidden = false;

    if (!window.hyparquet || !b.target_column) return;
    var response = await get(spec.input_url), data = await response.arrayBuffer();
    if (data.byteLength > MAX_INPUT) return;
    var records = await window.hyparquet.parquetReadObjects({file: data, columns: [b.target_column]});
    var values = records.map(function (r) {
      var v = r[b.target_column];
      return v === null || v === undefined ? null : Number(v);
    });
    if (!values.length) return;
    chart(root.querySelector('[data-ov="chart"]'), values, testDays, b.history_start || '', b.test_start || '',
      b.test_end || '', b.target_column);
    set(root, 'chart_label', b.target_column);
    root.querySelector('.epi-ov-chart').hidden = false;
  }

  async function load(root) {
    var status = root.querySelector('.epi-forecast-status'), retry = root.querySelector('.epi-forecast-retry');
    var spec = JSON.parse(root.dataset.overview);
    status.hidden = false; retry.hidden = true;
    root.querySelectorAll('[data-ov="sources"], [data-ov="chart"]').forEach(function (n) { n.replaceChildren(); });
    try {
      if (!window.hyparquet) throw new Error('The Parquet reader is unavailable. Please retry.');
      if (spec.kind === 'benchmark') await benchmarkOverview(root, spec);
      else await datasetOverview(root, spec);
      status.hidden = true;
    } catch (error) {
      status.textContent = error.message || String(error);
      retry.hidden = false;
      retry.onclick = function () { load(root); };
    }
  }

  function initialize() { document.querySelectorAll('.epi-ov[data-overview]').forEach(load); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialize);
  else initialize();
})();
