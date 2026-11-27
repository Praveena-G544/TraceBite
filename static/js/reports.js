/* =====================================================================
   static/js/reports.js  -  draws the charts on the Reports pages
   Each chart is described in the page as JSON:
       <canvas id="x"></canvas>  +  <script type="application/json" data-chart="x"> {...} </script>
   The data was calculated by SQL queries in Flask; this file only draws it.
   ===================================================================== */
(function () {
  "use strict";
  var charts = {};
  var PALETTE = ["--c-forest", "--c-butter", "--c-petrol", "--c-rose", "--c-pistachio", "--c-sage", "--c-teal"];

  function cssVar(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }

  function loadLibrary() {
    return new Promise(function (resolve, reject) {
      if (window.Chart) { return resolve(); }
      var script = document.createElement("script");
      script.src = "/static/js/vendor/chart.umd.min.js";
      script.onload = resolve;
      script.onerror = function () { reject(new Error("Chart.js could not be loaded (check your internet connection).")); };
      document.head.appendChild(script);
    });
  }

  function draw(canvasId, spec) {
    var canvas = document.getElementById(canvasId);
    if (!canvas) { return; }
    var box = canvas.parentElement;
    if (charts[canvasId]) { charts[canvasId].destroy(); }
    if (!spec.labels.length) { box.innerHTML = '<div class="empty"><strong>No data for this period</strong></div>'; return; }

    var text = cssVar("--muted"), grid = cssVar("--border");
    window.Chart.defaults.color = text;
    window.Chart.defaults.font.family = '"Segoe UI", system-ui, sans-serif';
    var doughnut = spec.type === "doughnut";

    var datasets = spec.datasets.map(function (set, i) {
      var colour = cssVar(PALETTE[i % PALETTE.length]);
      var out = { label: set.label, data: set.data };
      if (doughnut) {
        out.backgroundColor = spec.labels.map(function (_, j) { return cssVar(PALETTE[j % PALETTE.length]); });
        out.borderColor = cssVar("--surface"); out.borderWidth = 3;
      } else { out.backgroundColor = colour; out.borderColor = colour; out.borderRadius = 4; }
      return out;
    });

    var options = { maintainAspectRatio: false, plugins: { legend: { display: doughnut || datasets.length > 1, position: doughnut ? "right" : "top", align: "end", labels: { boxWidth: 12 } } } };
    if (!doughnut) {
      var valueAxis = { beginAtZero: true, grid: { color: grid }, title: { display: !!spec.yTitle, text: spec.yTitle || "" } };
      var labelAxis = { grid: { display: false } };
      options.indexAxis = spec.horizontal ? "y" : "x";
      options.scales = spec.horizontal ? { x: valueAxis, y: labelAxis } : { x: labelAxis, y: valueAxis };
    } else { options.cutout = "60%"; }

    charts[canvasId] = new window.Chart(canvas, { type: spec.type, data: { labels: spec.labels, datasets: datasets }, options: options });
  }

  function drawAll() {
    document.querySelectorAll("script[data-chart]").forEach(function (el) {
      draw(el.dataset.chart, JSON.parse(el.textContent));
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    if (!document.querySelector("script[data-chart]")) { return; }
    loadLibrary().then(drawAll).catch(function (error) {
      document.querySelectorAll(".chart-box").forEach(function (box) {
        box.innerHTML = '<div class="empty"><strong>Charts unavailable</strong><span>' + window.TB.escapeHtml(error.message) + "</span></div>";
      });
    });
  });
  document.addEventListener("themechange", function () { if (window.Chart) { drawAll(); } });
})();
