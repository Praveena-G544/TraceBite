/* =====================================================================
   static/js/orders.js  -  the "new / edit order" form with several product lines
   Flow: form -> TB.fetchJSON() -> POST/PUT /api/orders -> Flask validates and
   writes order + items in ONE database transaction -> page refresh.
   ===================================================================== */
(function () {
  "use strict";
  var modal = document.getElementById("orderModal");
  if (!modal) { return; }
  var TB = window.TB;
  var form = modal.querySelector("form");
  var box = document.getElementById("order-items");
  var totalEl = document.getElementById("order-total");
  var catalogEl = document.getElementById("product-catalog");
  var catalog = catalogEl ? JSON.parse(catalogEl.textContent) : {};

  function money(value) {
    return "Rs. " + value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function addRow(item) {
    item = item || {};
    var row = document.createElement("div");
    row.className = "item-row";
    row.innerHTML =
      '<div class="form-group"><input name="product_name" list="productList" placeholder="Product" maxlength="120" required aria-label="Product"></div>' +
      '<div class="form-group"><input name="quantity" type="number" step="any" min="0" placeholder="Quantity" required aria-label="Quantity"></div>' +
      '<div class="form-group"><input name="unit" placeholder="packs" maxlength="20" aria-label="Unit"></div>' +
      '<div class="form-group"><input name="unit_price" type="number" step="any" min="0" placeholder="Unit price" required aria-label="Unit price"></div>' +
      '<div class="line-total" data-line-total>Rs. 0.00</div>' +
      '<button class="btn btn-outline btn-icon btn-sm danger" type="button" data-remove-item title="Remove this product" aria-label="Remove">&times;</button>';
    box.appendChild(row);
    ["product_name", "quantity", "unit", "unit_price"].forEach(function (name) {
      if (item[name] != null) { row.querySelector('[name="' + name + '"]').value = item[name]; }
    });
    recalc();
    return row;
  }

  function recalc() {
    var total = 0;
    box.querySelectorAll(".item-row").forEach(function (row) {
      var qty = parseFloat(row.querySelector('[name="quantity"]').value) || 0;
      var price = parseFloat(row.querySelector('[name="unit_price"]').value) || 0;
      var line = Math.round(qty * price * 100) / 100;
      row.querySelector("[data-line-total]").textContent = money(line);
      total += line;
    });
    totalEl.textContent = money(total);
  }

  function clearErrors() {
    form.querySelectorAll(".is-invalid").forEach(function (el) { el.classList.remove("is-invalid"); });
    form.querySelectorAll(".field-error").forEach(function (el) { el.remove(); });
    var err = form.querySelector(".form-error");
    err.hidden = true; err.textContent = "";
  }

  var DRAFT_KEY = "tracebite-order-draft";

  function readDraft() {
    try { return JSON.parse(localStorage.getItem(DRAFT_KEY) || "null"); } catch (e) { return null; }
  }
  function writeDraft(payload) {
    try { localStorage.setItem(DRAFT_KEY, JSON.stringify(payload)); } catch (e) {}
    syncDraftBanner();
  }
  function clearDraft() {
    try { localStorage.removeItem(DRAFT_KEY); } catch (e) {}
    syncDraftBanner();
  }

  function currentPayload() {
    var payload = {
      customer_id: form.elements.customer_id.value,
      order_date: form.elements.order_date.value,
      required_delivery_date: form.elements.required_delivery_date.value,
      notes: form.elements.notes.value
    };
    if (!modal.querySelector("[data-items-section]").hidden) {
      payload.items = Array.prototype.map.call(box.querySelectorAll(".item-row"), function (row) {
        return {
          product_name: row.querySelector('[name="product_name"]').value,
          quantity: row.querySelector('[name="quantity"]').value,
          unit: row.querySelector('[name="unit"]').value,
          unit_price: row.querySelector('[name="unit_price"]').value
        };
      });
    }
    return payload;
  }

  function syncDraftBanner() {
    var banner = document.getElementById("offline-draft-banner");
    if (!banner) return;
    var draft = readDraft();
    var hasContent = draft && (draft.customer_id || (draft.items && draft.items.some(function (i) { return i.product_name || i.quantity; })));
    banner.hidden = !hasContent;
  }

  function openOrder(record) {
    clearErrors();
    box.innerHTML = "";
    var editing = !!record;
    var draft = !editing ? readDraft() : null;
    form.elements.id.value = editing ? record.id : "";
    form.elements.customer_id.value = editing ? record.customer_id : ((draft && draft.customer_id) || "");
    form.elements.order_date.value = editing ? record.order_date : ((draft && draft.order_date) || new Date().toISOString().slice(0, 10));
    form.elements.required_delivery_date.value = editing ? record.required_delivery_date : ((draft && draft.required_delivery_date) || "");
    form.elements.notes.value = editing ? (record.notes || "") : ((draft && draft.notes) || "");
    var full = !editing || record.full_editable;
    form.elements.customer_id.disabled = !full;
    form.elements.order_date.disabled = !full;
    var itemsEditable = !editing || record.items_editable;
    modal.querySelector("[data-items-section]").hidden = !itemsEditable;
    modal.querySelector("[data-items-note]").hidden = itemsEditable;
    modal.querySelector(".modal-title").textContent = editing ? "Edit order " + record.order_number : "New customer order";
    if (itemsEditable) {
      if (editing && record.items.length) {
        record.items.forEach(function (i) { addRow(i); });
      } else if (!editing && draft && draft.items && draft.items.length) {
        draft.items.forEach(function (i) { addRow(i); });
      } else { addRow(); }
    }
    TB.openModal("orderModal");
  }

  document.addEventListener("click", function (event) {
    var opener = event.target.closest("[data-order-open]");
    if (opener) { openOrder(opener.dataset.record ? JSON.parse(opener.dataset.record) : null); return; }
    if (event.target.closest("[data-discard-draft]")) { clearDraft(); TB.toast("Saved draft discarded."); return; }
    if (event.target.closest("[data-add-item]")) { addRow(); if (!form.elements.id.value) { writeDraft(currentPayload()); } return; }
    var remove = event.target.closest("[data-remove-item]");
    if (remove) {
      if (box.querySelectorAll(".item-row").length > 1) {
        remove.closest(".item-row").remove();
        recalc();
        if (!form.elements.id.value) { writeDraft(currentPayload()); }
      }
    }
  });

  function saveDraftIfNew() {
    if (!form.elements.id.value) { writeDraft(currentPayload()); }
  }
  form.addEventListener("input", saveDraftIfNew);
  form.addEventListener("change", saveDraftIfNew);

  box.addEventListener("input", function (event) {
    var row = event.target.closest(".item-row");
    if (event.target.name === "product_name" && row && catalog[event.target.value]) {
      var known = catalog[event.target.value];
      if (!row.querySelector('[name="unit"]').value) { row.querySelector('[name="unit"]').value = known.unit; }
      if (!row.querySelector('[name="unit_price"]').value) { row.querySelector('[name="unit_price"]').value = known.price; }
    }
    recalc();
    saveDraftIfNew();
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    clearErrors();
    var payload = currentPayload();
    var id = form.elements.id.value;
    var submit = form.querySelector("[type=submit]");
    submit.disabled = true;
    try {
      var result = await TB.fetchJSON(id ? "/api/orders/" + id : "/api/orders", {
        method: id ? "PUT" : "POST", body: payload, timeoutMs: 15000
      });
      if (!id) { clearDraft(); }
      TB.closeModal();
      TB.toast(result.message);
      if (!id && result.redirect) { window.location.href = result.redirect; return; }
      await TB.refreshRegion();
    } catch (error) {
      var errBox = form.querySelector(".form-error");
      if (!error.status && !id) {
        writeDraft(payload);
        errBox.textContent = "Weak or offline network: your order draft is saved on this device. Tap Save order again once connected.";
      } else {
        errBox.textContent = error.message;
      }
      errBox.hidden = false;
      Object.keys(error.errors || {}).forEach(function (key) {
        var input = null;
        var m = key.match(/^items\.(\d+)\.(\w+)$/);
        if (m) {
          var row = box.querySelectorAll(".item-row")[parseInt(m[1], 10)];
          input = row && row.querySelector('[name="' + m[2] + '"]');
        } else { input = form.elements[key]; }
        if (input && input.classList) { input.classList.add("is-invalid"); }
      });
    } finally { submit.disabled = false; }
  });

  syncDraftBanner();
  if (new URLSearchParams(window.location.search).get("new") === "1") {
    openOrder(null);
  }
})();
