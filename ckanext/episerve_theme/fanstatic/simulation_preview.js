/* Simulation tab: reads the run's output (Parquet, from the DOIP gateway) in the browser and charts the median and
 * 5–95 % band across replicates per state and flow, with a lazy, pinned ApexCharts renderer. */
(function () {
  'use strict';
  var state = {loading: false, loaded: false, charts: [], apexPromise: null};
  var QUANTILES = [0.05, 0.5, 0.95];
  var MAX_BYTES = 64 * 1024 * 1024, MAX_ROWS = 2000000, MAX_POINTS = 750;
  var PALETTE = ['#1f5fa8', '#e07b1a', '#c62828', '#2e7d32', '#6a1b9a', '#00838f', '#8d6e63', '#ad1457', '#558b2f', '#37474f', '#f9a825', '#5c6bc0'];

  /** Create an element using textContent so artifact values remain inert text. */
  function el(tag, text, parent, cls) {
    var node = document.createElement(tag);
    if (text !== null && text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    if (parent) parent.appendChild(node);
    return node;
  }

  /** Load the same pinned ApexCharts build as the forecast preview, once. */
  function loadApexCharts() {
    if (typeof window.ApexCharts === 'function') return Promise.resolve();
    if (state.apexPromise) return state.apexPromise;
    var script = document.createElement('script');
    script.src = 'https://cdn.jsdelivr.net/npm/apexcharts@3.54.1/dist/apexcharts.min.js';
    script.integrity = 'sha384-KNaFJ+EK516RuHsoycvreec5pD7BkTKJEkjMrVSQWu9KGTl7En4dhIDv7t1DFJ+g';
    script.crossOrigin = 'anonymous';
    state.apexPromise = new Promise(function (resolve, reject) {
      var timer = setTimeout(function () { reject(new Error('The chart library could not be loaded. Please retry.')); }, 30000);
      script.onload = function () {
        clearTimeout(timer);
        if (typeof window.ApexCharts === 'function') resolve();
        else reject(new Error('The chart library is unavailable. Please retry.'));
      };
      script.onerror = function () { clearTimeout(timer); reject(new Error('The chart library could not be loaded. Please retry.')); };
      document.head.appendChild(script);
    }).catch(function (error) {
      script.remove(); state.apexPromise = null; throw error;
    });
    return state.apexPromise;
  }

  /** Quantile of sorted numbers with linear interpolation (as numpy and pandas by default). */
  function quantile(sorted, p) {
    if (!sorted.length) return null;
    var h = (sorted.length - 1) * p, lo = Math.floor(h), hi = Math.min(lo + 1, sorted.length - 1);
    return sorted[lo] + (h - lo) * (sorted[hi] - sorted[lo]);
  }

  /** Indexes of at most MAX_POINTS evenly spaced time steps, always including the first and the last. */
  function thin(count) {
    var keep = [], i;
    if (count <= MAX_POINTS) { for (i = 0; i < count; i++) keep.push(i); return keep; }
    for (i = 0; i < MAX_POINTS; i++) {
      var index = Math.round(i * (count - 1) / (MAX_POINTS - 1));
      if (keep[keep.length - 1] !== index) keep.push(index);
    }
    return keep;
  }

  function toNumber(value) {
    if (value === null || value === undefined) return null;
    var number = typeof value === 'bigint' ? Number(value) : value;
    return typeof number === 'number' && Number.isFinite(number) ? number : null;
  }

  /** Summarise output rows across replicates: per time step and column, the median and the 5 % and 95 % quantiles.
   *
   * Args:
   *   rows: Output rows as objects (column name to value).
   *   spec: Columns by role (time, replicate, series) from the model card.
   *
   * Returns:
   *   Time values, replicate count and per column median, lower and upper arrays.
   */
  function summarise(rows, spec) {
    var time = spec.time.name, replicate = spec.replicate ? spec.replicate.name : null, steps = new Map(), replicates = new Set();
    rows.forEach(function (row) {
      var t = toNumber(row[time]);
      if (t === null) throw new Error('The time column ' + time + ' is not numeric.');
      if (!steps.has(t)) steps.set(t, spec.series.map(function () { return []; }));
      var values = steps.get(t);
      spec.series.forEach(function (column, index) {
        var value = toNumber(row[column.name]);
        if (value !== null) values[index].push(value);
      });
      if (replicate) replicates.add(String(row[replicate]));
    });
    var times = Array.from(steps.keys()).sort(function (a, b) { return a - b; });
    var keep = thin(times.length);
    var series = spec.series.map(function (column, index) {
      var band = {median: [], lower: [], upper: []};
      keep.forEach(function (k) {
        var sorted = steps.get(times[k])[index].slice().sort(function (a, b) { return a - b; });
        band.lower.push(quantile(sorted, QUANTILES[0]));
        band.median.push(quantile(sorted, QUANTILES[1]));
        band.upper.push(quantile(sorted, QUANTILES[2]));
      });
      return {name: column.name, role: column.role, description: column.description, median: band.median, lower: band.lower, upper: band.upper};
    });
    return {time: {name: time, values: keep.map(function (k) { return times[k]; })},
            replicates: replicate ? replicates.size : 1, rows: rows.length, sampled: keep.length < times.length,
            quantiles: [QUANTILES[0], QUANTILES[2]], series: series};
  }

  async function fetchBytes(url, what) {
    var response = await fetch(url, {credentials: 'omit', cache: 'no-store'});
    if (!response.ok) throw new Error(what + ' could not be read (HTTP ' + response.status + ').');
    var length = Number(response.headers.get('Content-Length'));
    if (length > MAX_BYTES) throw new Error(what + ' is too large to chart in the browser.');
    var data = await response.arrayBuffer();
    if (data.byteLength > MAX_BYTES) throw new Error(what + ' is too large to chart in the browser.');
    return data;
  }

  /** Read the run's output and config and summarise the output across replicates. */
  async function load(spec) {
    if (!spec.output_url) throw new Error('The model card declares no simulation output that this run has as a file.');
    if (!window.hyparquet) throw new Error('The Parquet reader is unavailable. Please retry.');
    var reads = [fetchBytes(spec.output_url, spec.file)];
    if (spec.config_url) reads.push(fetchBytes(spec.config_url, 'config.json').then(function (data) {
      try { return JSON.parse(new TextDecoder().decode(data)); } catch (error) { return {}; }
    }).catch(function () { return {}; }));
    var results = await Promise.all(reads), data = results[0];
    var metadata = window.hyparquet.parquetMetadata(data), available = metadata.schema.map(function (s) { return s.name; });
    if (Number(metadata.num_rows) > MAX_ROWS) throw new Error(spec.file + ' has too many rows to chart in the browser.');
    var columns = [spec.time.name].concat(spec.replicate ? [spec.replicate.name] : [], spec.series.map(function (c) { return c.name; }));
    var missing = columns.filter(function (name) { return available.indexOf(name) < 0; });
    if (missing.length) throw new Error(spec.file + ' lacks the declared column(s): ' + missing.join(', ') + '.');
    var rows = await window.hyparquet.parquetReadObjects({file: data, columns: columns});
    var result = summarise(rows, spec);
    result.file = spec.file;
    result.config = results[1] && typeof results[1] === 'object' ? results[1] : {};
    return result;
  }

  function formatNumber(value) {
    return Number.isFinite(value) ? Number(value.toPrecision(6)).toLocaleString() : '–';
  }

  /** Chart options for a group of series: a shaded 5–95 % band and a median line per column.
   *
   * Args:
   *   result: Preview JSON (time values, replicate count, quantiles).
   *   group: Series of one role, each with median, lower and upper arrays.
   *   offset: Index of the group's first colour in the palette.
   *
   * Returns:
   *   ApexCharts options.
   */
  function chartOptions(result, group, offset) {
    var times = result.time.values, spread = result.replicates > 1, series = [], colors = [], widths = [], opacity = [];
    group.forEach(function (column, index) {
      var color = PALETTE[(offset + index) % PALETTE.length];
      if (spread) {
        series.push({name: column.name + ' 5–95 %', type: 'rangeArea', data: times.map(function (t, i) {
          return {x: t, y: [column.lower[i], column.upper[i]]};
        })});
        colors.push(color); widths.push(0); opacity.push(0.18);
      }
      series.push({name: column.name, type: 'line', data: times.map(function (t, i) { return {x: t, y: column.median[i]}; })});
      colors.push(color); widths.push(2); opacity.push(1);
    });
    return {
      chart: {type: spread ? 'rangeArea' : 'line', height: 340, animations: {enabled: false}, fontFamily: 'inherit',
              toolbar: {show: true, tools: {download: true, selection: false, zoom: true, zoomin: true, zoomout: true, pan: true, reset: true}},
              zoom: {enabled: true, type: 'x'}},
      series: series, colors: colors,
      stroke: {curve: 'straight', width: widths},
      fill: {opacity: opacity},
      dataLabels: {enabled: false},
      legend: {show: true, position: 'top', horizontalAlign: 'left', fontSize: '12px'},
      markers: {size: 0, hover: {size: 0}},
      xaxis: {type: 'numeric', title: {text: result.time.name, style: {color: '#52657d', fontWeight: 500}},
              labels: {style: {colors: '#52657d', fontSize: '11px'}, formatter: function (v) { return formatNumber(Math.round(Number(v))); }},
              tooltip: {enabled: false}},
      yaxis: {labels: {style: {colors: '#52657d', fontSize: '11px'}, formatter: formatNumber}},
      tooltip: {shared: true, intersect: false, custom: function (context) {
        var index = context.dataPointIndex, box = el('div', null, null, 'epi-forecast-apex-tooltip');
        el('strong', result.time.name + ' ' + formatNumber(times[index]), box);
        group.forEach(function (column) {
          var line = column.name + ': ' + formatNumber(column.median[index]);
          if (spread) line += ' (' + formatNumber(column.lower[index]) + '–' + formatNumber(column.upper[index]) + ')';
          el('div', line, box);
        });
        return box.outerHTML;
      }}
    };
  }

  /** Render one chart panel for a role (states, or flows: transitions per day). */
  async function panel(parent, title, result, group, offset) {
    if (!group.length) return;
    var section = el('section', null, parent, 'epi-forecast-panel');
    el('h3', title, section);
    var described = group.filter(function (c) { return c.description; });
    if (described.length) {
      el('p', described.map(function (c) { return c.name + ': ' + c.description; }).join(' · '), section, 'epi-forecast-note');
    }
    var host = el('div', null, section, 'epi-forecast-chart');
    host.setAttribute('role', 'region'); host.setAttribute('aria-label', title + ' chart');
    var instance = new window.ApexCharts(host, chartOptions(result, group, offset));
    state.charts.push(instance);
    await instance.render();
  }

  /** The parameters the run was configured with. */
  function parameters(parent, config) {
    var names = Object.keys(config || {});
    if (!names.length) return;
    var section = el('section', null, parent, 'epi-forecast-panel epi-simulation-params');
    el('h3', 'Parameters of this run', section);
    var table = el('table', null, section), head = el('tr', null, el('thead', null, table)), body = el('tbody', null, table);
    el('th', 'Parameter', head); el('th', 'Value', head);
    names.forEach(function (name) {
      var row = el('tr', null, body), value = config[name];
      el('td', name, row); el('td', typeof value === 'object' ? JSON.stringify(value) : String(value), row);
    });
  }

  /** Read and chart the run's output when the Simulation tab is opened, allowing retries. */
  window.epiSimulation = async function () {
    var root = document.querySelector('.epi-simulation');
    if (!root || state.loading || state.loaded) return;
    var status = root.querySelector('.epi-forecast-status'), retry = root.querySelector('.epi-forecast-retry');
    var content = root.querySelector('.epi-forecast-content');
    state.loading = true; retry.hidden = true;
    status.textContent = 'Reading the simulation output…';
    try {
      var spec = JSON.parse(root.dataset.simulation || '{}') || {};
      var result = await load(spec);
      state.charts.forEach(function (instance) { instance.destroy(); });
      state.charts = [];
      content.replaceChildren();
      status.textContent = 'Read from ' + result.file + ' of this run.';
      var spread = result.replicates > 1
        ? 'Median and ' + Math.round(result.quantiles[0] * 100) + '–' + Math.round(result.quantiles[1] * 100) + ' % range across ' + result.replicates + ' replicates'
        : 'One run (no spread across replicates)';
      el('p', spread + ' · ' + result.rows.toLocaleString() + ' rows of ' + result.file +
         (result.sampled ? ' · evenly spaced display sample of the time steps' : '') + '.', content, 'epi-forecast-note');
      var states = result.series.filter(function (c) { return c.role === 'state'; });
      var flows = result.series.filter(function (c) { return c.role === 'flow'; });
      var chartError = null;
      try {
        await loadApexCharts();
        await panel(content, 'States', result, states, 0);
        // daily transitions; when they are all new infections (as in SEIR models), say so
        var infections = flows.length && flows.every(function (c) { return /infection/i.test(c.name); });
        await panel(content, infections ? 'New infections per day' : 'Transitions per day', result, flows, states.length);
      } catch (error) {
        chartError = error;
        el('p', error.message + ' Recorded files remain available in Resources.', content, 'epi-forecast-note');
      }
      // the parameters are a section of the run's Overview (run_overview.html); without it, a table here
      if (!root.closest('.epi-run')) parameters(content, result.config);
      state.loaded = !chartError;
      retry.hidden = state.loaded;
      if (chartError) status.textContent = chartError.message;
    } catch (error) {
      status.textContent = error.message || 'The simulation output could not be read. Please retry.';
      retry.hidden = false;
    } finally { state.loading = false; }
    retry.onclick = function () { window.epiSimulation(); };
  };

  /** Prepare the preview on page load when Simulation is the default tab. */
  function initialize() {
    var pane = document.getElementById('tab-simulation');
    if (pane && pane.style.display !== 'none') window.epiSimulation();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialize);
  else initialize();
}());
