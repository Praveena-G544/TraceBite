"""
routes/orders.py
----------------
Module 5: Customer Order Management

  GET  /orders                   list + search + filters
  GET  /orders/<id>              order details, production progress, invoice, dispatches
  POST /api/orders               create (customer + several products)
  PUT  /api/orders/<id>          edit (products only while nothing is in production)
  POST /api/orders/<id>/status   Pending <-> Confirmed, or Cancelled

Status flow:  Pending -> Confirmed -> In Production -> Completed -> Dispatched -> Delivered
  * In Production / Completed are set AUTOMATICALLY from the production batches.
  * Dispatched / Delivered are set by the Dispatch module (next batch).
  * A person can confirm, un-confirm or cancel an order here.

admin and manager may create / edit / change status. Everyone logged in may view.

Depends on: utils/orders.py, utils/validators.py, utils/audit.py, utils/helpers.py,
            templates/orders.html, templates/order_detail.html, static/js/orders.js
"""

from datetime import datetime

from flask import Blueprint, abort, g, render_template, request

import config
from database.db import get_db, transaction
from utils.audit import describe_changes, log_action
from utils.auth import role_required
from utils.helpers import api_error, api_success, fmt_qty, get_payload, next_number, today_str
from utils.orders import order_item_progress
from utils.validators import Validator
from routes.production import order_items_json, orders_for_batches

bp = Blueprint("orders", __name__)
READ_ROLES = ("salesman", "factory_admin", "owner")
WRITE_ROLES = ("salesman", "factory_admin", "owner")
VERIFY_ROLES = ("factory_admin", "owner")
MAX_NUMBER = 1_000_000_000
MAX_ITEMS = 50
CLOSED = ("Cancelled", "Delivered", "Dispatched")          # header can no longer be edited
MANUAL_TRANSITIONS = {
    "Pending": ["Confirmed", "Cancelled"],
    "Confirmed": ["Pending", "Cancelled"],
    "In Production": ["Cancelled"],
}


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def order_flags(db, order):
    """What may still be changed on this order."""
    batches = db.execute("SELECT COUNT(*) FROM production_batches WHERE order_id = %s", (order["order_id"],)).fetchone()[0]
    invoice = db.execute("SELECT COUNT(*) FROM invoices WHERE order_id = %s", (order["order_id"],)).fetchone()[0]
    items_editable = order["status"] in ("Pending", "Confirmed") and batches == 0
    return {
        "batches": batches,
        "has_invoice": bool(invoice),
        "header_editable": order["status"] not in CLOSED,
        "items_editable": items_editable,
        "full_editable": items_editable and not invoice,         # customer / order date too
        "next_statuses": MANUAL_TRANSITIONS.get(order["status"], []),
    }


def stock_verification_for_order(db, items):
    """Estimate raw-material availability for ordered products using latest matching batch recipe."""
    low_stock = db.execute(
        """SELECT material_id, material_name, quantity, min_stock_level, unit
           FROM raw_materials WHERE quantity < min_stock_level
           ORDER BY LOWER(material_name), material_name""").fetchall()
    checks = []
    for item in items:
        ref = db.execute(
            """SELECT batch_id, batch_code, planned_quantity FROM production_batches
               WHERE LOWER(product_name) = LOWER(%s) AND planned_quantity > 0
                 AND EXISTS (SELECT 1 FROM batch_materials bm WHERE bm.batch_id = production_batches.batch_id)
               ORDER BY batch_id DESC LIMIT 1""", (item["product_name"],)).fetchone()
        if not ref:
            continue
        mats = db.execute(
            """SELECT m.material_id, m.material_name, m.quantity AS stock, m.unit, bm.quantity_used
               FROM batch_materials bm JOIN raw_materials m ON m.material_id = bm.material_id
               WHERE bm.batch_id = %s ORDER BY LOWER(m.material_name), m.material_name""", (ref["batch_id"],)).fetchall()
        scale = item["quantity"] / ref["planned_quantity"]
        for m in mats:
            needed = round(m["quantity_used"] * scale, 2)
            checks.append({
                "product_name": item["product_name"],
                "material_id": m["material_id"],
                "material_name": m["material_name"],
                "needed": needed,
                "stock": m["stock"],
                "unit": m["unit"],
                "short": m["stock"] < needed,
                "ref_batch": ref["batch_code"],
            })
    return {"low_stock": low_stock, "requirements": checks}


def parse_items(v, data):
    """Validate the list of product lines. Returns the cleaned list."""
    raw = data.get("items") if hasattr(data, "get") else None
    if not isinstance(raw, list) or not raw:
        v.add_error("items", "Add at least one product to the order.")
        return []
    if len(raw) > MAX_ITEMS:
        v.add_error("items", f"An order can have at most {MAX_ITEMS} products.")
        return []
    items = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            v.add_error("items", "Product lines are not in the expected format.")
            return []
        iv = Validator(entry)
        name = iv.text("product_name", "Product name", max_len=120)
        quantity = iv.number("quantity", "Quantity", positive=True, max_value=MAX_NUMBER)
        unit = iv.text("unit", "Unit", required=False, max_len=20) or "packs"
        price = iv.number("unit_price", "Unit price", min_value=0, max_value=MAX_NUMBER)
        for field, message in iv.errors.items():
            v.add_error(f"items.{index}.{field}", f"Product {index + 1}: {message}")
        items.append({"product_name": name, "quantity": quantity, "unit": unit, "unit_price": price})
    return items


def save_items(tx, order_id, items):
    tx.execute("DELETE FROM order_items WHERE order_id = %s", (order_id,))
    for item in items:
        # line_total is calculated by PostgreSQL itself so it always matches the table's CHECK rule
        tx.execute(
            """INSERT INTO order_items (order_id, product_name, quantity, unit, unit_price, line_total)
               VALUES (%s, %s, %s, %s, %s, ROUND((%s::double precision * %s::double precision)::numeric, 2)::double precision)""",
            (order_id, item["product_name"], item["quantity"], item["unit"], item["unit_price"],
             item["quantity"], item["unit_price"]))
    tx.execute(
        """UPDATE customer_orders SET updated_at = %s,
                  total_amount = (SELECT COALESCE(SUM(line_total), 0) FROM order_items WHERE order_id = %s)
           WHERE order_id = %s""", (now(), order_id, order_id))


# ---------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------
@bp.route("/orders")
@role_required(*READ_ROLES)
def order_list():
    db = get_db()
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    customer = request.args.get("customer", "").strip()
    date_from = request.args.get("from", "").strip()
    date_to = request.args.get("to", "").strip()

    where, params = [], []
    if g.user["role"] == "salesman":
        where.append("o.created_by = %s")
        params.append(g.user["user_id"])
    if q:
        like = f"%{q.lower()}%"
        where.append("(LOWER(o.order_number) LIKE %s OR LOWER(c.customer_name) LIKE %s)")
        params += [like, like]
    if status in config.ORDER_STATUSES:
        where.append("o.status = %s")
        params.append(status)
    if customer.isdigit():
        where.append("o.customer_id = %s")
        params.append(int(customer))
    if date_from:
        where.append("o.order_date >= %s")
        params.append(date_from)
    if date_to:
        where.append("o.order_date <= %s")
        params.append(date_to)

    rows = db.execute(
        f"""SELECT o.*, o.order_id AS id, c.customer_name, u.full_name AS submitted_by
            FROM customer_orders o
            JOIN customers c ON c.customer_id = o.customer_id
            LEFT JOIN users u ON u.user_id = o.created_by
            {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY o.order_date DESC, o.order_id DESC""", params).fetchall()

    orders = []
    for row in rows:
        order = dict(row)
        lines = db.execute("SELECT product_name, quantity FROM order_items WHERE order_id = %s ORDER BY item_id",
                           (row["order_id"],)).fetchall()
        order["products"] = ", ".join(f"{l['product_name']} × {fmt_qty(l['quantity'])}" for l in lines)
        order["editable"] = order_flags(db, row)["header_editable"]
        orders.append(order)

    return render_template(
        "orders.html", orders=orders,
        customers=db.execute("SELECT customer_id, customer_name FROM customers ORDER BY LOWER(customer_name), customer_name").fetchall(),
        catalog=product_catalog(db),
        filters={"q": q, "status": status, "customer": customer, "from": date_from, "to": date_to})


def product_catalog(db):
    """product name -> last unit/price used (pre-fills new order lines)."""
    rows = db.execute(
        """SELECT product_name, unit, unit_price FROM order_items
           WHERE item_id IN (SELECT MAX(item_id) FROM order_items GROUP BY product_name)""").fetchall()
    return {r["product_name"]: {"unit": r["unit"], "price": r["unit_price"]} for r in rows}


@bp.route("/orders/<int:order_id>")
@role_required(*READ_ROLES)
def order_detail(order_id):
    db = get_db()
    order = db.execute(
        """SELECT o.*, o.order_id AS id, c.customer_name, c.contact_number, u.full_name AS submitted_by
           FROM customer_orders o JOIN customers c ON c.customer_id = o.customer_id
           LEFT JOIN users u ON u.user_id = o.created_by
           WHERE o.order_id = %s""", (order_id,)).fetchone()
    if order is None:
        abort(404, "That order does not exist.")
    if g.user["role"] == "salesman" and order["created_by"] != g.user["user_id"]:
        abort(403, "You can only view your own orders.")
    flags = order_flags(db, order)
    items = order_item_progress(db, order_id)
    batches = db.execute(
        """SELECT batch_id, batch_code, product_name, planned_quantity, actual_quantity, status, quality_status,
                  start_date, completion_date FROM production_batches WHERE order_id = %s ORDER BY batch_id""",
        (order_id,)).fetchall()
    invoice = db.execute(
        """SELECT i.*, COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.invoice_id = i.invoice_id), 0) AS paid
           FROM invoices i WHERE i.order_id = %s""", (order_id,)).fetchone()
    dispatches = db.execute(
        """SELECT d.*, b.batch_code FROM dispatches d JOIN production_batches b ON b.batch_id = d.batch_id
           WHERE d.order_id = %s ORDER BY d.dispatch_date, d.dispatch_id""", (order_id,)).fetchall()

    record = dict(order)
    record["items"] = [dict(i) for i in items]
    record.update(items_editable=flags["items_editable"], full_editable=flags["full_editable"],
                  header_editable=flags["header_editable"])
    stock_check = stock_verification_for_order(db, items) if g.user["role"] in VERIFY_ROLES else None
    can_batch = g.user["role"] in ("production_supervisor", "owner")
    return render_template(
        "order_detail.html", order=record, items=items, batches=batches, invoice=invoice, dispatches=dispatches,
        flags=flags, stock_check=stock_check,
        customers=db.execute("SELECT customer_id, customer_name FROM customers ORDER BY LOWER(customer_name), customer_name").fetchall(),
        catalog=product_catalog(db),
        orders=orders_for_batches(db) if can_batch else [],
        order_items=order_items_json(db) if can_batch else {})     # for the "New batch" pop-up


# ---------------------------------------------------------------------
# API
# ---------------------------------------------------------------------
def validate_header(db, data, old=None, full=True):
    v = Validator(data)
    if full:
        customer_id = v.record_id("customer_id", "Customer", db, "customers", "customer_id")
        order_date = v.date("order_date", "Order date")
    else:
        customer_id, order_date = old["customer_id"], old["order_date"]
    delivery = v.date("required_delivery_date", "Required delivery date", not_before=order_date)
    notes = v.text("notes", "Notes", required=False, max_len=500)
    return v, {"customer_id": customer_id, "order_date": order_date,
               "required_delivery_date": delivery, "notes": notes}


@bp.route("/api/orders", methods=["POST"])
@role_required(*WRITE_ROLES)
def create_order():
    db = get_db()
    data = get_payload()
    v, header = validate_header(db, data)
    items = parse_items(v, data)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        number = next_number("order", db=tx)
        cur = tx.execute(
            """INSERT INTO customer_orders (order_number, customer_id, order_date, required_delivery_date,
                                            status, notes, created_by)
               VALUES (%s, %s, %s, %s, 'Pending', %s, %s)""",
            (number, header["customer_id"], header["order_date"], header["required_delivery_date"],
             header["notes"], g.user["user_id"] if g.get("user") else None))
        order_id = cur.lastrowid
        save_items(tx, order_id, items)
        total = tx.execute("SELECT total_amount FROM customer_orders WHERE order_id = %s", (order_id,)).fetchone()[0]
        log_action("CREATE", "customer_orders", order_id,
                   f"Created {number} with {len(items)} product line(s), total {total:,.2f}", db=tx)
    return api_success(f"Order {number} was created.", 201, id=order_id, redirect=f"/orders/{order_id}")


@bp.route("/api/orders/<int:order_id>", methods=["PUT"])
@role_required(*WRITE_ROLES)
def update_order(order_id):
    db = get_db()
    old = db.execute("SELECT * FROM customer_orders WHERE order_id = %s", (order_id,)).fetchone()
    if old is None:
        return api_error("That order does not exist.", 404)
    if g.user["role"] == "salesman":
        if old["created_by"] != g.user["user_id"]:
            return api_error("You can only edit your own orders.", 403)
        if old["status"] != "Pending":
            return api_error("Confirmed or in-production orders can only be edited by Factory Admin.", 403)
    flags = order_flags(db, old)
    if not flags["header_editable"]:
        return api_error(f"A {old['status'].lower()} order can no longer be edited.", 409)
    data = get_payload()
    v, header = validate_header(db, data, old, full=flags["full_editable"])
    items = None
    if "items" in data:
        if not flags["items_editable"]:
            return api_error("Products can only be changed while the order is Pending or Confirmed and no "
                             "production batch exists for it.", 409)
        items = parse_items(v, data)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        tx.execute(
            """UPDATE customer_orders SET customer_id = %s, order_date = %s, required_delivery_date = %s,
                      notes = %s, updated_at = %s WHERE order_id = %s""",
            (header["customer_id"], header["order_date"], header["required_delivery_date"], header["notes"],
             now(), order_id))
        if items is not None:
            save_items(tx, order_id, items)
        log_action("UPDATE", "customer_orders", order_id,
                   f"Edited {old['order_number']}: {describe_changes(old, header)}"
                   + (f"; products replaced ({len(items)} line(s))" if items is not None else ""), db=tx)
    return api_success("Order was saved.", id=order_id)


@bp.route("/api/orders/<int:order_id>/status", methods=["POST"])
@role_required(*VERIFY_ROLES)
def change_status(order_id):
    db = get_db()
    order = db.execute("SELECT * FROM customer_orders WHERE order_id = %s", (order_id,)).fetchone()
    if order is None:
        return api_error("That order does not exist.", 404)
    v = Validator(get_payload())
    new_status = v.choice("status", "Status", config.ORDER_STATUSES)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    allowed = MANUAL_TRANSITIONS.get(order["status"], [])
    if new_status not in allowed:
        hint = ("Production and dispatch update this automatically." if order["status"] in
                ("In Production", "Completed", "Dispatched") else "")
        return api_error(f"An order that is {order['status']} cannot be changed to {new_status} by hand. {hint}".strip(), 409)
    if new_status == "Cancelled":
        busy = db.execute("SELECT COUNT(*) FROM production_batches WHERE order_id = %s AND status IN ('In Progress','Completed')",
                          (order_id,)).fetchone()[0]
        shipped = db.execute("SELECT COUNT(*) FROM dispatches WHERE order_id = %s", (order_id,)).fetchone()[0]
        paid = db.execute("""SELECT COUNT(*) FROM payments p JOIN invoices i ON i.invoice_id = p.invoice_id
                             WHERE i.order_id = %s""", (order_id,)).fetchone()[0]
        if busy or shipped or paid:
            return api_error("This order cannot be cancelled because production has started, goods were "
                             "dispatched or a payment was recorded.", 409)
    with transaction() as tx:
        tx.execute("UPDATE customer_orders SET status = %s, updated_at = %s WHERE order_id = %s", (new_status, now(), order_id))
        log_action("STATUS_CHANGE", "customer_orders", order_id,
                   f"{order['order_number']} changed from {order['status']} to {new_status}", db=tx)
    return api_success(f"Order {order['order_number']} is now {new_status}.")
