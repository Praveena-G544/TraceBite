"""
routes/customers.py
-------------------
Module 2: Customer Management

  GET    /customers            list + search (?q=...)
  GET    /customers/<id>       customer details + order history
  POST   /api/customers        add
  PUT    /api/customers/<id>   edit
  DELETE /api/customers/<id>   delete (only when the customer has no orders)

Only admin and manager may add / edit / delete. Everyone logged in may view.

Depends on: utils/validators.py, utils/audit.py, utils/auth.py, utils/helpers.py,
            templates/customers.html, templates/customer_detail.html, static/js/crud.js
"""

from flask import Blueprint, abort, g, render_template, request

from database.db import get_db, transaction
from utils.audit import describe_changes, log_action
from utils.auth import role_required
from utils.helpers import api_error, api_success, get_payload, rows_to_dicts, today_str
from utils.validators import Validator

bp = Blueprint("customers", __name__)
READ_ROLES = ("salesman", "factory_admin", "owner")
WRITE_ROLES = ("factory_admin", "owner")


def _validate(db, data, customer_id=None):
    """Returns (validator, cleaned values dict)."""
    v = Validator(data)
    values = {
        "customer_name": v.text("customer_name", "Customer name", max_len=120),
        "contact_number": v.phone("contact_number", "Contact number"),
        "email": v.email("email", "Email", required=False),
        "address": v.text("address", "Address", required=False, max_len=300),
        "registration_date": v.date("registration_date", "Registration date", required=False, not_after=today_str()),
    }
    if values["registration_date"] is None:
        values["registration_date"] = today_str()

    if values["customer_name"]:
        clash = db.execute(
            "SELECT 1 FROM customers WHERE LOWER(customer_name) = LOWER(%s) AND customer_id <> %s",
            (values["customer_name"], customer_id or 0)).fetchone()
        if clash:
            v.add_error("customer_name", "A customer with this name already exists.")
    if values["email"]:
        clash = db.execute(
            "SELECT 1 FROM customers WHERE LOWER(email) = %s AND customer_id <> %s",
            (values["email"], customer_id or 0)).fetchone()
        if clash:
            v.add_error("email", "Another customer already uses this email address.")
    return v, values


# ---------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------
@bp.route("/customers")
@role_required(*READ_ROLES)
def customer_list():
    q = request.args.get("q", "").strip()
    is_salesman = g.user["role"] == "salesman"
    order_filter = "AND o.created_by = %s" if is_salesman else ""
    params = [g.user["user_id"]] if is_salesman else []
    sql = f"""SELECT c.customer_id AS id, c.*,
                     (SELECT COUNT(*) FROM customer_orders o WHERE o.customer_id = c.customer_id {order_filter}) AS order_count,
                     (SELECT COALESCE(SUM(o.total_amount), 0) FROM customer_orders o WHERE o.customer_id = c.customer_id AND o.status <> 'Cancelled' {order_filter}) AS sales_total
              FROM customers c"""
    if is_salesman:
        params.append(g.user["user_id"])
    if q:
        like = f"%{q.lower()}%"
        sql += """ WHERE LOWER(c.customer_name) LIKE %s OR c.contact_number LIKE %s
                   OR LOWER(COALESCE(c.email, '')) LIKE %s OR LOWER(COALESCE(c.address, '')) LIKE %s
                   OR LOWER('C-' || LPAD(c.customer_id::text, 3, '0')) LIKE %s"""
        params += [like, f"%{q}%", like, like, like]
    sql += " ORDER BY LOWER(c.customer_name), c.customer_name"
    return render_template("customers.html", customers=rows_to_dicts(get_db().execute(sql, params)), q=q)


@bp.route("/customers/<int:customer_id>")
@role_required(*READ_ROLES)
def customer_detail(customer_id):
    db = get_db()
    customer = db.execute("SELECT customer_id AS id, * FROM customers WHERE customer_id = %s", (customer_id,)).fetchone()
    if customer is None:
        abort(404, "That customer does not exist.")
    is_salesman = g.user["role"] == "salesman"
    extra_sql = "AND o.created_by = %s" if is_salesman else ""
    params = [customer_id, g.user["user_id"]] if is_salesman else [customer_id]
    orders = db.execute(
        f"""SELECT o.order_id, o.order_number, o.order_date, o.required_delivery_date, o.status, o.total_amount,
                   i.invoice_id, i.invoice_number, i.status AS invoice_status, i.total_amount AS invoice_total,
                   COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.invoice_id = i.invoice_id), 0) AS paid
            FROM customer_orders o LEFT JOIN invoices i ON i.order_id = o.order_id
            WHERE o.customer_id = %s {extra_sql} ORDER BY o.order_date DESC, o.order_id DESC""", params).fetchall()
    live = [o for o in orders if o["status"] != "Cancelled"]
    totals = {
        "orders": len(orders),
        "ordered": sum(o["total_amount"] for o in live),
        "invoiced": sum(o["invoice_total"] or 0 for o in live),
        "paid": sum(o["paid"] for o in live),
    }
    totals["outstanding"] = totals["invoiced"] - totals["paid"]
    return render_template("customer_detail.html", customer=dict(customer), orders=orders, totals=totals)


# ---------------------------------------------------------------------
# API (called by static/js/crud.js with fetch)
# ---------------------------------------------------------------------
@bp.route("/api/customers", methods=["POST"])
@role_required(*WRITE_ROLES)
def create_customer():
    db = get_db()
    v, values = _validate(db, get_payload())
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        cur = tx.execute(
            """INSERT INTO customers (customer_name, contact_number, email, address, registration_date)
               VALUES (%s, %s, %s, %s, %s)""",
            (values["customer_name"], values["contact_number"], values["email"],
             values["address"], values["registration_date"]))
        log_action("CREATE", "customers", cur.lastrowid, f"Added customer {values['customer_name']}", db=tx)
    return api_success(f"Customer “{values['customer_name']}” was added.", 201, id=cur.lastrowid)


@bp.route("/api/customers/<int:customer_id>", methods=["PUT"])
@role_required(*WRITE_ROLES)
def update_customer(customer_id):
    db = get_db()
    old = db.execute("SELECT * FROM customers WHERE customer_id = %s", (customer_id,)).fetchone()
    if old is None:
        return api_error("That customer does not exist.", 404)
    v, values = _validate(db, get_payload(), customer_id)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        tx.execute(
            """UPDATE customers SET customer_name = %s, contact_number = %s, email = %s, address = %s,
                      registration_date = %s WHERE customer_id = %s""",
            (values["customer_name"], values["contact_number"], values["email"], values["address"],
             values["registration_date"], customer_id))
        log_action("UPDATE", "customers", customer_id,
                   f"Edited customer {old['customer_name']}: {describe_changes(old, values)}", db=tx)
    return api_success("Customer details were saved.", id=customer_id)


@bp.route("/api/customers/<int:customer_id>", methods=["DELETE"])
@role_required(*WRITE_ROLES)
def delete_customer(customer_id):
    db = get_db()
    customer = db.execute("SELECT customer_name FROM customers WHERE customer_id = %s", (customer_id,)).fetchone()
    if customer is None:
        return api_error("That customer does not exist.", 404)
    orders = db.execute("SELECT COUNT(*) FROM customer_orders WHERE customer_id = %s", (customer_id,)).fetchone()[0]
    if orders:
        return api_error(f"{customer['customer_name']} cannot be deleted because they have {orders} "
                         f"order{'s' if orders != 1 else ''}. Customers with order history are kept for traceability.", 409)
    with transaction() as tx:
        tx.execute("DELETE FROM customers WHERE customer_id = %s", (customer_id,))
        log_action("DELETE", "customers", customer_id, f"Deleted customer {customer['customer_name']}", db=tx)
    return api_success(f"Customer “{customer['customer_name']}” was deleted.")
