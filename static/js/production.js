/* =====================================================================
   static/js/production.js  -  Production pages
   1. "New batch" form: picking an order fills the product-line list
   2. "Raw materials used" editor: rows of material + quantity
      Saving sends the full list; Flask compares it with what is stored and
      changes inventory by the DIFFERENCE only (never deducts twice).
   ===================================================================== */
(function () {
  "use strict";
  var TB = window.TB;

  /* ---------- 1. new batch: order -> product lines ---------- */
  var batchModal = document.getElementById("batchModal");
  if (batchModal) {
    var dataEl = document.getElementById("order-items-data");
    var itemsByOrder = dataEl ? JSON.parse(dataEl.textContent) : {};
    var orderSel = batchModal.querySelector('[name="order_id"]');
    var itemSel = batchModal.querySelector('[name="order_item_id"]');
    var qtyInput = batchModal.querySelector('[name="planned_quantity"]');

    var fillItems = function (keepValue) {
      var lines = itemsByOrder[orderSel.value] || [];
      itemSel.innerHTML = '<option value="">' + (orderSel.value ? "Select product line…" : "Select an order first…") + "</option>";
      lines.forEach(function (line) {
        var option = document.createElement("option");
        option.value = line.item_id;
        option.textContent = line.label + (line.remaining < line.quantity ? " (" + line.remaining + " still to plan)" : "");
        itemSel.appendChild(option);
      });
      if (keepValue) { itemSel.value = keepValue; }
      if (lines.length === 1 && !keepValue) { itemSel.value = lines[0].item_id; itemSel.dispatchEvent(new Event("change")); }
    };
    orderSel.addEventListener("change", function () { fillItems(null); qtyInput.value = ""; });
    itemSel.addEventListener("change", function () {
      var lines = itemsByOrder[orderSel.value] || [];
      var line = lines.filter(function (l) { return String(l.item_id) === itemSel.value; })[0];
      if (line) { qtyInput.value = line.remaining > 0 ? line.remaining : line.quantity; }
    });
    batchModal.addEventListener("crud:open", function () { fillItems(null); });
  }

  /* ---------- 2. raw materials editor ---------- */
  var matModal = document.getElementById("materialsModal");
  if (matModal) {
    var form = matModal.querySelector("form");
    var rowsBox = document.getElementById("material-rows");
    var stock = JSON.parse(document.getElementById("stock-options-data").textContent);
    var usedHere = {};

    var optionsHtml = function () {
      return '<option value="">Select material…</option>' + stock.map(function (m) {
        var available = m.quantity + (usedHere[m.material_id] || 0);
        return '<option value="' + m.material_id + '">' + TB.escapeHtml(m.material_name) +
               " (" + available + " " + TB.escapeHtml(m.unit) + " available)</option>";
      }).join("");
    };

    var addRow = function (row) {
      var el = document.createElement("div");
      el.className = "item-row materials";
      el.innerHTML =
        '<div class="form-group"><select name="material_id" aria-label="Material">' + optionsHtml() + "</select></div>" +
        '<div class="form-group"><input name="quantity_used" type="number" step="any" min="0" placeholder="Quantity used" aria-label="Quantity used"></div>' +
        '<button class="btn btn-outline btn-icon btn-sm danger" type="button" data-remove-material title="Remove" aria-label="Remove">&times;</button>';
      rowsBox.appendChild(el);
      if (row) {
        el.querySelector("select").value = row.material_id;
        el.querySelector("input").value = row.quantity_used;
      }
    };

    document.addEventListener("click", function (event) {
      var opener = event.target.closest("[data-materials-open]");
      if (opener) {
        var record = JSON.parse(opener.dataset.record);
        usedHere = {};
        record.rows.forEach(function (r) { usedHere[r.material_id] = r.quantity_used; });
        form.dataset.url = "/api/production/" + record.id + "/materials";
        rowsBox.innerHTML = "";
        (record.rows.length ? record.rows : [null]).forEach(addRow);
        form.querySelector(".form-error").hidden = true;
        TB.openModal("materialsModal");
        return;
      }
      if (event.target.closest("[data-add-material]")) { addRow(null); return; }
      var remove = event.target.closest("[data-remove-material]");
      if (remove) { remove.closest(".item-row").remove(); }
    });

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      var materials = [];
      rowsBox.querySelectorAll(".item-row").forEach(function (row) {
        var id = row.querySelector("select").value;
        var qty = row.querySelector("input").value;
        if (id || qty) { materials.push({ material_id: id, quantity_used: qty }); }
      });
      var errBox = form.querySelector(".form-error");
      errBox.hidden = true;
      var submit = form.querySelector("[type=submit]");
      submit.disabled = true;
      try {
        var result = await TB.fetchJSON(form.dataset.url, { method: "PUT", body: { materials: materials } });
        TB.closeModal();
        TB.toast(result.message);
        await TB.refreshRegion();
      } catch (error) {
        errBox.textContent = error.message;
        errBox.hidden = false;
      } finally { submit.disabled = false; }
    });
  }
})();
