/* Generic input/output previews with a lazy, pinned ApexCharts renderer. */
(function () {
  'use strict';
  var state = {loading: false, loaded: false, charts: [], apexPromise: null};

  /** Create an element using textContent so artifact values remain inert text. */
  function el(tag, text, parent, cls) {
    var node = document.createElement(tag);
    if (text !== null && text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    if (parent) parent.appendChild(node);
    return node;
  }

  /** Parse only explicit calendar dates and ISO weeks, preserving their meaning. */
  function calendar(value) {
    var text = String(value), week = /^(\d{4})-W(\d{2})$/.exec(text);
    if (week) {
      var number = Number(week[2]);
      if (number < 1 || number > 53) return null;
      var january = new Date(Date.UTC(Number(week[1]), 0, 4));
      return january.getTime() - ((january.getUTCDay() + 6) % 7) * 86400000 + (number - 1) * 604800000;
    }
    if (!/^\d{4}-\d{2}-\d{2}(?:[T ].*)?$/.test(text)) return null;
    var normalized = text.replace(' ', 'T');
    if (normalized.length > 10 && !/(Z|[+-]\d{2}:?\d{2})$/.test(normalized)) normalized += 'Z';
    var timestamp = Date.parse(normalized);
    return Number.isFinite(timestamp) ? timestamp : null;
  }

  /** Align supplied input, predictions, and explicitly associated observations.
   *
   * Args:
   *   input: Selected supplied-input series, or null.
   *   forecast: Selected recorded-prediction series, or null.
   *   reference: Matching benchmark observation series, or null.
   *
   * Returns:
   *   Combined chart points; observed values appear only at prediction coordinates.
   */
  function combine(input, forecast, reference) {
    var inputs = input ? input.points : [], outputs = forecast ? forecast.points : [];
    var allDates = inputs.concat(outputs).every(function (point) { return calendar(point.x) !== null; });
    var positional = input && forecast && forecast.position_axis && input.row_positions;
    var allNumeric = inputs.concat(outputs).every(function (point) { return point.x !== '' && Number.isFinite(Number(point.x)); });
    var sameAxis = !input || !forecast || input.axis === forecast.axis;
    var sharedCategories = input && forecast && inputs.some(function (point) {
      return outputs.some(function (other) { return point.x === other.x; });
    });
    var unaligned = Boolean(input && forecast && !allDates && !positional && !(allNumeric && sameAxis) && !(sameAxis && sharedCategories));
    var byKey = new Map(), sequence = 0;

    /** Add one source's observations to a shared coordinate map. */
    function add(points, history) {
      points.forEach(function (point, index) {
        var metric = allDates ? calendar(point.x) : (positional ? (history ? input.row_positions[index] : Number(point.x)) : (allNumeric ? Number(point.x) : null));
        var key = metric === null ? String(point.x) : String(metric);
        var merged = byKey.get(key);
        if (!merged) {
          merged = {x: allDates ? new Date(metric).toISOString().replace(/T00:00:00\.000Z$/, '') : (positional ? String(metric) : String(point.x)),
                    axis_value: metric === null ? sequence++ : metric};
          byKey.set(key, merged);
        }
        if (history) { merged.history = point.value; merged.input_x = point.x; }
        else { merged.value = point.value; merged.q10 = point.q10; merged.q90 = point.q90; }
      });
    }
    add(inputs, true); add(outputs, false);
    // Only overlay observed values at existing prediction coordinates. Never
    // guess row positions or extend the model's supplied history with truth.
    if (reference && !reference.duplicate_x && !unaligned) {
      reference.points.forEach(function (point) {
        var metric = allDates ? calendar(point.x) : (!positional && sameAxis && reference.axis === (forecast || input).axis && allNumeric ? Number(point.x) : null);
        if ((allDates && metric === null) || positional) return;
        if (!allDates && reference.axis !== (forecast || input).axis) return;
        var key = metric === null ? String(point.x) : String(metric);
        var recorded = byKey.get(key);
        if (recorded && Object.prototype.hasOwnProperty.call(recorded, 'value')) recorded.observed = point.value;
      });
    }
    var points = Array.from(byKey.values()).sort(function (a, b) { return a.axis_value - b.axis_value; });
    var first = points.findIndex(function (point) { return Object.prototype.hasOwnProperty.call(point, 'value'); });
    var last = points.length - 1;
    while (last > first && !Object.prototype.hasOwnProperty.call(points[last], 'value')) last--;
    var viewStart = Math.max(0, first - Math.max(20, outputs.length * 4));
    var viewEnd = Math.max(viewStart + 2, last + 1);
    return {column: forecast ? forecast.column : input.column, label: forecast ? forecast.label : input.label,
            date_axis: allDates, axis: allDates ? 'Date' : (positional ? 'Input row position' : (forecast ? forecast.axis : input.axis)),
            points: points, observed_rows: points.filter(function (point) { return Object.prototype.hasOwnProperty.call(point, 'observed'); }).length,
            input_rows: input ? input.rows : 0, forecast_rows: forecast ? forecast.rows : 0,
            sampled: Boolean(input && input.sampled || forecast && forecast.sampled),
            duplicate_x: Boolean(input && input.duplicate_x || forecast && forecast.duplicate_x), unaligned: unaligned,
            initial_zoom: Math.min(100, Math.max(1, Math.ceil((viewEnd - viewStart) / Math.max(1, points.length) * 100))),
            initial_position: Math.round(viewStart / Math.max(1, points.length - (viewEnd - viewStart)) * 100)};
  }

  /** Split observations at the forecast start: before it the model could use them, from it on they are held out.
   *
   * A model cannot use values from the period it forecasts as history (e.g. with prediction_offset the
   * input file goes on past the forecast), so supplied rows from the forecast start on count as held out.
   *
   * Args:
   *   points: Combined chart points.
   *
   * Returns:
   *   {input, heldout}: {x, y} lists; heldout uses the benchmark value where present, else the supplied
   *   row, and starts at the last input point when supplied rows reach into the forecast (no gap).
   */
  function splitObserved(points) {
    var has = function (point, key) { return Object.prototype.hasOwnProperty.call(point, key); };
    var first = points.findIndex(function (point) { return has(point, 'value'); });
    var start = first < 0 ? Infinity : points[first].axis_value;
    var y = function (value) { return Number.isFinite(value) ? value : null; };
    var input = points.filter(function (point) { return has(point, 'history') && point.axis_value < start; })
      .map(function (point) { return {x:point.axis_value, y:y(point.history)}; });
    var later = points.filter(function (point) { return point.axis_value >= start && (has(point, 'observed') || has(point, 'history')); });
    var heldout = later.map(function (point) { return {x:point.axis_value, y:y(has(point, 'observed') ? point.observed : point.history)}; });
    if (input.length && later.some(function (point) { return has(point, 'history'); })) heldout.unshift(input[input.length - 1]);
    return {input:input, heldout:heldout, count:later.length};
  }

  /** Locate a visual connector only when the supplied series ends before the forecast. */
  function forecastTransition(points) {
    var first = points.findIndex(function (point) { return Object.prototype.hasOwnProperty.call(point, 'value'); });
    var last = -1;
    points.forEach(function (point, index) { if (Object.prototype.hasOwnProperty.call(point, 'history')) last = index; });
    if (first < 0 || last < 0 || last >= first || !Number.isFinite(points[last].history) || !Number.isFinite(points[first].value)) return null;
    return {from:last, to:first};
  }

  /** Create a labelled selector that turns into plain text when there is only one choice.
   *
   * Args:
   *   parent: Element receiving the label.
   *   name: Visible and accessible selector name.
   *
   * Returns:
   *   The select element; call fitSelect after filling it.
   */
  function selectorIn(parent, name) {
    var label = el('label', null, parent, 'epi-forecast-series');
    el('span', name, label, 'epi-fc-label');
    var select = el('select', null, label);
    select.setAttribute('aria-label', name);
    el('span', null, label, 'epi-fc-fixed').hidden = true;
    return select;
  }

  /** Show a selector with one choice as plain text. */
  function fitSelect(select) {
    var fixed = select.parentNode.querySelector('.epi-fc-fixed'), single = select.options.length <= 1;
    select.hidden = single; fixed.hidden = !single;
    fixed.textContent = single && select.options.length ? select.options[0].textContent : '';
  }

  /** Zoom, reset and download buttons for one chart.
   *
   * Args:
   *   tools: Element receiving the buttons.
   *   instance: Rendered chart.
   *   ranges: {full, start} axis ranges from viewRanges.
   *   filename: Name of the downloaded PNG.
   */
  function chartTools(tools, instance, ranges, filename) {
    tools.replaceChildren();
    tools.title = 'Drag across the chart to zoom into a range';
    function button(label, title, icon, onClick) {
      var node = el('button', icon ? null : label, tools, 'epi-fc-tool' + (icon ? '' : ' epi-fc-tool-text'));
      node.type = 'button'; node.title = title;
      if (icon) { node.setAttribute('aria-label', label); el('i', null, node, 'fa-solid ' + icon).setAttribute('aria-hidden', 'true'); }
      node.addEventListener('click', onClick);
    }
    // updateOptions, not zoomX: the library ignores the first zoomX call after rendering.
    function show(min, max) { return instance.updateOptions({xaxis:{min:min, max:max}}, false, false); }
    function zoomBy(factor) {
      var g = instance.w.globals, centre = (g.minX + g.maxX) / 2, half = (g.maxX - g.minX) * factor / 2;
      show(Math.max(ranges.full.min, centre - half), Math.min(ranges.full.max, centre + half));
    }
    button('Zoom in', 'Zoom in', 'fa-magnifying-glass-plus', function () { zoomBy(0.5); });
    button('Zoom out', 'Zoom out', 'fa-magnifying-glass-minus', function () { zoomBy(2); });
    if (ranges.start.min !== ranges.full.min || ranges.start.max !== ranges.full.max) {
      button('Forecast', 'Show the forecast and the time before it', null, function () { show(ranges.start.min, ranges.start.max); });
    }
    button('Full range', 'Show the full range', null, function () { show(ranges.full.min, ranges.full.max); });
    button('Download', 'Download the chart as PNG', 'fa-download', function () {
      instance.dataURI({scale:2}).then(function (image) {
        var link = document.createElement('a'); link.href = image.imgURI; link.download = filename; link.click();
      });
    });
  }

  /** Offer compatible input and prediction series together in one chart. */
  function combinedChart(parent, result) {
    var root = parent.closest ? parent.closest('.epi-forecast') : null, titles = {};
    try { JSON.parse((root && root.dataset.inputs) || '[]').forEach(function (input) { titles[input.qid] = input.title; }); } catch (error) { /* titles are optional */ }
    var choices = [];
    result.inputs.forEach(function (input) {
      input.series.forEach(function (series) { choices.push({series:series, filename:input.filename, reference:input.reference, qid:input.qid}); });
    });
    var panel = el('section', null, parent, 'epi-forecast-panel');
    var head = el('div', null, panel, 'epi-fc-head');
    el('h3', 'Forecast results', head);
    var sub = el('p', null, head, 'epi-fc-sub');
    var toolbar = el('div', null, panel, 'epi-fc-toolbar');
    var controls = el('div', null, toolbar, 'epi-forecast-controls');
    var forecasts = selectorIn(controls, 'Prediction series');
    result.predictions.forEach(function (series, index) { var option = el('option', series.label, forecasts); option.value = index; });
    fitSelect(forecasts);
    var inputSelect = selectorIn(controls, 'Input series');
    var tools = el('div', null, toolbar, 'epi-fc-tools');
    var host = el('div', null, panel), selectedInputs = [], instance = null;

    /** Replace the graph after a series choice while releasing library handlers. */
    async function render() {
      forecasts.disabled = true; inputSelect.disabled = true;
      destroyChart(instance);
      instance = null;
      host.replaceChildren(); tools.replaceChildren(); sub.textContent = '';
      var input = selectedInputs[Number(inputSelect.value)];
      var forecast = result.predictions[Number(forecasts.value)];
      var references = input && input.reference && forecast ? input.reference.series.filter(function (series) {
        return series.column === forecast.column && Object.keys(series.groups).every(function (key) {
          return series.groups[key] === forecast.groups[key] || series.groups[key] === input.series.groups[key];
        });
      }) : [];
      var merged = input || forecast ? [combine(input && input.series, forecast, references.length === 1 ? references[0] : null)] : [];
      if (merged.length) {
        sub.textContent = [input && titles[input.qid], merged[0].column,
          merged[0].forecast_rows ? merged[0].forecast_rows + (merged[0].forecast_rows === 1 ? ' forecast step' : ' forecast steps') : '']
          .filter(Boolean).join(' · ');
      }
      try {
        instance = await chart(host, tools, merged);
        return Boolean(instance);
      } finally {
        forecasts.disabled = !result.predictions.length; inputSelect.disabled = !selectedInputs.length;
      }
    }

    /** Match target columns and retain explicit categorical input choices. */
    async function chooseInputs() {
      var forecast = result.predictions[Number(forecasts.value)];
      selectedInputs = choices.filter(function (choice) { return !forecast || choice.series.column === forecast.column; });
      inputSelect.replaceChildren();
      selectedInputs.forEach(function (choice, index) {
        var option = el('option', choice.series.label + ' · ' + choice.filename, inputSelect); option.value = index;
      });
      if (!selectedInputs.length) { var option = el('option', 'No matching input series', inputSelect); option.value = '-1'; }
      inputSelect.disabled = !selectedInputs.length;
      fitSelect(inputSelect);
      if (forecast) {
        var matching = selectedInputs.findIndex(function (choice) {
          return Object.keys(forecast.groups).every(function (key) { return choice.series.groups[key] === forecast.groups[key]; });
        });
        if (matching >= 0) inputSelect.value = matching;
      }
      return render();
    }
    /** Keep chart update failures visible and retryable without uncaught promises. */
    function updateError(error) {
      el('p', 'The chart could not be updated. Change the selection to retry.', host, 'epi-forecast-note');
      console.error('Forecast chart update failed:', error);
    }
    inputSelect.addEventListener('change', function () { render().catch(updateError); });
    forecasts.addEventListener('change', function () { chooseInputs().catch(updateError); });
    forecasts.disabled = !result.predictions.length;
    return chooseInputs();
  }

  /** Load the pinned MIT-licensed chart library only after the tab is opened. */
  function loadApexCharts() {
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

  /** Release one chart without disturbing other previews on the page.
   *
   * Args:
   *   instance: Chart to destroy, or null when nothing has rendered.
   */
  function destroyChart(instance) {
    if (!instance) return;
    instance.destroy();
    state.charts = state.charts.filter(function (candidate) { return candidate !== instance; });
  }

  /** Release library event handlers and resize observers before replacing a chart. */
  function destroyCharts() {
    state.charts.forEach(function (instance) { instance.destroy(); });
    state.charts = [];
  }

  /** Compute the initial forecast-focused viewport without discarding earlier input. */
  function initialRange(series) {
    var points = series.points;
    var count = Math.max(2, Math.ceil(points.length * (series.initial_zoom || 100) / 100));
    var start = Math.round(Math.max(0, points.length - count) * Math.min(100, series.initial_position || 0) / 100);
    var selected = points.slice(start, start + count);
    return {min:selected[0].axis_value, max:selected[selected.length - 1].axis_value};
  }

  /** The full axis range and the forecast-focused start view.
   *
   * Args:
   *   series: Combined series from combine().
   *
   * Returns:
   *   {full: {min, max}, start: {min, max}} in axis coordinates.
   */
  function viewRanges(series) {
    var points = series.points;
    return {full:{min:points[0].axis_value, max:points[points.length - 1].axis_value}, start:initialRange(series)};
  }

  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  /** Date axis ticks: "Aug 2022" when ticks are 45 days or more apart, else "12 Aug" (tooltips keep ISO dates). */
  function tickDate(value, timestamp, opts) {
    var g = opts && opts.w && opts.w.globals, span = g ? g.maxX - g.minX : Infinity;
    var date = new Date(Number(timestamp !== undefined ? timestamp : value));
    if (!Number.isFinite(date.getTime())) return '';
    return span / 5 >= 45 * 86400000 ? MONTHS[date.getUTCMonth()] + ' ' + date.getUTCFullYear() : date.getUTCDate() + ' ' + MONTHS[date.getUTCMonth()];
  }

  /** Draw the forecast-window shading and the uncertainty band underneath the lines. */
  function layerBehind(context) {
    var band = context.el.querySelector('.apexcharts-rangeArea-series, .apexcharts-rangearea-series');
    var lines = context.el.querySelector('.apexcharts-line-series');
    if (band && lines && band.parentNode === lines.parentNode) lines.parentNode.insertBefore(band, lines);
    var shading = context.el.querySelector('.apexcharts-xaxis-annotations'), first = band || lines;
    if (shading && first && shading.parentNode === first.parentNode) first.parentNode.insertBefore(shading, first);
  }

  var WIDE = function () { return (window.innerWidth || 1024) > 600; };

  /** Build mixed range-area and line options from already aligned cached data. */
  function chartOptions(series) {
    var points = series.points, transition = forecastTransition(points);
    var range = initialRange(series);
    var dateAxis = series.date_axis;

    /** Format coordinates without converting recorded row positions into dates. */
    function formatX(value) {
      if (dateAxis) return new Date(Number(value)).toISOString().slice(0, 10);
      var match = points.find(function (point) { return point.axis_value === Number(value); });
      return match ? match.x : String(Number(Number(value).toPrecision(6)));
    }

    /** Preserve genuine nulls while omitting coordinates absent from this series. */
    function lineData(key) {
      return points.filter(function (point) { return Object.prototype.hasOwnProperty.call(point, key); }).map(function (point) {
        return {x:point.axis_value, y:Number.isFinite(point[key]) ? point[key] : null};
      });
    }
    var forecast = lineData('value'), observed = splitObserved(points);
    var band = points.filter(function (point) { return Object.prototype.hasOwnProperty.call(point, 'value'); }).map(function (point) {
      var valid = Number.isFinite(point.q10) && Number.isFinite(point.q90) && point.q10 <= point.q90;
      return {x:point.axis_value, y:valid ? [point.q10, point.q90] : [null, null]};
    });
    var hasBand = band.some(function (point) { return point.y.every(Number.isFinite); });
    if (!hasBand) band = [];
    var connector = transition ? [
      {x:points[transition.from].axis_value, y:points[transition.from].history},
      {x:points[transition.to].axis_value, y:points[transition.to].value}
    ] : [];
    return {
      chart: {
        type:hasBand ? 'rangeArea' : 'line', height:350, animations:{enabled:false}, fontFamily:'inherit',
        parentHeightOffset:0, redrawOnParentResize:true, redrawOnWindowResize:true,
        // The library's toolbar stays hidden (drag-to-zoom still works); chartTools draws the buttons.
        toolbar:{show:false, autoSelected:'zoom'},
        zoom:{enabled:true, type:'x', autoScaleYaxis:true}, events:{mounted:layerBehind, updated:layerBehind}
      },
      series: [
        {name:'Reported q10–q90', type:hasBand ? 'rangeArea' : 'line', data:band},
        {name:'Input supplied', type:'line', data:observed.input},
        {name:'Recorded predictions', type:'line', data:forecast},
        {name:'Transition', type:'line', data:connector},
        {name:'Observed values', type:'line', data:observed.heldout}
      ],
      // Blue predictions and band, dark observations (dashed when held out); red stays free for errors.
      colors:['#2f6fb3', '#1f2a3a', '#1d5fa8', '#1d5fa8', '#111827'],
      stroke:{curve:'straight', width:[0, 2, 3, 3, 2], dashArray:[0, 0, 0, 0, 5]},
      fill:{type:'solid', opacity:[0.2, 1, 1, 1, 1]},
      markers:{size:0, strokeWidth:0, hover:{size:4}},
      dataLabels:{enabled:false}, legend:{show:false},
      xaxis:{type:dateAxis ? 'datetime' : 'numeric', min:range.min, max:range.max,
             tickAmount:5, labels:{datetimeUTC:true, hideOverlappingLabels:true, rotate:0, formatter:dateAxis ? tickDate : formatX,
                                  style:{colors:'#52657d', fontSize:'12px'}}, tooltip:{enabled:false},
             title:{text:series.axis, style:{color:'#52657d', fontSize:'12px', fontWeight:500}}},
      yaxis:{decimalsInFloat:3, title:{text:WIDE() ? series.column : undefined, style:{color:'#52657d', fontSize:'12px', fontWeight:500}},
             labels:{style:{colors:'#52657d', fontSize:'12px'},
              formatter:function (value) { return Number.isFinite(value) ? Number(value.toPrecision(5)).toLocaleString() : ''; }}},
      grid:{borderColor:'#e2e8f0', padding:{left:8, right:12}},
      annotations:{xaxis:forecast.length ? [
        {x:forecast[0].x, x2:forecast[forecast.length - 1].x, fillColor:'#dbe7f5', opacity:0.45, borderColor:'transparent',
         label:{text:WIDE() ? 'Forecast window' : '', orientation:'horizontal', position:'top', textAnchor:'start', offsetX:6, offsetY:16,
                borderWidth:0, style:{background:'transparent', color:'#334e6d', fontSize:'12px', fontWeight:500}}},
        {x:forecast[0].x, borderColor:'#7b8fa8', strokeDashArray:4}] : []},
      tooltip:{shared:false, intersect:false, enabledOnSeries:[0, 1, 2, 4],
        custom:function (context) {
          var entry = context.w.config.series[context.seriesIndex].data[context.dataPointIndex];
          if (!entry) return '';
          var point = points.find(function (candidate) { return candidate.axis_value === entry.x; });
          if (!point) return '';
          // Build text with DOM APIs, then serialize: version 3 expects an HTML string.
          var box = el('div', null, null, 'epi-forecast-apex-tooltip');
          el('strong', point.x, box);
          el('div', series.column, box);
          if (Object.prototype.hasOwnProperty.call(point, 'history')) {
            el('div', 'Observed (model input): ' + (point.history === null ? 'missing' : point.history), box);
            if (point.input_x && point.input_x !== point.x) el('div', 'Input label: ' + point.input_x, box);
          }
          if (Object.prototype.hasOwnProperty.call(point, 'value')) el('div', 'Prediction: ' + (point.value === null ? 'missing' : point.value), box);
          if (Object.prototype.hasOwnProperty.call(point, 'observed')) el('div', 'Observed (held out): ' + (point.observed === null ? 'missing' : point.observed), box);
          if (Number.isFinite(point.q10) && Number.isFinite(point.q90)) el('div', '10–90% interval: ' + point.q10 + ' – ' + point.q90, box);
          return box.outerHTML;
        }
      },
      responsive:[{breakpoint:600, options:{chart:{height:330}, xaxis:{tickAmount:3}, grid:{padding:{left:4, right:4}}}}]
    };
  }

  /** Render the combined chart, its legend and its buttons.
   *
   * Args:
   *   host: Element receiving notes, the chart, the legend and the counts.
   *   tools: Toolbar element receiving the zoom, reset and download buttons.
   *   allSeries: Combined series (at most one is drawn).
   *
   * Returns:
   *   The rendered chart, or undefined when nothing could be drawn.
   */
  async function chart(host, tools, allSeries) {
    var note = el('p', '', host, 'epi-forecast-note');
    if (!allSeries.length) { note.textContent = 'A reliable chart mapping is unavailable. Inspect the recorded files in Resources.'; return; }
    var series = allSeries[0];
    if (series.unaligned) {
      note.textContent = 'These recorded axes cannot be aligned reliably without guessing. Inspect the recorded input and predictions in Resources.'; return;
    }
    if (series.duplicate_x) { note.textContent = 'Repeated axis values make a single line ambiguous. Use the series selector or inspect the recorded files in Resources.'; return; }
    if (!series.points.length) { note.textContent = 'No values available.'; return; }
    note.remove();
    var chartHost = el('div', null, host, 'epi-forecast-chart');
    chartHost.setAttribute('role', 'region'); chartHost.setAttribute('aria-label', 'Forecast results: ' + series.label);
    var legend = el('ul', null, host, 'epi-fc-legend');
    function key(kind, text) { var item = el('li', null, legend); el('span', null, item, 'epi-fc-key epi-fc-key-' + kind); el('span', text, item); }
    var observed = splitObserved(series.points), hasHistory = observed.input.length > 0;
    var hasBand = series.points.some(function (point) { return Number.isFinite(point.q10) && Number.isFinite(point.q90) && point.q10 <= point.q90; });
    if (hasHistory) key('observed', 'Observed (model input)');
    if (observed.count) key('heldout', 'Observed (held out)');
    if (series.forecast_rows) key('prediction', 'Prediction');
    if (hasBand) key('band', '10–90% interval');
    if (series.forecast_rows) key('window', 'Forecast window');
    el('p', series.axis + ' · ' + series.input_rows + ' input rows · ' + series.forecast_rows + ' predictions' +
      (observed.count ? ' · ' + observed.count + ' held-out observations' : '') +
      (series.sampled ? ' · input display is sampled' : '') + '. The model may not have used every input row.', host, 'epi-fc-foot');
    // Omit chart.id: v3 copies its global named-chart registry into options,
    // creating cyclic configuration when a registered chart is later updated.
    var instance = new window.ApexCharts(chartHost, chartOptions(series));
    state.charts.push(instance);
    try {
      await instance.render();
      chartTools(tools, instance, viewRanges(series), 'forecast.png');
    } catch (error) {
      state.charts = state.charts.filter(function (candidate) { return candidate !== instance; });
      try { instance.destroy(); } catch (cleanupError) { /* Rendering never completed. */ }
      throw new Error('The interactive chart could not be rendered. Please retry.');
    }
    return instance;
  }

  /** Prepare explicit column pairs without deduplicating or aggregating rows.
   *
   * Args:
   *   file: Preview descriptor containing aligned sampled rows and column metadata.
   *   xIndex: Selected X column index.
   *   yIndex: Selected numeric Y column index.
   *
   * Returns:
   *   Chart options and display counts, or null if no usable pairs exist.
   */
  function manualOptions(file, xIndex, yIndex) {
    var data = file.data, xColumn = data.columns[xIndex], yColumn = data.columns[yIndex];
    if (!xColumn || !yColumn || !yColumn.numeric) return null;
    var rows = data.rows.map(function (cells, index) { return {cells:cells, row:data.row_numbers[index]}; }).filter(function (row) {
      return row.cells[xIndex] !== null && row.cells[xIndex] !== '';
    });
    var dates = rows.length > 0 && rows.every(function (row) { return calendar(row.cells[xIndex]) !== null; });
    var numeric = rows.every(function (row) { return String(row.cells[xIndex]).trim() !== '' && Number.isFinite(Number(row.cells[xIndex])); });
    var categories = new Map(), seen = new Set(), repeated = Boolean(xColumn.duplicate);
    var points = rows.map(function (row) {
      var label = String(row.cells[xIndex]);
      if (!categories.has(label)) categories.set(label, categories.size);
      var coordinate = dates ? calendar(label) : (numeric ? Number(label) : categories.get(label));
      if (seen.has(coordinate)) repeated = true;
      seen.add(coordinate);
      var point = {x:label, axis_value:coordinate, row:row.row, cells:row.cells};
      point[file.prediction ? 'value' : 'history'] = Number.isFinite(row.cells[yIndex]) ? row.cells[yIndex] : null;
      return point;
    }).sort(function (a, b) { return a.axis_value - b.axis_value; });
    if (!points.length || !points.some(function (point) { return Number.isFinite(point.cells[yIndex]); })) return null;
    var series = {points:points, date_axis:dates, column:yColumn.name, label:yColumn.name,
                  initial_zoom:100, initial_position:0};
    var options = chartOptions(series);
    options.chart.type = repeated ? 'scatter' : 'line';
    options.series = [{name:yColumn.name, type:options.chart.type, data:points.map(function (point) {
      return {x:point.axis_value, y:point[file.prediction ? 'value' : 'history']};
    })}];
    options.colors = [file.prediction ? '#1d5fa8' : '#1f2a3a'];
    options.stroke = {curve:'straight', width:repeated ? 0 : 2, dashArray:0};
    options.fill = {opacity:1};
    options.chart.events = {};
    options.markers = {size:repeated ? 3 : 2, strokeWidth:0, hover:{sizeOffset:2}};
    options.annotations = {};
    options.xaxis.title = {text:xColumn.name};
    if (!dates && !numeric) {
      var categoryLabels = Array.from(categories.keys());
      options.xaxis.tickAmount = Math.min(5, Math.max(1, categoryLabels.length - 1));
      options.xaxis.decimalsInFloat = 0;
      options.xaxis.labels.formatter = function (value) { return categoryLabels[Math.round(Number(value))] || ''; };
    }
    options.yaxis.title = {text:yColumn.name};
    var min = points[0].axis_value, max = points[points.length - 1].axis_value;
    if (min === max) {
      min -= dates ? 86400000 : 1; max += dates ? 86400000 : 1;
      if (dates) options.xaxis.tickAmount = 2;
    }
    options.xaxis.min = min; options.xaxis.max = max;
    options.tooltip = {shared:false, intersect:false, custom:function (context) {
      var point = points[context.dataPointIndex];
      if (!point) return '';
      var box = el('div', null, null, 'epi-forecast-apex-tooltip');
      el('strong', xColumn.name + ': ' + point.x, box);
      el('div', yColumn.name + ': ' + (point.cells[yIndex] === null ? 'missing' : point.cells[yIndex]), box);
      el('div', 'Recorded row: ' + point.row, box);
      data.columns.forEach(function (column, index) {
        if (index !== xIndex && index !== yIndex && index < 7) el('div', column.name + ': ' + (point.cells[index] === null ? 'missing' : point.cells[index]), box);
      });
      return box.outerHTML;
    }};
    return {options:options, repeated:repeated, count:points.length, ranges:{full:{min:min, max:max}, start:{min:min, max:max}}};
  }

  /** Offer a file and X/Y columns when automatic chart mapping is unavailable.
   *
   * Args:
   *   parent: Container receiving the fallback controls and chart.
   *   result: Versioned preview including bounded column samples.
   */
  function manualFallback(parent, result) {
    var files = [];
    if (result.prediction_manual) files.push({label:'Recorded predictions', data:result.prediction_manual, prediction:true});
    result.inputs.forEach(function (input) {
      if (input.manual) files.push({label:'Input supplied · ' + input.filename, data:input.manual, prediction:false});
    });
    if (!files.length) return;
    var panel = el('section', null, parent, 'epi-forecast-panel epi-forecast-manual');
    el('h3', 'Choose chart axes', panel);
    el('p', 'Automatic mapping is unavailable for some recorded data. Choose a file and the columns to plot.', panel, 'epi-forecast-note');
    var toolbar = el('div', null, panel, 'epi-fc-toolbar');
    var controls = el('div', null, toolbar, 'epi-forecast-controls'), tools = el('div', null, toolbar, 'epi-fc-tools');

    /** Create one labelled column selector.
     *
     * Args:
     *   name: Accessible selector name.
     *
     * Returns:
     *   Empty select element.
     */
    function selector(name) {
      var label = el('label', name, controls, 'epi-forecast-series');
      var select = el('select', null, label);
      select.setAttribute('aria-label', name);
      return select;
    }
    var fileSelect = selector('Chart file'), xSelect = selector('X axis'), ySelect = selector('Y axis');
    files.forEach(function (file, index) { el('option', file.label, fileSelect).value = index; });
    var note = el('p', 'Select X and Y columns to draw the chart.', panel, 'epi-forecast-note');
    note.setAttribute('role', 'status');
    var host = el('div', null, panel), instance = null;

    /** Reset column choices when the user changes the recorded file. */
    function chooseFile() {
      destroyChart(instance); instance = null; host.replaceChildren(); tools.replaceChildren();
      xSelect.replaceChildren(); ySelect.replaceChildren();
      el('option', 'Choose a column', xSelect).value = '';
      el('option', 'Choose a numeric column', ySelect).value = '';
      var file = files[Number(fileSelect.value)];
      file.data.columns.forEach(function (column, index) {
        el('option', column.name, xSelect).value = index;
        if (column.numeric) el('option', column.name, ySelect).value = index;
      });
      ySelect.disabled = ySelect.options.length === 1;
      note.textContent = ySelect.disabled ? 'This file has no numeric columns for the Y axis.' : 'Select X and Y columns to draw the chart.';
    }

    /** Render only the chosen columns while preserving duplicate coordinates. */
    async function renderManual() {
      destroyChart(instance); instance = null; host.replaceChildren(); tools.replaceChildren();
      if (xSelect.value === '' || ySelect.value === '') { note.textContent = 'Select X and Y columns to draw the chart.'; return; }
      var file = files[Number(fileSelect.value)], prepared = manualOptions(file, Number(xSelect.value), Number(ySelect.value));
      if (!prepared) { note.textContent = 'No numeric values with a usable X coordinate are available for these columns.'; return; }
      note.textContent = prepared.count + ' plotted rows of ' + file.data.total + ' recorded rows' +
        (file.data.sampled ? ' · evenly spaced display sample across the full file' : '') +
        (file.data.truncated ? ' · long text labels are shortened' : '') +
        (prepared.repeated ? '. Repeated X values are shown as separate points; rows are not grouped or aggregated.' : '.');
      fileSelect.disabled = true; xSelect.disabled = true; ySelect.disabled = true;
      var chartHost = el('div', null, host, 'epi-forecast-chart');
      chartHost.setAttribute('role', 'region'); chartHost.setAttribute('aria-label', 'Selected columns chart');
      instance = new window.ApexCharts(chartHost, prepared.options);
      state.charts.push(instance);
      try { await instance.render(); chartTools(tools, instance, prepared.ranges, 'chart.png'); }
      catch (error) { destroyChart(instance); instance = null; note.textContent = 'The selected columns could not be plotted. Change the selection to retry.'; }
      finally { fileSelect.disabled = false; xSelect.disabled = false; ySelect.disabled = false; }
    }
    fileSelect.addEventListener('change', chooseFile);
    xSelect.addEventListener('change', function () { renderManual().catch(function () { note.textContent = 'The chart could not be updated. Change the selection to retry.'; }); });
    ySelect.addEventListener('change', function () { renderManual().catch(function () { note.textContent = 'The chart could not be updated. Change the selection to retry.'; }); });
    if (result.predictions.length) {
      var unavailable = files.findIndex(function (file) {
        return !file.prediction && result.inputs.some(function (input) { return input.manual === file.data && (!input.series.length || input.series.some(function (series) { return series.duplicate_x; })); });
      });
      if (unavailable >= 0) fileSelect.value = unavailable;
    }
    chooseFile();
  }

  /** Fetch preview JSON only when the model-run tab is opened, allowing retries. */
  window.epiForecast = async function () {
    var root = document.querySelector('.epi-forecast');
    if (!root || state.loading || state.loaded) return;
    var status = root.querySelector('.epi-forecast-status'), retry = root.querySelector('.epi-forecast-retry');
    var content = root.querySelector('.epi-forecast-content');
    state.loading = true; retry.hidden = true;
    status.textContent = 'Preparing input and forecast preview…';
    try {
      var url = '/forecast-preview/' + encodeURIComponent(root.dataset.qid);
      if (root.dataset.version) url += '?version=' + encodeURIComponent(root.dataset.version);
      var response = await fetch(url, {credentials:'same-origin', cache:'no-store'});
      var result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Preview unavailable.');
      destroyCharts();
      content.replaceChildren();
      status.textContent = 'Run artifact version ' + result.artifact_commit.slice(0, 12) + ' · ' + (result.cached ? 'Saved preview' : 'Preview prepared');
      result.warnings.forEach(function (message) {
        if ((result.prediction_manual || result.inputs.some(function (input) { return input.manual; })) &&
            message.indexOf('readable, but automatic chart mapping is unavailable.') >= 0) return;
        el('p', message.replace('The recorded output is shown as a table.', 'Inspect the recorded output in Resources.'), content, 'epi-forecast-note');
      });
      result.inputs.forEach(function (input) {
        if (input.observation_note) el('p', input.observation_note, content, 'epi-forecast-note');
      });
      var chartError = null;
      try {
        await loadApexCharts();
        var hasAutomatic = result.predictions.length || result.inputs.some(function (input) { return input.series.length; });
        var automatic = hasAutomatic ? await combinedChart(content, result) : false;
        if (!automatic || !result.predictions.length || result.inputs.some(function (input) {
          return input.manual && (!input.series.length || input.series.some(function (series) { return series.duplicate_x; }));
        })) manualFallback(content, result);
      } catch (error) {
        chartError = error;
        el('p', error.message + ' Recorded files remain available in Resources.', content, 'epi-forecast-note');
      }
      state.loaded = result.cacheable && !chartError;
      retry.hidden = state.loaded;
      if (chartError) status.textContent = chartError.message;
    } catch (error) {
      status.textContent = error.message || 'Preview unavailable. Please retry.';
      retry.hidden = false;
    } finally { state.loading = false; }
    retry.onclick = function () { window.epiForecast(); };
  };
  /** Prepare the preview on page load when Input & Forecast is the default tab. */
  function initializeForecast() {
    var pane = document.getElementById('tab-forecast');
    if (pane && pane.style.display !== 'none') window.epiForecast();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initializeForecast);
  else initializeForecast();
}());
