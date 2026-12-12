/* Overview tab of datasets and benchmarks (snippets/data_overview.html).
 * Dataset: reads only the end of the Parquet file (HTTP Range) for rows, the columns (type, smallest and largest
 * value, missing values from the row group statistics), the date column's first and last value and the size, and
 * the FDO record for the credit line, the source and the provenance. Benchmark: reads benchmark-definition.json for the Summary, the glance,
 * the two files with the source of each column, and the technical details, and the target column of input.parquet
 * for a small chart of the history with the forecast window marked. Values are set as text. */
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
        var found = range.map(day);
        found.column = leaves[candidates[k]].name;
        return found;
      }
    }
    return null;
  }

  function plain(v) { return typeof v === 'bigint' ? Number(v) : v; }

  /** A column's statistics over all row groups: smallest, largest, missing values (null when unknown). */
  function columnStats(metadata, i) {
    var lo = null, hi = null, nulls = 0, known = true;
    (metadata.row_groups || []).forEach(function (g) {
      var s = ((g.columns[i] || {}).meta_data || {}).statistics || {};
      var a = plain(s.min_value !== undefined ? s.min_value : s.min), b = plain(s.max_value !== undefined ? s.max_value : s.max);
      if (a !== undefined && a !== null && (lo === null || a < lo)) lo = a;
      if (b !== undefined && b !== null && (hi === null || b > hi)) hi = b;
      if (s.null_count === undefined || s.null_count === null) known = false; else nulls += Number(s.null_count);
    });
    return {min: lo, max: hi, nulls: known ? nulls : null};
  }

  var ISO = /^\d{4}-\d{2}-\d{2}/;
  /** The type of a column in words, and how its values are shown. */
  function columnType(s, stats) {
    var logical = (s.logical_type || {}).type, converted = s.converted_type || '';
    if (logical === 'DATE' || converted === 'DATE') return {label: 'date', kind: 'date'};
    if (logical === 'TIMESTAMP' || converted.indexOf('TIMESTAMP') === 0) return {label: 'timestamp', kind: 'date'};
    if (s.type === 'BOOLEAN') return {label: 'yes/no', kind: 'text'};
    if (s.type === 'INT32' || s.type === 'INT64') return {label: 'integer', kind: 'number'};
    if (s.type === 'FLOAT' || s.type === 'DOUBLE' || logical === 'DECIMAL' || converted === 'DECIMAL') return {label: 'decimal', kind: 'number'};
    if (s.type === 'BYTE_ARRAY' && stats.min !== null && ISO.test(String(stats.min)) && ISO.test(String(stats.max))) {
      return {label: 'date', kind: 'date', asText: true};
    }
    return {label: s.type === 'BYTE_ARRAY' ? 'text' : String(s.type || '').toLowerCase(), kind: 'text'};
  }

  function value(v) {
    if (Object.is(v, -0)) v = 0;
    if (typeof v === 'number') return Number.isInteger(v) ? number(v) : Number(v.toFixed(2)).toLocaleString('en-US');
    return String(v);
  }

  /** One row per column: name, type, range (dates and numbers; text only when it holds one value), missing. */
  function columnRows(root, metadata) {
    var body = root.querySelector('[data-ov="column_rows"]'), rows = Number(metadata.num_rows) || 0;
    var leaves = metadata.schema.filter(function (s) { return !s.num_children; });
    leaves.forEach(function (s, i) {
      var stats = columnStats(metadata, i), type = columnType(s, stats);
      var row = el('tr', null, body);
      el('code', s.name, el('td', null, row), 'epi-io-key');
      var typeCell = el('td', type.label, row);
      if (type.asText) { typeCell.appendChild(document.createTextNode(' ')); el('span', '(' + body.dataset.asText + ')', typeCell, 'epi-io-hint'); }
      var range = el('td', null, row);
      if (stats.min === null || stats.max === null) range.textContent = '–';
      else if (type.kind === 'date') range.textContent = span(day(stats.min), day(stats.max));
      else if (type.kind === 'number') range.textContent = value(stats.min) + ' – ' + value(stats.max);
      else if (String(stats.min) === String(stats.max)) {
        range.textContent = body.dataset.always + ' '; el('code', String(stats.min), range);
      } else range.textContent = '–';
      var missing = stats.nulls === null ? '?' : stats.nulls && rows ? (100 * stats.nulls / rows < 0.1 ? '< 0.1 %' : (100 * stats.nulls / rows).toFixed(1) + ' %') : '–';
      el('td', missing, row, 'epi-dsov-num');
    });
    if (leaves.length) root.querySelector('.epi-dsov-columns').hidden = false;
  }

  function show(root, key, text) {
    var row = root.querySelector('[data-ov-optional="' + key + '"]');
    if (!row) return;
    set(root, key, text || '');
    row.hidden = !text;
  }

  /** The original source: a link only to GitHub (CKAN pages link nowhere else), otherwise its host as text. */
  function source(root, url) {
    var row = root.querySelector('[data-ov-optional="source"]'), cell = root.querySelector('[data-ov="source"]');
    var m = /^https:\/\/(?:github\.com|raw\.githubusercontent\.com)\/([^/]+)\//.exec(url || '');
    cell.replaceChildren();
    if (m) {
      var link = el('a', m[1] + ' ' + cell.dataset.github + ' ', cell);
      link.href = url; link.title = url; link.target = '_blank'; link.rel = 'noopener';
      el('i', null, link, 'fa fa-arrow-up-right-from-square').setAttribute('aria-hidden', 'true');
    } else {
      try { cell.textContent = url ? new URL(url).host : ''; } catch (e) { cell.textContent = ''; }
    }
    row.hidden = !cell.textContent;
  }

  /** The FDO record: credit line, source, last change at the source, provenance. Missing parts are left out. */
  async function datasetRecord(root, spec) {
    if (!spec.fdo_url) return;
    var fdo;
    try { fdo = await (await get(spec.fdo_url)).json(); } catch (e) { return; }
    var profile = fdo.profile || {}, prov = fdo.provenance || {};
    if (profile.creditText) { set(root, 'credit', profile.creditText); root.querySelector('.epi-dsov-credit').hidden = false; }
    var primary = (prov['prov:wasDerivedFrom'] || {})['prov:hadPrimarySource'];
    source(root, profile.url || primary || '');
    show(root, 'changed', date(prov.source_changed_at));
    var at = prov['prov:generatedAtTime'];
    show(root, 'generated', at ? date(at) + (String(at).length > 15 ? ', ' + String(at).slice(11, 16) + ' UTC' : '') : '');
    show(root, 'generated_by', prov['prov:wasAttributedTo'] || '');
  }

  async function datasetOverview(root, spec) {
    var record = datasetRecord(root, spec);
    var tail = await parquetTail(spec.url), meta = tail.metadata;
    set(root, 'rows', number(meta.num_rows));
    set(root, 'columns', number(meta.schema.filter(function (s) { return !s.num_children; }).length));
    set(root, 'size', size(tail.size));
    var dates = dateRange(meta);
    if (dates) { set(root, 'dates', span(dates[0], dates[1])); set(root, 'date_column', dates.column); }
    root.querySelector('[data-ov-optional="dates"]').hidden = !dates;
    columnRows(root, meta);
    var first = ((meta.row_groups || [])[0] || {}).columns || [];
    var codec = ((first[0] || {}).meta_data || {}).codec;
    var format = root.querySelector('[data-ov="format"]');
    format.textContent = 'Parquet' + (codec && codec !== 'UNCOMPRESSED' ? ', ' + codec.charAt(0) + codec.slice(1).toLowerCase() + ' ' + format.dataset.compression : '');
    set(root, 'row_groups', number((meta.row_groups || []).length));
    set(root, 'bytes', number(tail.size));
    root.querySelector('.epi-dsov-technical').hidden = false;
    await record;
  }

  /** The target over the history as a line, and the forecast window after it as a dashed band. */
  function chart(parent, values, testDays, first, testFirst, testLast, label) {
    var w = 800, h = 170, bottom = 22, top = 8, n = values.length + testDays;
    var finite = values.filter(function (v) { return v !== null && Number.isFinite(v); });
    var high = Math.max.apply(null, finite.concat([0])), raw = high / 3 || 1;
    var mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var step = [1, 2, 2.5, 5, 10].map(function (m) { return m * mag; }).find(function (s) { return s >= raw; });
    var max = step * Math.ceil(high / step || 1);
    var left = 14 + 6.6 * number(Math.round(max)).length;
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
    if (x1 - x0 > 75) svg('text', {x: x0, y: h - 5, 'text-anchor': 'middle'}, root, testFirst);
    svg('text', {x: w - 4, y: h - 5, 'text-anchor': 'end'}, root, testLast);
  }

  var titles = {};
  /** The catalog title of a dataset (one request per QID), or the QID. */
  function title(root, qid) {
    if (!titles[qid]) {
      titles[qid] = fetch(root.dataset.apiUrl + '?id=' + encodeURIComponent(qid.toLowerCase()), {credentials: 'same-origin'})
        .then(function (r) { return r.json(); })
        .then(function (body) { return (body.result && body.result.title) || qid; })
        .catch(function () { return qid; });
    }
    return titles[qid];
  }

  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  /** '2021-08-01' -> '1 Aug 2021'; '' for anything else. */
  function date(value) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ''));
    return m ? Number(m[3]) + ' ' + MONTHS[Number(m[2]) - 1] + ' ' + m[1] : '';
  }
  /** '1 Aug – 30 Sep 2022', or with both years when they differ. */
  function span(first, last) {
    var a = date(first), b = date(last);
    if (!a || !b) return a || b;
    return a.slice(-4) === b.slice(-4) ? a.slice(0, -5) + ' – ' + b : a + ' – ' + b;
  }
  function daysBetween(first, last) {
    return Math.round((Date.parse(String(last).slice(0, 10)) - Date.parse(String(first).slice(0, 10))) / 864e5) + 1;
  }
  function short(hash, n) { hash = String(hash || ''); return hash.length > n ? hash.slice(0, n) + '…' : hash; }

  /** A link to the catalog page of a dataset, named by its title. */
  function datasetLink(root, qid, parent) {
    var link = el('a', qid, parent);
    link.href = root.dataset.datasetUrl.replace(/QID$/, encodeURIComponent(qid.toLowerCase()));
    title(root, qid).then(function (t) { link.textContent = t; });
    return link;
  }

  /** Text, code and links into one element: strings stay text, {code} becomes <code>, {qid} a dataset link. */
  function parts(root, parent, list) {
    list.forEach(function (p) {
      if (typeof p === 'string') parent.appendChild(document.createTextNode(p));
      else if (p.code !== undefined) el('code', p.code, parent);
      else if (p.qid) datasetLink(root, p.qid, parent);
    });
  }

  function filters(list) {
    var out = [];
    (list || []).forEach(function (f, i) { if (i) out.push(', '); out.push({code: f[0] + ' = ' + f[1]}); });
    return out;
  }

  /** One row of a file's column table: role and name, type, description with its source as a hint. */
  function columnRow(root, body, role, name, type, text, source) {
    var row = el('tr', null, body);
    var first = el('td', null, row);
    el('b', role, first); el('br', null, first); el('code', name, first, 'epi-io-name');
    el('td', type, row);
    var cell = el('td', text, row);
    if (source && source.length) {
      cell.appendChild(document.createTextNode(' '));
      parts(root, el('span', null, cell, 'epi-io-hint'), ['('].concat(source, [')']));
    }
  }

  async function benchmarkOverview(root, spec) {
    var definition = await (await get(spec.definition_url)).json();
    var b = definition.benchmark || {}, files = definition.generated_files || {}, recipe = definition.recipe || {};
    var input = files.input || {}, reference = files.reference || {};
    var historyRows = input.rows, testRows = reference.rows || b.truth_points || 0;
    var historyStart = b.history_start || input.first_date, historyEnd = b.history_end || input.last_date;
    var steps = root.dataset.steps, rowsLabel = root.dataset.rows;
    // the time step from the history: one row per day or per week, otherwise only "dates"
    var gap = historyRows > 1 && historyStart && historyEnd ? (daysBetween(historyStart, historyEnd) - 1) / (historyRows - 1) : 0;
    var daily = gap === 1, weekly = gap === 7;
    var unit = daily ? root.dataset.days : weekly ? root.dataset.weeks : root.dataset.dates;
    var perRow = daily ? 'One row per day, ' : weekly ? 'One row per week, ' : 'One row per date, ';
    var covariates = b.covariates || [];

    // Summary
    var hint = root.querySelector('[data-ov="state_hint"]');
    if (b.retired_at) {
      root.querySelector('[data-ov="final"]').hidden = true;
      root.querySelector('[data-ov="retired"]').hidden = false;
      hint.textContent = hint.dataset.retired + ' ' + date(b.retired_at) + '.';
    } else {
      hint.textContent = (b.finalized_at ? hint.dataset.final + ' ' + date(b.finalized_at) + '. ' : '') + hint.dataset.unchanged;
    }
    var description = root.querySelector('[data-ov="description"]');
    description.textContent = b.description || '';
    description.hidden = !b.description;

    // Benchmark at a glance
    set(root, 'target', b.target_column || '');
    var step = root.querySelector('[data-ov="step"]');
    step.textContent = daily ? step.dataset.daily : weekly ? step.dataset.weekly : '';
    root.querySelector('[data-ov-optional="step"]').hidden = !(daily || weekly);
    set(root, 'history', span(historyStart, historyEnd));
    set(root, 'history_days', historyRows ? '(' + number(historyRows) + ' ' + unit + ')' : '');
    set(root, 'test', span(b.test_start, b.test_end));
    set(root, 'test_days', testRows ? '(' + number(testRows) + ' ' + unit + ')' : '');
    set(root, 'length', b.prediction_length ? number(b.prediction_length) + ' ' + steps : '');
    var columnCount = covariates.reduce(function (n, c) { return n + (c.columns || []).length; }, 0);
    var cov = root.querySelector('[data-ov="covariates"]');
    if (!columnCount) cov.textContent = cov.dataset.none;
    else {
      cov.textContent = columnCount + (columnCount === 1 ? ' column' : ' columns') + ' from ';
      covariates.forEach(function (c, i) {
        if (i) cov.appendChild(document.createTextNode(', '));
        if (c.dataset_qid) datasetLink(root, c.dataset_qid, cov);
      });
    }
    set(root, 'commit_short', short(b.data_commit, 8).replace('…', ''));
    root.querySelector('[data-ov="commit_short"]').title = b.data_commit || '';

    // Data: the two files, each column with where it comes from
    var target = b.dataset_qid ? [{qid: b.dataset_qid}] : [];
    set(root, 'input_rows', historyRows ? '(' + number(historyRows) + ' ' + rowsLabel + ')' : '');
    set(root, 'reference_rows', testRows ? '(' + number(testRows) + ' ' + rowsLabel + ')' : '');
    var body = root.querySelector('[data-ov="input_columns"]');
    var extra = [];
    covariates.forEach(function (c) {
      (c.columns || []).forEach(function (column) { extra.push({covariate: c, column: column}); });
    });
    var k = 0;
    (input.columns || []).forEach(function (name) {
      if (name === b.date_column) {
        columnRow(root, body, 'Date', name, 'date', perRow + span(historyStart, historyEnd),
          target.length ? ['from ', {code: b.date_column}, ' of '].concat(target) : []);
      } else if (name === b.target_column) {
        var f = filters(b.filters);
        columnRow(root, body, 'Target', name, 'number', 'The target series',
          target.length ? ['from '].concat(target, f.length ? [', filtered to '].concat(f) : []) : []);
      } else {
        var x = extra[k++] || {}, c = x.covariate || {};
        var cf = filters(c.filters);
        columnRow(root, body, 'Covariate', name, 'number', 'A covariate',
          x.column ? [(c.aggregation ? c.aggregation + ' per date of ' : ''), {code: x.column}, ' from ']
            .concat(c.dataset_qid ? [{qid: c.dataset_qid}] : [], cf.length ? [', filtered to '].concat(cf) : []) : []);
      }
    });
    body = root.querySelector('[data-ov="reference_columns"]');
    (reference.columns || []).forEach(function (name) {
      if (name === b.date_column) columnRow(root, body, 'Date', name, 'date', perRow + span(b.test_start, b.test_end), ['same source as the input']);
      else columnRow(root, body, 'Target', name, 'number', 'The true values the forecasts are scored against',
        ['same source and filters as the input']);
    });
    var rules = root.querySelector('[data-ov="rules"]');
    (recipe.rules || []).forEach(function (r) { el('li', r, rules); });
    if (rules.children.length) root.querySelector('.epi-bm-rules').hidden = false;

    // Technical details
    set(root, 'created', date(b.created_at));
    set(root, 'finalized', date(b.finalized_at));
    [['commit', b.data_commit, ''], ['files_commit', files.commit, ''], ['input_sha', input.sha256, 'sha256 '],
     ['reference_sha', reference.sha256, 'sha256 ']].forEach(function (row) {
      var node = root.querySelector('[data-ov="' + row[0] + '"]');
      node.textContent = row[1] ? row[2] + short(row[1], 16) : '–';
      node.title = row[1] || '';
    });
    if (recipe.code) { set(root, 'recipe', recipe.code); root.querySelector('.epi-bm-recipe').hidden = false; }
    root.querySelector('.epi-bm').hidden = false;

    // the chart of the target over the history
    if (!window.hyparquet || !b.target_column) return;
    var response = await get(spec.input_url), data = await response.arrayBuffer();
    if (data.byteLength > MAX_INPUT) return;
    var records = await window.hyparquet.parquetReadObjects({file: data, columns: [b.target_column]});
    var values = records.map(function (r) {
      var v = r[b.target_column];
      return v === null || v === undefined ? null : Number(v);
    });
    if (!values.length) return;
    chart(root.querySelector('[data-ov="chart"]'), values, testRows, historyStart || '', b.test_start || '',
      b.test_end || '', b.target_column);
    set(root, 'chart_label', b.target_column);
    root.querySelector('.epi-ov-chart').hidden = false;
  }

  async function load(root) {
    var status = root.querySelector('.epi-forecast-status'), retry = root.querySelector('.epi-forecast-retry');
    var spec = JSON.parse(root.dataset.overview);
    status.hidden = false; retry.hidden = true;
    root.querySelectorAll('[data-ov="chart"], [data-ov="input_columns"], [data-ov="reference_columns"], [data-ov="rules"], [data-ov="column_rows"]')
      .forEach(function (n) { n.replaceChildren(); });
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
