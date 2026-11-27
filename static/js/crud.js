/* =====================================================================
   static/js/crud.js  -  reusable add / edit / delete / filter behaviour
   Used by every module page (customers, suppliers, inventory, ...).

   HTML conventions (see templates/customers.html for a full example):

   <div id="data-region"> ... table ... </div>     <- replaced after every change

   Open a form:   <button data-crud-open data-modal="myModal" data-record='{"id":3,...}'>
                  (no data-record = "create" mode, with data-record = "edit"/action mode)
   Form:          <form data-crud-form data-create-url="/api/x" data-update-url="/api/x/{id}">
                    <input type="hidden" name="id"> ...fields named like the JSON keys...
                    <div class="form-error flash danger" hidden></div>
   Defaults:      <button data-crud-open data-modal="m" data-defaults='{"batch_id":3}'>  (create mode, pre-filled)
   Delete:        <button data-crud-delete data-url="/api/x/3" data-confirm="Delete it?">
   One-click:     <button data-crud-post data-url="/api/x/3/approve" data-body='{"status":"Confirmed"}' data-confirm="Sure?">
   Live filter:   <form data-live-filter> ...inputs... </form>   (updates the table as you type)

   Flow: form -> fetch() to Flask -> Flask validates + writes SQLite -> JSON reply
         -> toast message -> the data region is re-fetched from the server.
   ===================================================================== */
(function () {
  "use strict";
  var TB = window.TB;

  /* ---------- refresh the table region (and the alerts bell) from the server ---------- */
  TB.refreshRegion = async function (url) {
    var response = await fetch(url || window.location.href, {
      headers: { "X-Requested-With": "fetch" }, credentials: "same-origin"
    });
    if (response.status === 401) { window.location.href = "/login"; return; }
    var doc = new DOMParser().parseFromString(await response.text(), "text/html");
    ["#data-region", "#alerts-dropdown"].forEach(function (selector) {
      var fresh = doc.querySelector(selector);
      var current = document.querySelector(selector);
      if (fresh && current) {
        var wasOpen = current.classList.contains("open");
        current.innerHTML = fresh.innerHTML;
        if (wasOpen) { current.classList.add("open"); }
      }
    });
  };

  /* ---------- helpers ---------- */
  function todayText() {
    var d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function clearErrors(form) {
    form.querySelectorAll(".is-invalid").forEach(function (el) { el.classList.remove("is-invalid"); });
    form.querySelectorAll(".field-error").forEach(function (el) { el.remove(); });
    var box = form.querySelector(".form-error");
    if (box) { box.hidden = true; box.textContent = ""; }
  }

  function showErrors(form, error) {
    var box = form.querySelector(".form-error");
    if (box) { box.textContent = error.message; box.hidden = false; }
    Object.keys(error.errors || {}).forEach(function (name) {
      var input = form.elements[name];
      if (!input) { return; }
      input.classList.add("is-invalid");
      var note = document.createElement("div");
      note.className = "field-error";
      note.textContent = error.errors[name];
      input.parentElement.appendChild(note);
    });
  }

  function fillForm(form, record) {
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!el.name) { return; }
      var value = record && record[el.name] != null ? record[el.name] : "";
      if (el.type === "checkbox") { el.checked = !!value; } else { el.value = value; }
      if (!el.value && el.dataset.default) {                 // data-default="today" or a fixed value such as "5"
        el.value = el.dataset.default === "today" ? todayText() : el.dataset.default;
      }
    });
    form.querySelectorAll("[data-fill]").forEach(function (el) {
      var value = record ? record[el.dataset.fill] : "";
      el.textContent = value == null ? "" : value;
    });
  }

  /* ---------- open a modal in create / edit / action mode ---------- */
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-crud-open]");
    if (!button) { return; }
    var modal = document.getElementById(button.dataset.modal);
    var form = modal && modal.querySelector("form[data-crud-form]");
    if (!form) { return; }

    var record = button.dataset.record ? JSON.parse(button.dataset.record) : null;
    var defaults = button.dataset.defaults ? JSON.parse(button.dataset.defaults) : null;
    clearErrors(form);
    fillForm(form, record || defaults);

    var editing = !!record;
    modal.querySelectorAll("[data-create-only]").forEach(function (el) { el.hidden = editing; });
    modal.querySelectorAll("[data-edit-only]").forEach(function (el) { el.hidden = !editing; });
    var title = modal.querySelector(".modal-title");
    if (title && title.dataset.titleCreate) {
      title.textContent = editing ? title.dataset.titleEdit : title.dataset.titleCreate;
    }
    TB.openModal(modal.id);
    modal.dispatchEvent(new CustomEvent("crud:open", { bubbles: true, detail: { record: record, defaults: defaults } }));
    var first = form.querySelector("input:not([type=hidden]):not([disabled]), select, textarea");
    if (first) { setTimeout(function () { first.focus(); }, 60); }
  });

  /* ---------- submit a form with fetch() ---------- */
  document.addEventListener("submit", async function (event) {
    var form = event.target.closest("form[data-crud-form]");
    if (!form) { return; }
    event.preventDefault();
    clearErrors(form);

    var data = {};
    new FormData(form).forEach(function (value, key) { data[key] = value; });
    var id = data.id;
    delete data.id;

    var url, method;
    if (id && form.dataset.updateUrl) {
      url = form.dataset.updateUrl.replace("{id}", id);
      method = "PUT";
    } else {
      url = form.dataset.createUrl.replace("{id}", id || "");
      method = "POST";
    }

    var submit = form.querySelector("[type=submit]");
    submit.disabled = true;
    try {
      var result = await TB.fetchJSON(url, { method: method, body: data });
      TB.closeModal();
      TB.toast(result.message);
      if (result.redirect) { window.location.href = result.redirect; return; }
      await TB.refreshRegion();
    } catch (error) {
      showErrors(form, error);
    } finally {
      submit.disabled = false;
    }
  });

  /* ---------- delete (the confirm question is handled by main.js: data-confirm) ---------- */
  document.addEventListener("click", async function (event) {
    var button = event.target.closest("[data-crud-delete]");
    if (!button) { return; }
    button.disabled = true;
    try {
      var result = await TB.fetchJSON(button.dataset.url, { method: "DELETE" });
      TB.toast(result.message);
      if (button.dataset.redirect) { window.location.href = button.dataset.redirect; return; }
      await TB.refreshRegion();
    } catch (error) {
      TB.toast(error.message, "error");
      button.disabled = false;
    }
  });

  /* ---------- one-click POST actions (approve, change status, ...) ---------- */
  document.addEventListener("click", async function (event) {
    var button = event.target.closest("[data-crud-post]");
    if (!button) { return; }
    button.disabled = true;
    try {
      var body = button.dataset.body ? JSON.parse(button.dataset.body) : {};
      var result = await TB.fetchJSON(button.dataset.url, { method: "POST", body: body });
      TB.toast(result.message);
      if (result.redirect) { window.location.href = result.redirect; return; }
      await TB.refreshRegion();
    } catch (error) {
      TB.toast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  /* ---------- live search / filters ---------- */
  function runFilter(form) {
    var params = new URLSearchParams(new FormData(form));
    Array.from(params.keys()).forEach(function (key) { if (!params.get(key)) { params.delete(key); } });
    var url = (form.getAttribute("action") || window.location.pathname) + (params.toString() ? "?" + params : "");
    window.history.replaceState(null, "", url);
    TB.refreshRegion(url);
  }

  document.querySelectorAll("form[data-live-filter]").forEach(function (form) {
    var debounced = TB.debounce(function () { runFilter(form); }, 250);
    form.addEventListener("input", function (event) { if (event.target.type === "search" || event.target.type === "text") { debounced(); } });
    form.addEventListener("change", function (event) { if (event.target.tagName === "SELECT") { runFilter(form); } });
    form.addEventListener("submit", function (event) { event.preventDefault(); runFilter(form); });
  });
})();
