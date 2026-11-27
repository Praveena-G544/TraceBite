/* static/js/payments.js - choosing an invoice in the payment form suggests its outstanding balance. */
(function () {
  "use strict";
  var modal = document.getElementById("paymentModal");
  if (!modal) { return; }
  var invoice = modal.querySelector('[name="invoice_id"]');
  var amount = modal.querySelector('[name="amount"]');
  invoice.addEventListener("change", function () {
    var option = invoice.selectedOptions[0];
    if (option && option.dataset.balance) { amount.value = option.dataset.balance; amount.max = option.dataset.balance; }
  });
  modal.addEventListener("crud:open", function (event) {
    var option = invoice.selectedOptions[0];
    amount.max = (!event.detail.record && option && option.dataset.balance) ? option.dataset.balance : "";
  });
})();
