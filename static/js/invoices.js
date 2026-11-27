/* =====================================================================
   static/js/invoices.js  -  "Generate invoice" form
   Picks an order, shows subtotal / tax / total as you type, and suggests the due date
   (invoice date + the "invoice due days" from Settings). Flask recalculates everything.
   ===================================================================== */
(function () {
  "use strict";
  var modal = document.getElementById("invoiceModal");
  if (!modal) { return; }
  var data = JSON.parse(document.getElementById("invoice-orders-data").textContent);
  var orderSel = modal.querySelector('[name="order_id"]');
  var rate = modal.querySelector('[name="tax_rate"]');
  var invDate = modal.querySelector('[name="invoice_date"]');
  var due = modal.querySelector('[name="due_date"]');
  var dueDays = parseInt(modal.dataset.dueDays, 10) || 30;
  var preview = document.getElementById("invoice-preview");

  function money(n) { return "Rs. " + n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }

  function addDays(text, days) {
    var d = new Date(text + "T00:00:00");
    d.setDate(d.getDate() + days);
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function update() {
    var order = data[orderSel.value];
    if (!order) { preview.textContent = "Select an order to see the amounts."; return; }
    var r = parseFloat(rate.value) || 0;
    var tax = Math.round(order.total * r) / 100;
    preview.innerHTML = "Subtotal <strong>" + money(order.total) + "</strong> + tax <strong>" + money(tax) +
                        "</strong> = total <strong>" + money(order.total + tax) + "</strong>";
  }

  function suggestDue() { if (invDate.value) { due.value = addDays(invDate.value, dueDays); } }

  orderSel.addEventListener("change", update);
  rate.addEventListener("input", update);
  invDate.addEventListener("change", suggestDue);
  modal.addEventListener("crud:open", function () { suggestDue(); update(); });
})();
