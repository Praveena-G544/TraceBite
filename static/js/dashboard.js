/* =====================================================================
   static/js/dashboard.js  -  draws the Dashboard charts
   Flow: browser -> GET /api/dashboard-data (Flask) -> SQLite -> JSON -> Chart.js
   Needs Chart.js (loaded from the CDN in dashboard.html; falls back to
   static/js/vendor/chart.umd.min.js if you saved a copy there).
   ===================================================================== */
(function () {
  "use strict";

  var charts = {};
  var lastData = null;

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  var STATUS_COLOURS = {
    "Pending": "--c-butter", "Confirmed": "--c-sage", "In Production": "--c-petrol",
    "Completed": "--c-forest", "Dispatched": "--c-teal", "Delivered": "--c-pistachio",
    "Cancelled": "--c-rose"
  };

  function loadChartLibrary() {
    return new Promise(function (resolve, reject) {
      if (window.Chart) { return resolve(); }
      var script = document.createElement("script");
      script.src = "/static/js/vendor/chart.umd.min.js";
      script.onload = resolve;
      script.onerror = function () { reject(new Error("Chart.js could not be loaded.")); };
      document.head.appendChild(script);
    });
  }

  function showEmpty(canvasId, isEmpty) {
    var canvas = document.getElementById(canvasId);
    var empty = document.getElementById(canvasId + "-empty");
    if (canvas) { canvas.parentElement.hidden = isEmpty; }
    if (empty) { empty.hidden = !isEmpty; }
  }

  function destroy(key) {
    if (charts[key]) { charts[key].destroy(); delete charts[key]; }
  }

  function render(data) {
    var text = cssVar("--muted");
    var grid = cssVar("--border");
    window.Chart.defaults.color = text;
    window.Chart.defaults.font.family = '"Segoe UI", system-ui, sans-serif';

    var orderCanvas = document.getElementById("orderStatusChart");
    if (orderCanvas && data.order_status) {
      destroy("orders");
      var statusTotal = data.order_status.values.reduce(function (a, b) { return a + b; }, 0);
      showEmpty("orderStatusChart", statusTotal === 0);
      if (statusTotal > 0) {
        charts.orders = new window.Chart(orderCanvas, {
          type: "doughnut",
          data: {
            labels: data.order_status.labels,
            datasets: [{
              data: data.order_status.values,
              backgroundColor: data.order_status.labels.map(function (l) { return cssVar(STATUS_COLOURS[l] || "--c-sage"); }),
              borderColor: cssVar("--surface"), borderWidth: 3
            }]
          },
          options: { maintainAspectRatio: false, cutout: "62%", plugins: { legend: { position: "right", labels: { boxWidth: 12, padding: 14 } } } }
        });
      }
    }

    var prodCanvas = document.getElementById("productionChart");
    if (prodCanvas && data.production) {
      destroy("production");
      showEmpty("productionChart", data.production.labels.length === 0);
      if (data.production.labels.length > 0) {
        charts.production = new window.Chart(prodCanvas, {
          type: "bar",
          data: {
            labels: data.production.labels,
            datasets: [
              { label: "Planned", data: data.production.planned, backgroundColor: cssVar("--c-sage"), borderRadius: 5 },
              { label: "Produced", data: data.production.actual, backgroundColor: cssVar("--c-forest"), borderRadius: 5 }
            ]
          },
          options: {
            maintainAspectRatio: false,
            plugins: { legend: { position: "top", align: "end", labels: { boxWidth: 12 } } },
            scales: {
              x: { grid: { display: false } },
              y: { beginAtZero: true, grid: { color: grid }, title: { display: true, text: "Packs" } }
            }
          }
        });
      }
    }

    var moneyCanvas = document.getElementById("moneyChart");
    if (moneyCanvas && data.money) {
      destroy("money");
      showEmpty("moneyChart", data.money.labels.length === 0);
      if (data.money.labels.length > 0) {
        charts.money = new window.Chart(moneyCanvas, {
          type: "bar",
          data: {
            labels: data.money.labels,
            datasets: [
              { label: "Invoiced", data: data.money.invoiced, backgroundColor: cssVar("--c-petrol"), borderRadius: 5 },
              { label: "Collected", data: data.money.collected, backgroundColor: cssVar("--c-forest"), borderRadius: 5 }
            ]
          },
          options: {
            maintainAspectRatio: false,
            plugins: { legend: { position: "top", align: "end", labels: { boxWidth: 12 } } },
            scales: {
              x: { grid: { display: false } },
              y: { beginAtZero: true, grid: { color: grid } }
            }
          }
        });
      }
    }
  }

  async function load() {
    if (!document.querySelector(".chart-box canvas")) { return; }
    try {
      await loadChartLibrary();
      var response = await window.TB.fetchJSON("/api/dashboard-data");
      lastData = response.data;
      render(lastData);
    } catch (error) {
      document.querySelectorAll(".chart-box").forEach(function (box) {
        box.innerHTML = '<div class="empty"><strong>Charts unavailable</strong><span>' +
          window.TB.escapeHtml(error.message) + "</span></div>";
      });
    }
  }

  document.addEventListener("themechange", function () { if (lastData && window.Chart) { render(lastData); } });
  document.addEventListener("DOMContentLoaded", function () {
    load();
    var refresh = document.getElementById("refresh-dashboard");
    if (refresh) { refresh.addEventListener("click", function () { window.location.reload(); }); }
  });
})();
