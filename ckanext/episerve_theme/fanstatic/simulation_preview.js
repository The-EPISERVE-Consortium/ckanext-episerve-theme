/* Simulation-run preview: median and 5–95 % band per state and flow, with a lazy, pinned ApexCharts renderer. */
(function () {
  'use strict';
  var state = {loading: false, loaded: false, charts: [], apexPromise: null};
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

  /** Render one chart panel for a role (states or flows). */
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

  /** Fetch the preview JSON when the Simulation tab is opened, allowing retries. */
  window.epiSimulation = async function () {
    var root = document.querySelector('.epi-simulation');
    if (!root || state.loading || state.loaded) return;
    var status = root.querySelector('.epi-forecast-status'), retry = root.querySelector('.epi-forecast-retry');
    var content = root.querySelector('.epi-forecast-content');
    state.loading = true; retry.hidden = true;
    status.textContent = 'Preparing simulation preview…';
    try {
      var url = '/simulation-preview/' + encodeURIComponent(root.dataset.qid);
      if (root.dataset.version) url += '?version=' + encodeURIComponent(root.dataset.version);
      var response = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
      var result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Preview unavailable.');
      state.charts.forEach(function (instance) { instance.destroy(); });
      state.charts = [];
      content.replaceChildren();
      status.textContent = 'Run artifact version ' + result.artifact_commit.slice(0, 12) + ' · ' + (result.cached ? 'Saved preview' : 'Preview prepared');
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
        await panel(content, 'Flows', result, flows, states.length);
      } catch (error) {
        chartError = error;
        el('p', error.message + ' Recorded files remain available in Resources.', content, 'epi-forecast-note');
      }
      parameters(content, result.config);
      state.loaded = !chartError;
      retry.hidden = state.loaded;
      if (chartError) status.textContent = chartError.message;
    } catch (error) {
      status.textContent = error.message || 'Preview unavailable. Please retry.';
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
