/* The three incidence charts of the homepage, read in the browser from the datasets' Parquet files on the
 * DOIP server (needs vendor/hyparquet.min.js and ApexCharts). Values are shown as published, not averaged.
 */
(function (global) {
  'use strict';

  var DAY = 86400000;
  var WEEK = 7 * DAY;
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  /* Monday (UTC) of an ISO week such as "2026-W50". */
  function isoWeekStart(isoWeek) {
    var parts = isoWeek.split('-W');
    var jan4 = Date.UTC(Number(parts[0]), 0, 4);
    var firstMonday = jan4 - ((new Date(jan4).getUTCDay() + 6) % 7) * DAY;
    return firstMonday + (Number(parts[1]) - 1) * WEEK;
  }

  function series(rows, timeOf, valueColumn) {
    return rows
      .filter(function (r) { return r[valueColumn] !== null && r[valueColumn] !== undefined; })
      .map(function (r) { return [timeOf(r), Number(r[valueColumn])]; })
      .sort(function (a, b) { return a[0] - b[0]; });
  }

  function covidSeries(rows) {
    var all = series(rows.filter(function (r) { return r['Altersgruppe'] === '00+'; }),
      function (r) { return Date.parse(r['Meldedatum']); }, 'Inzidenz_7-Tage');
    if (!all.length) return all;
    var from = all[all.length - 1][0] - 364 * DAY;
    return all.filter(function (p) { return p[0] > from; });
  }

  function weekly(rows, weekColumn) {
    return series(rows, function (r) { return isoWeekStart(r[weekColumn]); }, 'Inzidenz').slice(-52);
  }

  function iliSeries(rows) {
    return weekly(rows.filter(function (r) {
      return r['Erkrankung'] === 'ILI' && r['Region'] === 'Bundesweit' && r['Altersgruppe'] === '00+';
    }), 'Kalenderwoche');
  }

  function rsvSeries(rows) {
    return weekly(rows.filter(function (r) {
      return r['Region'] === 'Deutschland' && r['Altersgruppe'] === '00+';
    }), 'Meldewoche');
  }

  /* The latest value and its change in percent from the value 7 days before (null if there is none). */
  function summary(points) {
    var last = points[points.length - 1];
    var before = points.filter(function (p) { return p[0] === last[0] - WEEK; })[0];
    return {
      time: last[0],
      value: last[1],
      change: before && before[1] !== 0 ? (last[1] - before[1]) / before[1] * 100 : null
    };
  }

  function dayLabel(time) {
    var d = new Date(time);
    return d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
  }

  function weekLabel(monday) {
    var start = new Date(monday);
    var end = new Date(monday + 6 * DAY);
    var thursday = new Date(monday + 3 * DAY);
    var week = Math.floor((thursday - Date.UTC(thursday.getUTCFullYear(), 0, 1)) / WEEK) + 1;
    var from = start.getUTCMonth() === end.getUTCMonth()
      ? start.getUTCDate() + '–'
      : start.getUTCDate() + ' ' + MONTHS[start.getUTCMonth()] + ' – ';
    return 'W' + week + ' (' + from + dayLabel(end.getTime()) + ')';
  }

  function changeLabel(change) {
    if (change === null) return '';
    var rounded = Math.round(change);
    if (rounded === 0) return 'no change vs previous week';
    return (rounded > 0 ? '▲ ' : '▼ ') + Math.abs(rounded) + '% vs previous week';
  }

  var api = {
    covidSeries: covidSeries, iliSeries: iliSeries, rsvSeries: rsvSeries,
    summary: summary, dayLabel: dayLabel, weekLabel: weekLabel, changeLabel: changeLabel
  };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
    return;
  }

  var CHARTS = [
    { id: 'epi-chart-0', path: 'Q5026620385284/COVID-19-Faelle_7-Tage-Inzidenz_Deutschland.parquet',
      columns: ['Meldedatum', 'Altersgruppe', 'Inzidenz_7-Tage'], series: covidSeries, period: dayLabel,
      color: '#f59e0b', yLabel: 'Incidence per 100,000 (7-day)' },
    { id: 'epi-chart-1', path: 'Q3274128860531/GrippeWeb_Daten_des_Wochenberichts.parquet',
      columns: ['Kalenderwoche', 'Erkrankung', 'Region', 'Altersgruppe', 'Inzidenz'], series: iliSeries,
      period: weekLabel, color: '#10b981', yLabel: 'Incidence per 100,000 (weekly)' },
    { id: 'epi-chart-2', path: 'Q4184107577964/IfSG_RSVfaelle.parquet',
      columns: ['Meldewoche', 'Region', 'Altersgruppe', 'Inzidenz'], series: rsvSeries,
      period: weekLabel, color: '#8b5cf6', yLabel: 'Incidence per 100,000 (weekly)' }
  ];

  function render(chart, points) {
    new global.ApexCharts(document.getElementById(chart.id), {
      chart: {
        type: 'area', height: '100%', toolbar: { show: false },
        zoom: { enabled: false }, animations: { enabled: false }, parentHeightOffset: 0
      },
      series: [{ name: 'Incidence', data: points }],
      colors: [chart.color],
      stroke: { width: 2.5, curve: 'smooth' },
      fill: { type: 'gradient', gradient: { shadeIntensity: 1, opacityFrom: 0.45, opacityTo: 0.03, stops: [0, 100] } },
      markers: { size: 0 },
      dataLabels: { enabled: false },
      legend: { show: false },
      xaxis: {
        type: 'datetime', tickAmount: 6,
        labels: { style: { fontSize: '10px', colors: '#64748b' }, datetimeUTC: false },
        axisBorder: { show: false }, axisTicks: { show: false },
        tooltip: { enabled: false }
      },
      yaxis: {
        title: { text: chart.yLabel, style: { fontSize: '10px', color: '#64748b', fontWeight: 400 } },
        labels: { style: { fontSize: '10px', colors: '#64748b' }, formatter: function (v) { return v.toLocaleString('en-US'); } }
      },
      grid: { xaxis: { lines: { show: false } }, yaxis: { lines: { show: true } }, borderColor: 'rgba(0,0,0,0.05)' },
      tooltip: { x: { format: 'MMM d, yyyy' } }
    }).render();
  }

  function showLatest(chart, points) {
    var latest = summary(points);
    var box = document.getElementById(chart.id + '-latest');
    box.querySelector('.epi-chart-value').textContent = latest.value.toLocaleString('en-US');
    box.querySelector('.epi-chart-unit').textContent = 'per 100,000';
    box.querySelector('.epi-chart-change').textContent = changeLabel(latest.change);
    box.querySelector('.epi-chart-date').textContent = chart.period(latest.time);
  }

  function load(base, chart) {
    fetch(base + '/doip/retrieve/' + chart.path, { credentials: 'omit' })
      .then(function (response) {
        if (!response.ok) throw new Error(response.status);
        return response.arrayBuffer();
      })
      .then(function (file) {
        return global.hyparquet.parquetReadObjects({ file: file, columns: chart.columns });
      })
      .then(function (rows) {
        var points = chart.series(rows);
        if (!points.length) throw new Error('no data');
        showLatest(chart, points);
        render(chart, points);
      })
      .catch(function () {
        document.getElementById(chart.id).innerHTML =
          '<p style="text-align:center;padding-top:3rem;color:#64748b;font-size:0.85rem;">Chart could not be loaded.</p>';
      });
  }

  var root = document.getElementById('epi-home-charts');
  if (root) CHARTS.forEach(function (chart) { load(root.dataset.doipUrl, chart); });
}(typeof window !== 'undefined' ? window : this));
