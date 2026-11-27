/* =====================================================================
   static/js/dispatch.js  -  "New dispatch" form: picking a batch suggests the quantity
   that is still available (Flask checks the limits again before saving).
   ===================================================================== */
(function () {
  "use strict";
  var modal = document.getElementById("dispatchModal");
  if (!modal) { return; }
  var limits = JSON.parse(document.getElementById("batch-limits-data").textContent);
  var batchSel = modal.querySelector('[name="batch_id"]');
  var qty = modal.querySelector('[name="quantity"]');
  var hint = document.getElementById("dispatch-hint");

  batchSel.addEventListener("change", function () {
    var max = limits[batchSel.value];
    if (max) {
      qty.value = max;
      qty.max = max;
      hint.textContent = "Up to " + max + " can be dispatched from this batch.";
    } else {
      qty.value = "";
      qty.removeAttribute("max");
      hint.textContent = "";
    }
  });
  modal.addEventListener("crud:open", function () { hint.textContent = ""; qty.removeAttribute("max"); });
})();
