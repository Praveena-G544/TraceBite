"""
utils/billing.py
----------------
Invoice / payment rules shared by Invoices, Payments and the Dashboard.

  invoice_balance()          total - payments received
  compute_status()           Unpaid / Partially Paid / Paid / Overdue from the numbers
  refresh_invoice_status()   recalculate ONE invoice after a payment change
  sync_invoice_statuses()    recalculate ALL invoices (dates move on by themselves,
                             so unpaid invoices become Overdue without anyone touching them)

Status rule:  nothing left to pay -> Paid;  else past the due date -> Overdue;
              else some money received -> Partially Paid;  else Unpaid.

Depends on: utils/audit.py, utils/helpers.py
"""

from datetime import datetime

from utils.audit import log_action
from utils.helpers import fmt_qty, today_str


def money_text(value):
    return f"{value:,.2f}"


def invoice_paid(db, invoice_id):
    return db.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE invoice_id = %s", (invoice_id,)).fetchone()[0]


def invoice_balance(db, invoice_id):
    total = db.execute("SELECT total_amount FROM invoices WHERE invoice_id = %s", (invoice_id,)).fetchone()[0]
    return round(total - invoice_paid(db, invoice_id), 2)


def compute_status(total, paid, due_date, today=None):
    balance = round(total - paid, 2)
    if balance <= 0.005:
        return "Paid"
    if due_date < (today or today_str()):
        return "Overdue"
    return "Partially Paid" if paid > 0 else "Unpaid"


def _apply_status(db, invoice, paid, new_status):
    """Write a status change and keep the OVERDUE_INVOICE alert in step."""
    db.execute("UPDATE invoices SET status = %s WHERE invoice_id = %s", (new_status, invoice["invoice_id"]))
    if new_status == "Overdue":
        exists = db.execute(
            """SELECT 1 FROM alerts WHERE alert_type = 'OVERDUE_INVOICE' AND related_table = 'invoices'
               AND related_id = %s AND is_read = 0""", (invoice["invoice_id"],)).fetchone()
        if not exists:
            db.execute(
                """INSERT INTO alerts (alert_type, severity, message, related_table, related_id, created_at)
                   VALUES ('OVERDUE_INVOICE', 'Warning', %s, 'invoices', %s, %s)""",
                (f"{invoice['invoice_number']} is overdue. Outstanding balance: {money_text(invoice['total_amount'] - paid)}.",
                 invoice["invoice_id"], datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    elif new_status == "Paid":
        db.execute(
            """UPDATE alerts SET is_read = 1 WHERE alert_type = 'OVERDUE_INVOICE' AND related_table = 'invoices'
               AND related_id = %s AND is_read = 0""", (invoice["invoice_id"],))


def refresh_invoice_status(db, invoice_id):
    """Recalculate one invoice. Returns its status."""
    invoice = db.execute("SELECT * FROM invoices WHERE invoice_id = %s", (invoice_id,)).fetchone()
    if invoice is None:
        return None
    paid = invoice_paid(db, invoice_id)
    status = compute_status(invoice["total_amount"], paid, invoice["due_date"])
    if status != invoice["status"]:
        _apply_status(db, invoice, paid, status)
        log_action("STATUS_CHANGE", "invoices", invoice_id,
                   f"{invoice['invoice_number']} changed from {invoice['status']} to {status}", db=db)
    return status


def sync_invoice_statuses(db):
    """Recalculate every invoice (cheap). Called when invoice/payment/dashboard pages open."""
    rows = db.execute(
        """SELECT i.*, COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.invoice_id = i.invoice_id), 0) AS paid
           FROM invoices i""").fetchall()
    today = today_str()
    for row in rows:
        status = compute_status(row["total_amount"], row["paid"], row["due_date"], today)
        if status != row["status"]:
            _apply_status(db, row, row["paid"], status)
            log_action("STATUS_CHANGE", "invoices", row["invoice_id"],
                       f"{row['invoice_number']} changed from {row['status']} to {status} (date check)", db=db, system=True)
