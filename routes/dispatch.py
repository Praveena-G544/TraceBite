"""
routes/dispatch.py
------------------
Module 9: Dispatch Management

  GET    /dispatch                    list + filters + "new dispatch"
  POST   /api/dispatch                create a dispatch (status Ready)
  PUT    /api/dispatch/<id>           edit transporter / tracking / notes (quantity + date only while Ready)
  POST   /api/dispatch/<id>/status    Ready -> Dispatched -> In Transit -> Delivered (or Returned)
  DELETE /api/dispatch/<id>           delete (only while Ready)

Rules:
  * only batches that are COMPLETED and QUALITY-APPROVED can be dispatched
  * the quantity cannot exceed what is still available in the batch
    (produced - already dispatched, returned goods become available again)
  * the total dispatched for an order line cannot exceed the quantity ordered
  * the order status (Dispatched / Delivered) is updated automatically

factory_admin and owner may create and update dispatches.

Depends on: utils/orders.py, utils/validators.py, utils/audit.py,
            templates/dispatch.html, static/js/dispatch.js
"""

from datetime import datetime

from flask import Blueprint, g, render_template, request

import config
from database.db import get_db, transaction
from utils.audit import describe_changes, log_action
from utils.auth import role_required
from utils.helpers import api_error, api_success, fmt_qty, get_payload, next_number, today_str
from utils.orders import sync_order_status
from utils.validators import Validator

bp = Blueprint("dispatch", __name__)
WRITE_ROLES = ("factory_admin", "owner")
MAX_QTY = 1_000_000_000
TRANSITIONS = {
    "Ready": ["Dispatched"],
    "Dispatched": ["In Transit", "Delivered", "Returned"],
    "In Transit": ["Delivered", "Returned"],
    "Delivered": ["Returned"],
    "Returned": [],
}


def limits(db, batch_id, exclude_dispatch_id=0):
    """How much of this batch can still be dispatched. None if the batch cannot be dispatched at all."""
    batch = db.execute(
        """SELECT b.*, o.status AS order_status, o.order_number FROM production_batches b
           JOIN customer_orders o ON o.order_id = b.order_id WHERE b.batch_id = %s""", (batch_id,)).fetchone()
    if batch is None:
        return None
    sent = db.execute(
        "SELECT COALESCE(SUM(quantity), 0) FROM dispatches WHERE batch_id = %s AND status <> 'Returned' AND dispatch_id <> %s",
        (batch_id, exclude_dispatch_id)).fetchone()[0]
    available = round(batch["actual_quantity"] - sent, 4)
    item_left = None
    if batch["order_item_id"]:
        ordered = db.execute("SELECT quantity FROM order_items WHERE item_id = %s", (batch["order_item_id"],)).fetchone()
        item_sent = db.execute(
            """SELECT COALESCE(SUM(d.quantity), 0) FROM dispatches d JOIN production_batches b ON b.batch_id = d.batch_id
               WHERE b.order_item_id = %s AND d.status <> 'Returned' AND d.dispatch_id <> %s""",
            (batch["order_item_id"], exclude_dispatch_id)).fetchone()[0]
        if ordered:
            item_left = round(ordered["quantity"] - item_sent, 4)
    maximum = available if item_left is None else min(available, item_left)
    eligible = (batch["status"] == "Completed" and batch["quality_status"] == "Approved"
                and batch["order_status"] != "Cancelled")
    return {"batch": batch, "available": available, "item_left": item_left, "max": max(maximum, 0), "eligible": eligible}


def eligible_batches(db):
    result = []
    for b in db.execute("""SELECT batch_id, batch_code, product_name FROM production_batches
                           WHERE status = 'Completed' AND quality_status <> 'Rejected' ORDER BY batch_id DESC"""):
        info = limits(db, b["batch_id"])
        if info["eligible"] and info["max"] > 0:
            result.append({"batch_id": b["batch_id"], "label": f"{b['batch_code']} – {b['product_name']} ({fmt_qty(info['max'])} available)",
                           "max": info["max"], "order": info["batch"]["order_number"]})
    return result


def check_quantity(v, info, quantity, field="quantity"):
    if not info["eligible"]:
        v.add_error("batch_id", "Only a completed, non-rejected batch of an active order can be dispatched.")
    elif quantity is not None and quantity > info["available"] + 1e-9:
        v.add_error(field, f"Only {fmt_qty(info['available'])} of this batch is still available to dispatch.")
    elif quantity is not None and info["item_left"] is not None and quantity > info["item_left"] + 1e-9:
        v.add_error(field, f"The order only has {fmt_qty(max(info['item_left'], 0))} left to dispatch for this product.")


# ---------------------------------------------------------------------
@bp.route("/dispatch")
@role_required(*WRITE_ROLES)
def dispatch_list():
    db = get_db()
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    date_from = request.args.get("from", "").strip()
    date_to = request.args.get("to", "").strip()

    where, params = [], []
    if q:
        like = f"%{q.lower()}%"
        where.append("(LOWER(d.dispatch_number) LIKE %s OR LOWER(o.order_number) LIKE %s OR LOWER(c.customer_name) LIKE %s OR LOWER(COALESCE(d.tracking_number,'')) LIKE %s OR LOWER(COALESCE(d.transporter,'')) LIKE %s)")
        params += [like] * 5
    if status in config.DISPATCH_STATUSES:
        where.append("d.status = %s")
        params.append(status)
    if date_from:
        where.append("d.dispatch_date >= %s")
        params.append(date_from)
    if date_to:
        where.append("d.dispatch_date <= %s")
        params.append(date_to)

    rows = db.execute(
        f"""SELECT d.*, d.dispatch_id AS id, o.order_number, c.customer_name, b.batch_code, b.product_name
            FROM dispatches d JOIN customer_orders o ON o.order_id = d.order_id
            JOIN customers c ON c.customer_id = o.customer_id JOIN production_batches b ON b.batch_id = d.batch_id
            {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY d.dispatch_date DESC, d.dispatch_id DESC""", params).fetchall()
    dispatches = []
    for row in rows:
        item = dict(row)
        item["next_status"] = (TRANSITIONS[row["status"]] or [None])[0]
        dispatches.append(item)

    summary = db.execute(
        """SELECT COALESCE(SUM(CASE WHEN status = 'Ready' THEN 1 ELSE 0 END), 0) AS ready,
                  COALESCE(SUM(CASE WHEN status IN ('Dispatched','In Transit') THEN 1 ELSE 0 END), 0) AS moving,
                  COALESCE(SUM(CASE WHEN status = 'Delivered' THEN 1 ELSE 0 END), 0) AS delivered,
                  COALESCE(SUM(CASE WHEN status = 'Returned' THEN 1 ELSE 0 END), 0) AS returned
           FROM dispatches""").fetchone()
    batches = eligible_batches(db)
    return render_template("dispatch.html", dispatches=dispatches, summary=summary, batches=batches,
                           batch_limits={b["batch_id"]: b["max"] for b in batches},
                           filters={"q": q, "status": status, "from": date_from, "to": date_to})


@bp.route("/api/dispatch", methods=["POST"])
@role_required(*WRITE_ROLES)
def create_dispatch():
    db = get_db()
    v = Validator(get_payload())
    batch_id = v.record_id("batch_id", "Batch", db, "production_batches", "batch_id")
    quantity = v.number("quantity", "Quantity", positive=True, max_value=MAX_QTY)
    when = v.date("dispatch_date", "Dispatch date")
    transporter = v.text("transporter", "Transporter", required=False, max_len=120)
    tracking = v.text("tracking_number", "Tracking / reference number", required=False, max_len=100)
    notes = v.text("notes", "Notes", required=False, max_len=300)
    info = None
    if v.ok:
        info = limits(db, batch_id)
        check_quantity(v, info, quantity)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        info = limits(tx, batch_id)                      # re-check inside the transaction
        check_quantity(v, info, quantity)
        if not v.ok:
            return api_error(v.message(), 422, v.errors)
        number = next_number("dispatch", db=tx)
        order_id = info["batch"]["order_id"]
        cur = tx.execute(
            """INSERT INTO dispatches (dispatch_number, order_id, batch_id, quantity, dispatch_date, transporter,
                                       tracking_number, status, notes, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'Ready', %s, %s)""",
            (number, order_id, batch_id, quantity, when, transporter, tracking, notes,
             g.user["user_id"] if g.get("user") else None))
        tx.execute(
            """INSERT INTO alerts (alert_type, severity, message, related_table, related_id, created_at)
               VALUES ('DISPATCH', 'Info', %s, 'dispatches', %s, %s)""",
            (f"{number} ({fmt_qty(quantity)} packs of {info['batch']['batch_code']}) is ready for pickup.", cur.lastrowid,
             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        log_action("CREATE", "dispatches", cur.lastrowid,
                   f"Created {number}: {fmt_qty(quantity)} from {info['batch']['batch_code']} for {info['batch']['order_number']}", db=tx)
    return api_success(f"Dispatch {number} was created (Ready).", 201, id=cur.lastrowid)


@bp.route("/api/dispatch/<int:dispatch_id>", methods=["PUT"])
@role_required(*WRITE_ROLES)
def update_dispatch(dispatch_id):
    db = get_db()
    old = db.execute("SELECT * FROM dispatches WHERE dispatch_id = %s", (dispatch_id,)).fetchone()
    if old is None:
        return api_error("That dispatch does not exist.", 404)
    if old["status"] == "Returned":
        return api_error("A returned dispatch can no longer be edited.", 409)
    v = Validator(get_payload())
    ready = old["status"] == "Ready"
    quantity = v.number("quantity", "Quantity", positive=True, max_value=MAX_QTY) if ready else old["quantity"]
    when = v.date("dispatch_date", "Dispatch date") if ready else old["dispatch_date"]
    transporter = v.text("transporter", "Transporter", required=not ready, max_len=120) or None
    tracking = v.text("tracking_number", "Tracking / reference number", required=False, max_len=100)
    notes = v.text("notes", "Notes", required=False, max_len=300)
    if v.ok and ready:
        check_quantity(v, limits(db, old["batch_id"], dispatch_id), quantity)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    values = {"quantity": quantity, "dispatch_date": when, "transporter": transporter, "tracking_number": tracking, "notes": notes}
    with transaction() as tx:
        tx.execute(
            """UPDATE dispatches SET quantity = %s, dispatch_date = %s, transporter = %s, tracking_number = %s, notes = %s
               WHERE dispatch_id = %s""", (quantity, when, transporter, tracking, notes, dispatch_id))
        log_action("UPDATE", "dispatches", dispatch_id,
                   f"Edited {old['dispatch_number']}: {describe_changes(old, values)}", db=tx)
    return api_success("Dispatch was saved.", id=dispatch_id)


@bp.route("/api/dispatch/<int:dispatch_id>/status", methods=["POST"])
@role_required(*WRITE_ROLES)
def change_status(dispatch_id):
    db = get_db()
    old = db.execute("SELECT * FROM dispatches WHERE dispatch_id = %s", (dispatch_id,)).fetchone()
    if old is None:
        return api_error("That dispatch does not exist.", 404)
    data = get_payload()
    v = Validator(data)
    new_status = v.choice("status", "Status", config.DISPATCH_STATUSES)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    if new_status not in TRANSITIONS[old["status"]]:
        allowed = ", ".join(TRANSITIONS[old["status"]]) or "none (final)"
        return api_error(f"A dispatch that is {old['status']} cannot be changed to {new_status}. Allowed next step: {allowed}.", 409)

    transporter = v.text("transporter", "Transporter", required=False, max_len=120) or old["transporter"]
    tracking = v.text("tracking_number", "Tracking / reference number", required=False, max_len=100) or old["tracking_number"]
    dispatch_date, delivered = old["dispatch_date"], old["delivered_date"]

    if new_status == "Dispatched":
        dispatch_date = v.date("dispatch_date", "Dispatch date", required=False, not_after=today_str()) or today_str()
        if not transporter:
            v.add_error("transporter", "Enter the transporter before marking the goods as dispatched.")
        info = limits(db, old["batch_id"], dispatch_id)
        if not info["eligible"]:
            v.add_error("batch_id", "This batch is no longer completed and quality-approved, so it cannot be dispatched.")
    elif new_status == "Delivered":
        delivered = v.date("delivered_date", "Delivered date", required=False, not_before=old["dispatch_date"], not_after=today_str()) or today_str()
        if delivered < old["dispatch_date"]:
            v.add_error("delivered_date", f"The delivery date cannot be before the dispatch date ({old['dispatch_date']}).")
    if not v.ok:
        return api_error(v.message(), 422, v.errors)

    with transaction() as tx:
        tx.execute(
            """UPDATE dispatches SET status = %s, dispatch_date = %s, transporter = %s, tracking_number = %s, delivered_date = %s
               WHERE dispatch_id = %s""", (new_status, dispatch_date, transporter, tracking, delivered, dispatch_id))
        if new_status != "Returned":
            tx.execute("UPDATE alerts SET is_read = 1 WHERE alert_type = 'DISPATCH' AND related_table = 'dispatches' "
                       "AND related_id = %s AND is_read = 0", (dispatch_id,))
        sync_order_status(tx, old["order_id"])
        log_action("STATUS_CHANGE", "dispatches", dispatch_id,
                   f"{old['dispatch_number']} changed from {old['status']} to {new_status}", db=tx)
    return api_success(f"{old['dispatch_number']} is now {new_status}.")


@bp.route("/api/dispatch/<int:dispatch_id>", methods=["DELETE"])
@role_required(*WRITE_ROLES)
def delete_dispatch(dispatch_id):
    db = get_db()
    old = db.execute("SELECT * FROM dispatches WHERE dispatch_id = %s", (dispatch_id,)).fetchone()
    if old is None:
        return api_error("That dispatch does not exist.", 404)
    if old["status"] != "Ready":
        return api_error(f"{old['dispatch_number']} has already left (status {old['status']}) and cannot be deleted. "
                         "Use Returned if the goods came back.", 409)
    with transaction() as tx:
        tx.execute("DELETE FROM alerts WHERE related_table = 'dispatches' AND related_id = %s", (dispatch_id,))
        tx.execute("DELETE FROM dispatches WHERE dispatch_id = %s", (dispatch_id,))
        sync_order_status(tx, old["order_id"])
        log_action("DELETE", "dispatches", dispatch_id, f"Deleted ready dispatch {old['dispatch_number']}", db=tx)
    return api_success(f"Dispatch {old['dispatch_number']} was deleted.")
