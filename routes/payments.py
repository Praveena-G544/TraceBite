"""
routes/payments.py
------------------
Module 10: Payment Management

  GET    /payments               payment history, outstanding invoices, filters
  POST   /api/payments           record a payment (partial payments are fine)
  PUT    /api/payments/<id>      correct a payment
  DELETE /api/payments/<id>      delete a payment

Rules (checked INSIDE the database transaction, so two people cannot overpay together):
  * the amount must be > 0, have at most 2 decimals, and cannot exceed the outstanding balance
  * after every change the invoice status is recalculated (utils/billing.py)

admin and manager may record / change payments. Everyone logged in may view.

Depends on: utils/billing.py, utils/validators.py, utils/audit.py,
            templates/payments.html, templates/_payment_modal.html
"""

from flask import Blueprint, g, render_template, request

import config
from database.db import get_db, transaction
from utils.audit import log_action
from utils.auth import role_required
from utils.billing import invoice_paid, money_text, refresh_invoice_status, sync_invoice_statuses
from utils.helpers import api_error, api_success, get_payload, rows_to_dicts, today_str
from utils.validators import Validator

bp = Blueprint("payments", __name__)
READ_ROLES = ("factory_admin", "accountant", "owner")
WRITE_ROLES = ("factory_admin", "owner")
MAX_AMOUNT = 1_000_000_000


def open_invoices(db):
    """Invoices with money still owed (with the balance), oldest due date first."""
    rows = db.execute(
        """SELECT i.invoice_id, i.invoice_number, i.total_amount, i.due_date, i.status, c.customer_name,
                  COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.invoice_id = i.invoice_id), 0) AS paid
           FROM invoices i JOIN customer_orders o ON o.order_id = i.order_id
           JOIN customers c ON c.customer_id = o.customer_id
           ORDER BY i.due_date, i.invoice_id""").fetchall()
    result = []
    for r in rows:
        balance = round(r["total_amount"] - r["paid"], 2)
        if balance > 0.005:
            item = dict(r)
            item["balance"] = balance
            result.append(item)
    return result


def validate_payment(db, data):
    v = Validator(data)
    invoice_id = v.record_id("invoice_id", "Invoice", db, "invoices", "invoice_id")
    amount = v.number("amount", "Amount", positive=True, max_value=MAX_AMOUNT)
    if amount is not None and round(amount, 2) != amount:
        v.add_error("amount", "Amount can have at most 2 decimal places.")
    values = {
        "invoice_id": invoice_id, "amount": amount,
        "payment_date": v.date("payment_date", "Payment date", not_after=today_str()),
        "payment_method": v.choice("payment_method", "Payment method", config.PAYMENT_METHODS),
        "reference_number": v.text("reference_number", "Reference number", required=False, max_len=100),
        "notes": v.text("notes", "Notes", required=False, max_len=300),
    }
    return v, values


@bp.route("/payments")
@role_required(*READ_ROLES)
def payment_list():
    db = get_db()
    sync_invoice_statuses(db)
    q = request.args.get("q", "").strip()
    method = request.args.get("method", "").strip()
    date_from = request.args.get("from", "").strip()
    date_to = request.args.get("to", "").strip()

    where, params = [], []
    if q:
        like = f"%{q.lower()}%"
        where.append("(LOWER(i.invoice_number) LIKE %s OR LOWER(c.customer_name) LIKE %s OR LOWER(COALESCE(p.reference_number,'')) LIKE %s OR LOWER('PAY-' || LPAD(p.payment_id::text, 4, '0')) LIKE %s)")
        params += [like] * 4
    if method in config.PAYMENT_METHODS:
        where.append("p.payment_method = %s")
        params.append(method)
    if date_from:
        where.append("p.payment_date >= %s")
        params.append(date_from)
    if date_to:
        where.append("p.payment_date <= %s")
        params.append(date_to)

    payments = rows_to_dicts(db.execute(
        f"""SELECT p.*, p.payment_id AS id, i.invoice_number, i.status AS invoice_status, c.customer_name, u.full_name AS recorded_by_name
            FROM payments p JOIN invoices i ON i.invoice_id = p.invoice_id
            JOIN customer_orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id
            LEFT JOIN users u ON u.user_id = p.recorded_by
            {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY p.payment_date DESC, p.payment_id DESC""", params))

    outstanding = open_invoices(db)
    overdue_amount = sum(i["balance"] for i in outstanding if i["status"] == "Overdue")
    received = db.execute("SELECT COALESCE(SUM(amount), 0), COUNT(*) FROM payments").fetchone()
    return render_template(
        "payments.html", payments=payments, outstanding=outstanding,
        pay_invoices=outstanding, filters={"q": q, "method": method, "from": date_from, "to": date_to},
        summary={"received": received[0], "count": received[1], "outstanding": sum(i["balance"] for i in outstanding),
                 "overdue": overdue_amount, "open": len(outstanding)})


@bp.route("/api/payments", methods=["POST"])
@role_required(*WRITE_ROLES)
def create_payment():
    db = get_db()
    v, values = validate_payment(db, get_payload())
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        invoice = tx.execute("SELECT invoice_number, total_amount FROM invoices WHERE invoice_id = %s", (values["invoice_id"],)).fetchone()
        balance = round(invoice["total_amount"] - invoice_paid(tx, values["invoice_id"]), 2)
        if values["amount"] > balance + 0.005:
            return api_error(f"The amount {money_text(values['amount'])} is more than the outstanding balance of "
                             f"{money_text(max(balance, 0))} on {invoice['invoice_number']}.", 409, {"amount": "More than the outstanding balance."})
        cur = tx.execute(
            """INSERT INTO payments (invoice_id, payment_date, amount, payment_method, reference_number, notes, recorded_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (values["invoice_id"], values["payment_date"], values["amount"], values["payment_method"],
             values["reference_number"], values["notes"], g.user["user_id"] if g.get("user") else None))
        status = refresh_invoice_status(tx, values["invoice_id"])
        left = round(balance - values["amount"], 2)
        log_action("CREATE", "payments", cur.lastrowid,
                   f"Payment {money_text(values['amount'])} ({values['payment_method']}) recorded against {invoice['invoice_number']}; "
                   f"balance {money_text(left)}, invoice {status}", db=tx)
    return api_success(f"Payment of {money_text(values['amount'])} recorded. {invoice['invoice_number']} is now {status}"
                       f"{' (balance ' + money_text(left) + ')' if left > 0.005 else ''}.", 201, id=cur.lastrowid, invoice_status=status)


@bp.route("/api/payments/<int:payment_id>", methods=["PUT"])
@role_required(*WRITE_ROLES)
def update_payment(payment_id):
    db = get_db()
    old = db.execute("SELECT * FROM payments WHERE payment_id = %s", (payment_id,)).fetchone()
    if old is None:
        return api_error("That payment does not exist.", 404)
    data = dict(get_payload())
    data["invoice_id"] = old["invoice_id"]                       # a payment cannot be moved to another invoice
    v, values = validate_payment(db, data)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        invoice = tx.execute("SELECT invoice_number, total_amount FROM invoices WHERE invoice_id = %s", (old["invoice_id"],)).fetchone()
        balance_without_this = round(invoice["total_amount"] - (invoice_paid(tx, old["invoice_id"]) - old["amount"]), 2)
        if values["amount"] > balance_without_this + 0.005:
            return api_error(f"The amount {money_text(values['amount'])} is more than the balance of "
                             f"{money_text(balance_without_this)} available on {invoice['invoice_number']}.", 409, {"amount": "More than the balance."})
        tx.execute(
            """UPDATE payments SET payment_date = %s, amount = %s, payment_method = %s, reference_number = %s, notes = %s
               WHERE payment_id = %s""",
            (values["payment_date"], values["amount"], values["payment_method"], values["reference_number"], values["notes"], payment_id))
        status = refresh_invoice_status(tx, old["invoice_id"])
        log_action("UPDATE", "payments", payment_id,
                   f"Payment on {invoice['invoice_number']} corrected from {money_text(old['amount'])} to {money_text(values['amount'])}; invoice {status}", db=tx)
    return api_success("Payment was saved.", id=payment_id, invoice_status=status)


@bp.route("/api/payments/<int:payment_id>", methods=["DELETE"])
@role_required(*WRITE_ROLES)
def delete_payment(payment_id):
    db = get_db()
    old = db.execute(
        "SELECT p.*, i.invoice_number FROM payments p JOIN invoices i ON i.invoice_id = p.invoice_id WHERE p.payment_id = %s",
        (payment_id,)).fetchone()
    if old is None:
        return api_error("That payment does not exist.", 404)
    with transaction() as tx:
        tx.execute("DELETE FROM payments WHERE payment_id = %s", (payment_id,))
        status = refresh_invoice_status(tx, old["invoice_id"])
        log_action("DELETE", "payments", payment_id,
                   f"Deleted payment {money_text(old['amount'])} on {old['invoice_number']}; invoice now {status}", db=tx)
    return api_success(f"Payment was deleted. {old['invoice_number']} is now {status}.", invoice_status=status)
