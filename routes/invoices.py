"""
routes/invoices.py
------------------
Module 8: Billing and Invoicing

  GET    /invoices               list + filters
  GET    /invoices/<id>          the invoice (print-friendly)
  POST   /api/invoices           generate an invoice from an order
  PUT    /api/invoices/<id>      change the due date
  DELETE /api/invoices/<id>      delete (only while no payment is recorded)

One invoice per order (the database enforces it). Subtotal = sum of the order lines,
tax = subtotal x rate (default rate from Settings, can be overridden per invoice),
total = subtotal + tax. The status (Unpaid / Partially Paid / Paid / Overdue) is
recalculated from the payments by utils/billing.py.

admin and manager may create / change / delete. Everyone logged in may view.

Depends on: utils/billing.py, utils/validators.py, utils/audit.py, utils/helpers.py,
            templates/invoices.html, templates/invoice_detail.html, static/js/invoices.js
"""

from datetime import date, datetime, timedelta

from flask import Blueprint, abort, g, render_template, request

import config
from database.db import get_db, transaction
from utils.audit import log_action
from utils.auth import role_required
from utils.billing import refresh_invoice_status, sync_invoice_statuses
from utils.helpers import api_error, api_success, get_payload, get_setting, next_number, today_str
from utils.validators import Validator
from routes.payments import open_invoices as open_payment_invoices

bp = Blueprint("invoices", __name__)
READ_ROLES = ("factory_admin", "accountant", "owner")
WRITE_ROLES = ("factory_admin", "owner")
NOT_INVOICEABLE = ("Pending", "Cancelled")


def due_days():
    try:
        return max(0, int(get_setting("invoice_due_days", "30")))
    except ValueError:
        return 30


def default_tax_rate():
    try:
        return float(get_setting("tax_rate_percent", "0"))
    except ValueError:
        return 0.0


def invoiceable_orders(db):
    """Orders that may still be invoiced: not Pending/Cancelled and no invoice yet."""
    return db.execute(
        f"""SELECT o.order_id, o.order_number, o.total_amount, o.status, c.customer_name
            FROM customer_orders o JOIN customers c ON c.customer_id = o.customer_id
            WHERE o.status NOT IN ({','.join(['%s'] * len(NOT_INVOICEABLE))})
              AND NOT EXISTS (SELECT 1 FROM invoices i WHERE i.order_id = o.order_id)
            ORDER BY o.order_id DESC""", NOT_INVOICEABLE).fetchall()


# ---------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------
@bp.route("/invoices")
@role_required(*READ_ROLES)
def invoice_list():
    db = get_db()
    sync_invoice_statuses(db)
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    customer = request.args.get("customer", "").strip()
    date_from = request.args.get("from", "").strip()
    date_to = request.args.get("to", "").strip()

    where, params = [], []
    if q:
        like = f"%{q.lower()}%"
        where.append("(LOWER(i.invoice_number) LIKE %s OR LOWER(o.order_number) LIKE %s OR LOWER(c.customer_name) LIKE %s)")
        params += [like] * 3
    if status in config.INVOICE_STATUSES:
        where.append("i.status = %s")
        params.append(status)
    if customer.isdigit():
        where.append("o.customer_id = %s")
        params.append(int(customer))
    if date_from:
        where.append("i.invoice_date >= %s")
        params.append(date_from)
    if date_to:
        where.append("i.invoice_date <= %s")
        params.append(date_to)

    invoices = db.execute(
        f"""SELECT i.*, i.invoice_id AS id, o.order_number, o.order_id, c.customer_name,
                   COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.invoice_id = i.invoice_id), 0) AS paid
            FROM invoices i JOIN customer_orders o ON o.order_id = i.order_id
            JOIN customers c ON c.customer_id = o.customer_id
            {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY i.invoice_date DESC, i.invoice_id DESC""", params).fetchall()

    summary = db.execute(
        """SELECT COUNT(*) AS total, COALESCE(SUM(total_amount), 0) AS billed,
                  COALESCE(SUM(CASE WHEN status = 'Overdue' THEN 1 ELSE 0 END), 0) AS overdue FROM invoices""").fetchone()
    outstanding = db.execute(
        """SELECT COALESCE(SUM(i.total_amount - COALESCE(p.paid, 0)), 0)
           FROM invoices i LEFT JOIN (SELECT invoice_id, SUM(amount) AS paid FROM payments GROUP BY invoice_id) p
                  ON p.invoice_id = i.invoice_id WHERE i.total_amount - COALESCE(p.paid, 0) > 0.005""").fetchone()[0]
    orders_waiting = invoiceable_orders(db)
    return render_template(
        "invoices.html", invoices=invoices, summary=summary, outstanding=outstanding,
        orders=orders_waiting, order_totals={str(o["order_id"]): {"total": o["total_amount"]} for o in orders_waiting},
        default_tax=default_tax_rate(), due_days=due_days(),
        pay_invoices=open_payment_invoices(db),
        customers=db.execute("SELECT customer_id, customer_name FROM customers ORDER BY LOWER(customer_name), customer_name").fetchall(),
        filters={"q": q, "status": status, "customer": customer, "from": date_from, "to": date_to})


@bp.route("/invoices/<int:invoice_id>")
@role_required(*READ_ROLES)
def invoice_detail(invoice_id):
    db = get_db()
    sync_invoice_statuses(db)
    invoice = db.execute(
        """SELECT i.*, i.invoice_id AS id, o.order_number, o.order_id, o.order_date, c.customer_name, c.address,
                  c.contact_number, c.email, c.customer_id
           FROM invoices i JOIN customer_orders o ON o.order_id = i.order_id
           JOIN customers c ON c.customer_id = o.customer_id WHERE i.invoice_id = %s""", (invoice_id,)).fetchone()
    if invoice is None:
        abort(404, "That invoice does not exist.")
    items = db.execute("SELECT * FROM invoice_items WHERE invoice_id = %s ORDER BY invoice_item_id", (invoice_id,)).fetchall()
    payments = db.execute(
        """SELECT p.*, u.full_name FROM payments p LEFT JOIN users u ON u.user_id = p.recorded_by
           WHERE p.invoice_id = %s ORDER BY p.payment_date, p.payment_id""", (invoice_id,)).fetchall()
    paid = round(sum(p["amount"] for p in payments), 2)
    record = dict(invoice)
    record["paid"], record["balance"] = paid, round(invoice["total_amount"] - paid, 2)
    return render_template("invoice_detail.html", inv=record, items=items, payments=payments,
                           pay_invoices=[{"invoice_id": invoice_id, "invoice_number": invoice["invoice_number"],
                                          "customer_name": invoice["customer_name"], "balance": record["balance"]}])


# ---------------------------------------------------------------------
# API
# ---------------------------------------------------------------------
@bp.route("/api/invoices", methods=["POST"])
@role_required(*WRITE_ROLES)
def create_invoice():
    db = get_db()
    v = Validator(get_payload())
    order_id = v.record_id("order_id", "Order", db, "customer_orders", "order_id")
    rate = v.number("tax_rate", "Tax rate (%)", required=False, min_value=0, max_value=100)
    invoice_date = v.date("invoice_date", "Invoice date", required=False)
    invoice_date = invoice_date or today_str()
    due = v.date("due_date", "Due date", required=False, not_before=invoice_date)
    if due is None:
        due = (datetime.strptime(invoice_date, "%Y-%m-%d") + timedelta(days=due_days())).strftime("%Y-%m-%d")
    rate = default_tax_rate() if rate is None else rate
    order = None
    if v.ok:
        order = db.execute("SELECT * FROM customer_orders WHERE order_id = %s", (order_id,)).fetchone()
        if order["status"] in NOT_INVOICEABLE:
            v.add_error("order_id", f"A {order['status'].lower()} order cannot be invoiced. Confirm the order first." if order["status"] == "Pending"
                        else "A cancelled order cannot be invoiced.")
        elif db.execute("SELECT 1 FROM invoices WHERE order_id = %s", (order_id,)).fetchone():
            return api_error(f"{order['order_number']} already has an invoice. Each order can be invoiced only once.", 409)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)

    with transaction() as tx:
        number = next_number("invoice", db=tx)
        subtotal = tx.execute("SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = %s", (order_id,)).fetchone()[0]
        tax = tx.execute("SELECT ROUND((%s::double precision * %s::double precision / 100.0)::numeric, 2)::double precision", (subtotal, rate)).fetchone()[0]
        total = tx.execute("SELECT ROUND((%s::double precision + %s::double precision)::numeric, 2)::double precision", (subtotal, tax)).fetchone()[0]
        cur = tx.execute(
            """INSERT INTO invoices (invoice_number, order_id, invoice_date, due_date, subtotal, tax_rate, tax_amount,
                                     total_amount, status, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Unpaid', %s)""",
            (number, order_id, invoice_date, due, subtotal, rate, tax, total, g.user["user_id"] if g.get("user") else None))
        invoice_id = cur.lastrowid
        tx.execute(
            """INSERT INTO invoice_items (invoice_id, description, quantity, unit_price, line_total)
               SELECT %s, product_name, quantity, unit_price, line_total FROM order_items WHERE order_id = %s ORDER BY item_id""",
            (invoice_id, order_id))
        refresh_invoice_status(tx, invoice_id)
        log_action("CREATE", "invoices", invoice_id,
                   f"Generated {number} for {order['order_number']}: subtotal {subtotal:,.2f} + tax {tax:,.2f} = {total:,.2f}", db=tx)
    return api_success(f"Invoice {number} was generated.", 201, id=invoice_id, redirect=f"/invoices/{invoice_id}")


@bp.route("/api/invoices/<int:invoice_id>", methods=["PUT"])
@role_required(*WRITE_ROLES)
def update_invoice(invoice_id):
    db = get_db()
    invoice = db.execute("SELECT * FROM invoices WHERE invoice_id = %s", (invoice_id,)).fetchone()
    if invoice is None:
        return api_error("That invoice does not exist.", 404)
    v = Validator(get_payload())
    due = v.date("due_date", "Due date", not_before=invoice["invoice_date"])
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        tx.execute("UPDATE invoices SET due_date = %s WHERE invoice_id = %s", (due, invoice_id))
        refresh_invoice_status(tx, invoice_id)
        log_action("UPDATE", "invoices", invoice_id,
                   f"{invoice['invoice_number']} due date changed from {invoice['due_date']} to {due}", db=tx)
    return api_success("Due date was saved.", id=invoice_id)


@bp.route("/api/invoices/<int:invoice_id>", methods=["DELETE"])
@role_required(*WRITE_ROLES)
def delete_invoice(invoice_id):
    db = get_db()
    invoice = db.execute("SELECT invoice_number FROM invoices WHERE invoice_id = %s", (invoice_id,)).fetchone()
    if invoice is None:
        return api_error("That invoice does not exist.", 404)
    payments = db.execute("SELECT COUNT(*) FROM payments WHERE invoice_id = %s", (invoice_id,)).fetchone()[0]
    if payments:
        return api_error(f"{invoice['invoice_number']} cannot be deleted because {payments} payment"
                         f"{'s are' if payments != 1 else ' is'} recorded against it.", 409)
    with transaction() as tx:
        tx.execute("DELETE FROM alerts WHERE related_table = 'invoices' AND related_id = %s", (invoice_id,))
        tx.execute("DELETE FROM invoices WHERE invoice_id = %s", (invoice_id,))
        log_action("DELETE", "invoices", invoice_id, f"Deleted invoice {invoice['invoice_number']}", db=tx)
    return api_success(f"Invoice {invoice['invoice_number']} was deleted. The order can be invoiced again.")
