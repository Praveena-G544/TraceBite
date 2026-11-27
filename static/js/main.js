/* =====================================================================
   static/js/main.js  -  small helpers loaded on every page
   Provides (as window.TB): fetchJSON, toast, debounce, escapeHtml
   Handles: theme toggle, mobile sidebar, dropdowns, modals, data-confirm,
            flash messages, "mark alerts as read".
   JavaScript NEVER talks to SQLite - it only calls Flask routes.
   ===================================================================== */
(function () {
  "use strict";
  var TB = (window.TB = {});

  var meta = document.querySelector('meta[name="csrf-token"]');
  TB.csrf = meta ? meta.content : "";

  /* ---------- theme (remembered in localStorage) ---------- */
  function setTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    try { localStorage.setItem("tracebite-theme", theme); } catch (e) {}
    document.dispatchEvent(new CustomEvent("themechange", { detail: theme }));
  }
  TB.theme = function () { return document.documentElement.getAttribute("data-theme") || "light"; };

  /* ---------- helpers ---------- */
  TB.escapeHtml = function (text) {
    var div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  };

  TB.debounce = function (fn, wait) {
    var timer;
    return function () {
      var args = arguments, self = this;
      clearTimeout(timer);
      timer = setTimeout(function () { fn.apply(self, args); }, wait || 250);
    };
  };

  TB.toast = function (message, type) {
    var stack = document.getElementById("toast-stack");
    if (!stack) return;
    var el = document.createElement("div");
    el.className = "toast" + (type === "error" ? " error" : "");
    el.textContent = message;
    stack.appendChild(el);
    setTimeout(function () { el.remove(); }, 4500);
  };

  /* fetch() wrapper: adds the CSRF token, parses JSON, throws readable errors */
  TB.fetchJSON = async function (url, options) {
    options = options || {};
    var headers = Object.assign({
      "X-Requested-With": "fetch",
      "X-CSRF-Token": TB.csrf,
      "Accept": "application/json"
    }, options.headers || {});
    var body = options.body;
    if (body && typeof body !== "string" && !(body instanceof FormData)) {
      body = JSON.stringify(body);
      headers["Content-Type"] = "application/json";
    }
    var controller = (!options.signal && options.timeoutMs && window.AbortController) ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, options.timeoutMs) : null;
    var response;
    try {
      response = await fetch(url, Object.assign({}, options, {
        body: body, headers: headers, credentials: "same-origin",
        signal: options.signal || (controller ? controller.signal : undefined)
      }));
    } finally {
      if (timer) { clearTimeout(timer); }
    }
    var data = null;
    try { data = await response.json(); } catch (e) { /* not JSON */ }
    if (response.status === 401) {
      window.location.href = "/login";
      throw new Error("Please log in again.");
    }
    if (!response.ok || (data && data.success === false)) {
      var error = new Error((data && data.message) || "Request failed (" + response.status + ").");
      error.status = response.status;
      error.errors = (data && data.errors) || {};
      throw error;
    }
    return data;
  };

  /* ---------- modals ---------- */
  TB.openModal = function (id) {
    var el = document.getElementById(id);
    if (el) { el.classList.add("open"); document.body.style.overflow = "hidden"; }
  };
  TB.closeModal = function (id) {
    var el = id ? document.getElementById(id) : document.querySelector(".modal-backdrop.open");
    if (el) { el.classList.remove("open"); document.body.style.overflow = ""; }
  };

  /* ---------- one click handler for all data-* actions ---------- */
  document.addEventListener("click", function (event) {
    var t = event.target;

    // confirm before destructive actions:  <button data-confirm="Delete this?">
    var confirmEl = t.closest("[data-confirm]");
    if (confirmEl && confirmEl.tagName !== "FORM" && !window.confirm(confirmEl.dataset.confirm)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }

    if (t.closest("[data-theme-toggle]")) {
      setTheme(TB.theme() === "dark" ? "light" : "dark");
      return;
    }

    if (t.closest("[data-sidebar-toggle]") || t.id === "sidebar-backdrop") {
      var sidebar = document.getElementById("sidebar");
      var backdrop = document.getElementById("sidebar-backdrop");
      if (sidebar) { sidebar.classList.toggle("open"); }
      if (backdrop) { backdrop.classList.toggle("open", sidebar.classList.contains("open")); }
      return;
    }

    var toggle = t.closest("[data-dropdown-toggle]");
    document.querySelectorAll(".dropdown.open").forEach(function (d) {
      if (!toggle || d.id !== toggle.dataset.dropdownToggle) { d.classList.remove("open"); }
    });
    if (toggle) {
      var menu = document.getElementById(toggle.dataset.dropdownToggle);
      if (menu) { menu.classList.toggle("open"); }
      return;
    }

    var opener = t.closest("[data-modal-open]");
    if (opener) { TB.openModal(opener.dataset.modalOpen); return; }
    if (t.closest("[data-modal-close]") || t.classList.contains("modal-backdrop")) { TB.closeModal(); return; }

    var dismiss = t.closest("[data-dismiss]");
    if (dismiss) { dismiss.parentElement.remove(); return; }

    var action = t.closest("[data-action='mark-alerts-read']");
    if (action) { markAlertsRead(action); }
  });

  // <form data-confirm="Really delete?"> asks before submitting
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form.dataset && form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
      event.preventDefault();
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") { TB.closeModal(); }
  });

  /* ---------- alerts bell ---------- */
  async function markAlertsRead(button) {
    button.disabled = true;
    try {
      await TB.fetchJSON("/api/alerts/mark-read", { method: "POST" });
      var count = document.getElementById("alert-count");
      if (count) { count.remove(); }
      var list = document.querySelector("#alerts-dropdown .dropdown-menu");
      if (list) {
        list.innerHTML = '<div class="dropdown-head"><strong>Alerts</strong></div>' +
          '<div class="empty"><strong>All clear</strong><span>No unread alerts.</span></div>';
      }
      TB.toast("All alerts marked as read.");
    } catch (error) {
      button.disabled = false;
      TB.toast(error.message, "error");
    }
  }

  /* ---------- flash messages fade out after a while ---------- */
  setTimeout(function () {
    document.querySelectorAll(".flash.success").forEach(function (el) { el.remove(); });
  }, 6000);
})();
