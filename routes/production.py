"""
routes/production.py
--------------------
Module 6: Production Management

  GET    /production                    list + filters
  GET    /production/<id>               batch details: materials, quality, dispatches
  POST   /api/production                create a batch linked to an order line
  PUT    /api/production/<id>           edit details (planned/actual quantity, start date, notes)
  DELETE /api/production/<id>           delete (only an untouched Planned batch)
  POST   /api/production/<id>/status    Start / Hold / Resume / Complete / Reject
  PUT    /api/production/<id>/materials set the raw materials used  (inventory updated automatically)
  POST   /api/production/<id>/approve   quality approval (only if required checks passed)
  POST   /api/production/<id>/unapprove withdraw the approval

NO DOUBLE DEDUCTION: the materials list is a SET of "material -> quantity used".
Saving it compares with what is already recorded and posts only the DIFFERENCE to
inventory (extra use = CONSUMPTION, less use = RETURN). Editing batch details never
touches inventory.

Roles: admin, manager, operator run production; admin, manager, inspector approve quality.

Depends on: utils/inventory.py, utils/orders.py, utils/quality.py, utils/validators.py,
            templates/production.html, templates/production_detail.html,
            static/js/production.js
"""

from datetime import datetime

from flask import Blueprint, abort, g, render_template, request

import config
from database.db import get_db, transaction
from utils.audit import describe_changes, log_action
from utils.auth import role_required
from utils.helpers import api_error, api_success, fmt_qty, get_payload, next_number, today_str
from utils.inventory import StockError, post_stock_movement
from utils.orders import order_item_progress, sync_order_status
from utils.quality import batch_quality_summary
from utils.validators import Validator

bp = Blueprint("production", __name__)
PROD_ROLES = ("production_supervisor", "owner")
QC_ROLES = ("production_supervisor", "owner")
MAX_NUMBER = 1_000_000_000

TRANSITIONS = {
    "Planned": ["In Progress", "On Hold", "Rejected"],
    "In Progress": ["On Hold", "Completed", "Rejected"],
    "On Hold": ["In Progress", "Rejected"],
    "Completed": ["Rejected"],
    "Rejected": [],
}
BLOCKED_ORDER_STATUSES = ("Cancelled", "Dispatched", "Delivered")


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_batch(db, batch_id):
    return db.execute(
        """SELECT b.*, b.batch_id AS id, o.order_number, o.status AS order_status, c.customer_name
           FROM production_batches b JOIN customer_orders o ON o.order_id = b.order_id
           JOIN customers c ON c.customer_id = o.customer_id WHERE b.batch_id = %s""", (batch_id,)).fetchone()


def batch_materials(db, batch_id):
    return db.execute(
        """SELECT bm.material_id, bm.quantity_used, m.material_name, m.unit, m.quantity AS stock, m.unit_cost
           FROM batch_materials bm JOIN raw_materials m ON m.material_id = bm.material_id
           WHERE bm.batch_id = %s ORDER BY LOWER(m.material_name), m.material_name""", (batch_id,)).fetchall()


def dispatched_quantity(db, batch_id):
    return db.execute("SELECT COALESCE(SUM(quantity), 0) FROM dispatches WHERE batch_id = %s AND status <> 'Returned'",
                      (batch_id,)).fetchone()[0]


# ---------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------
@bp.route("/production")
@role_required(*PROD_ROLES)
def batch_list():
    db = get_db()
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    order = request.args.get("order", "").strip()

    where, params = [], []
    if q:
        like = f"%{q.lower()}%"
        where.append("(LOWER(b.batch_code) LIKE %s OR LOWER(b.product_name) LIKE %s OR LOWER(o.order_number) LIKE %s OR LOWER(c.customer_name) LIKE %s)")
        params += [like] * 4
    if status in config.BATCH_STATUSES:
        where.append("b.status = %s")
        params.append(status)
    if order.isdigit():
        where.append("b.order_id = %s")
        params.append(int(order))

    rows = db.execute(
        f"""SELECT b.*, b.batch_id AS id, o.order_number, c.customer_name,
                   (SELECT COUNT(*) FROM batch_materials bm WHERE bm.batch_id = b.batch_id) AS material_count
            FROM production_batches b JOIN customer_orders o ON o.order_id = b.order_id
            JOIN customers c ON c.customer_id = o.customer_id
            {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY b.batch_id DESC""", params).fetchall()
    batches = []
    for row in rows:
        batch = dict(row)
        batch["qc"] = batch_quality_summary(db, row["batch_id"])
        batches.append(batch)

    summary = db.execute(
        """SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN status = 'In Progress' THEN 1 ELSE 0 END), 0) AS active,
                  COALESCE(SUM(CASE WHEN status = 'Planned' THEN 1 ELSE 0 END), 0) AS planned,
                  COALESCE(SUM(CASE WHEN status = 'Completed' THEN 1 ELSE 0 END), 0) AS done,
                  COALESCE(SUM(CASE WHEN status IN ('Rejected','On Hold') THEN 1 ELSE 0 END), 0) AS problem
           FROM production_batches""").fetchone()
    return render_template("production.html", batches=batches, summary=summary,
                           orders=orders_for_batches(db), order_items=order_items_json(db),
                           filter_orders=db.execute("SELECT order_id, order_number FROM customer_orders ORDER BY order_id DESC").fetchall(),
                           filters={"q": q, "status": status, "order": order})


def orders_for_batches(db):
    return db.execute(
        f"""SELECT o.order_id, o.order_number, c.customer_name FROM customer_orders o
            JOIN customers c ON c.customer_id = o.customer_id
            WHERE o.status NOT IN ({','.join(['%s'] * len(BLOCKED_ORDER_STATUSES))})
            ORDER BY o.order_id DESC""", BLOCKED_ORDER_STATUSES).fetchall()


def order_items_json(db):
    """order_id -> list of product lines with how much still has to be planned."""
    result = {}
    for order in orders_for_batches(db):
        lines = []
        for item in order_item_progress(db, order["order_id"]):
            lines.append({"item_id": item["item_id"], "product": item["product_name"],
                          "quantity": item["quantity"], "unit": item["unit"],
                          "remaining": max(item["quantity"] - item["planned"], 0),
                          "label": f"{item['product_name']} - ordered {fmt_qty(item['quantity'])} {item['unit']}"})
        result[order["order_id"]] = lines
    return result


@bp.route("/production/<int:batch_id>")
@role_required(*PROD_ROLES)
def batch_detail(batch_id):
    db = get_db()
    batch = get_batch(db, batch_id)
    if batch is None:
        abort(404, "That batch does not exist.")
    materials = batch_materials(db, batch_id)
    qc = batch_quality_summary(db, batch_id)
    checks = db.execute(
        """SELECT q.*, u.full_name FROM quality_checks q LEFT JOIN users u ON u.user_id = q.inspector_id
           WHERE q.batch_id = %s ORDER BY q.inspection_date DESC, q.inspection_id DESC""", (batch_id,)).fetchall()
    dispatches = db.execute("SELECT * FROM dispatches WHERE batch_id = %s ORDER BY dispatch_date, dispatch_id", (batch_id,)).fetchall()
    stock_options = [dict(m) for m in db.execute(
        "SELECT material_id, material_name, unit, quantity FROM raw_materials ORDER BY LOWER(material_name), material_name")]
    used_rows = [{"material_id": m["material_id"], "quantity_used": m["quantity_used"]} for m in materials]

    record = dict(batch)
    record["material_rows"] = used_rows
    cost = sum(m["quantity_used"] * m["unit_cost"] for m in materials)
    return render_template(
        "production_detail.html", b=record, batch=batch, materials=materials, qc=qc, checks=checks,
        dispatches=dispatches, material_cost=cost, stock_options=stock_options, used_rows=used_rows,
        transitions=TRANSITIONS.get(batch["status"], []),
        dispatched=dispatched_quantity(db, batch_id),
        batches=db.execute("SELECT batch_id, batch_code, product_name, status FROM production_batches WHERE batch_id = %s",
                           (batch_id,)).fetchall(),                               # for the "Record inspection" pop-up
        users=db.execute("SELECT user_id, full_name, role FROM users WHERE is_active = 1 ORDER BY full_name").fetchall())


# ---------------------------------------------------------------------
# API: create / edit / delete
# ---------------------------------------------------------------------
@bp.route("/api/production", methods=["POST"])
@role_required(*PROD_ROLES)
def create_batch():
    db = get_db()
    v = Validator(get_payload())
    order_id = v.record_id("order_id", "Order", db, "customer_orders", "order_id")
    item_id = v.record_id("order_item_id", "Product line", db, "order_items", "item_id")
    planned = v.number("planned_quantity", "Planned quantity", positive=True, max_value=MAX_NUMBER)
    start = v.date("start_date", "Production start date", required=False)
    notes = v.text("notes", "Notes", required=False, max_len=500)
    item = None
    if v.ok:
        item = db.execute("SELECT * FROM order_items WHERE item_id = %s AND order_id = %s", (item_id, order_id)).fetchone()
        if item is None:
            v.add_error("order_item_id", "That product line does not belong to the selected order.")
        order = db.execute("SELECT status, order_number FROM customer_orders WHERE order_id = %s", (order_id,)).fetchone()
        if order["status"] in BLOCKED_ORDER_STATUSES:
            v.add_error("order_id", f"A batch cannot be added to a {order['status'].lower()} order.")
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        code = next_number("batch", db=tx)
        cur = tx.execute(
            """INSERT INTO production_batches (batch_code, order_id, order_item_id, product_name, planned_quantity,
                                               start_date, status, quality_status, notes, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, 'Planned', 'Pending', %s, %s)""",
            (code, order_id, item_id, item["product_name"], planned, start, notes,
             g.user["user_id"] if g.get("user") else None))
        log_action("CREATE", "production_batches", cur.lastrowid,
                   f"Created {code} for {order['order_number']}: {item['product_name']} x {fmt_qty(planned)}", db=tx)
    return api_success(f"Batch {code} was created.", 201, id=cur.lastrowid, redirect=f"/production/{cur.lastrowid}")


@bp.route("/api/production/<int:batch_id>", methods=["PUT"])
@role_required(*PROD_ROLES)
def update_batch(batch_id):
    db = get_db()
    old = db.execute("SELECT * FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()
    if old is None:
        return api_error("That batch does not exist.", 404)
    if old["status"] == "Rejected":
        return api_error("A rejected batch can no longer be edited.", 409)
    v = Validator(get_payload())
    planned = v.number("planned_quantity", "Planned quantity", positive=True, max_value=MAX_NUMBER)
    actual = v.number("actual_quantity", "Produced quantity", required=False, max_value=MAX_NUMBER)
    wastage = v.number("wastage_quantity", "Wastage quantity", required=False, max_value=MAX_NUMBER)
    start = v.date("start_date", "Production start date", required=False)
    notes = v.text("notes", "Notes", required=False, max_len=500)
    if start and old["completion_date"] and old["completion_date"] < start:
        v.add_error("start_date", "The start date cannot be after the completion date.")
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    actual = old["actual_quantity"] if actual is None else actual
    wastage = old["wastage_quantity"] if wastage is None else wastage
    values = {"planned_quantity": planned, "actual_quantity": actual, "wastage_quantity": wastage,
              "start_date": start, "notes": notes}
    dispatched = dispatched_quantity(db, batch_id)
    if actual < dispatched:
        return api_error(f"Produced quantity cannot be lower than the {fmt_qty(dispatched)} already dispatched.", 409)
    with transaction() as tx:
        tx.execute("UPDATE production_batches SET planned_quantity = %s, actual_quantity = %s, wastage_quantity = %s, start_date = %s, notes = %s "
                   "WHERE batch_id = %s", (planned, actual, wastage, start, notes, batch_id))
        sync_order_status(tx, old["order_id"])
        log_action("UPDATE", "production_batches", batch_id,
                   f"Edited {old['batch_code']}: {describe_changes(old, values)}", db=tx)
    return api_success("Batch details were saved.", id=batch_id)


@bp.route("/api/production/<int:batch_id>", methods=["DELETE"])
@role_required("owner")
def delete_batch(batch_id):
    db = get_db()
    batch = db.execute("SELECT batch_code, status FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()
    if batch is None:
        return api_error("That batch does not exist.", 404)
    used = db.execute("SELECT COUNT(*) FROM batch_materials WHERE batch_id = %s", (batch_id,)).fetchone()[0]
    checks = db.execute("SELECT COUNT(*) FROM quality_checks WHERE batch_id = %s", (batch_id,)).fetchone()[0]
    shipped = db.execute("SELECT COUNT(*) FROM dispatches WHERE batch_id = %s", (batch_id,)).fetchone()[0]
    if batch["status"] != "Planned" or used or checks or shipped:
        return api_error(f"{batch['batch_code']} cannot be deleted because it has progressed beyond planning "
                         "(materials, inspections, dispatches or a started status). Use On Hold or Reject instead; "
                         "the history is kept for traceability.", 409)
    with transaction() as tx:
        tx.execute("DELETE FROM production_batches WHERE batch_id = %s", (batch_id,))
        log_action("DELETE", "production_batches", batch_id, f"Deleted planned batch {batch['batch_code']}", db=tx)
    return api_success(f"Batch {batch['batch_code']} was deleted.")


# ---------------------------------------------------------------------
# API: status workflow
# ---------------------------------------------------------------------
@bp.route("/api/production/<int:batch_id>/status", methods=["POST"])
@role_required(*PROD_ROLES)
def change_batch_status(batch_id):
    db = get_db()
    batch = db.execute("SELECT * FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()
    if batch is None:
        return api_error("That batch does not exist.", 404)
    v = Validator(get_payload())
    new_status = v.choice("status", "Status", config.BATCH_STATUSES)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    if new_status not in TRANSITIONS[batch["status"]]:
        return api_error(f"A batch that is {batch['status']} cannot be changed to {new_status}.", 409)

    order = db.execute("SELECT status FROM customer_orders WHERE order_id = %s", (batch["order_id"],)).fetchone()
    start, completion = batch["start_date"], batch["completion_date"]
    actual, wastage = batch["actual_quantity"], batch["wastage_quantity"]
    quality = batch["quality_status"]

    if new_status == "In Progress":
        if order["status"] == "Cancelled":
            return api_error("Production cannot be started for a cancelled order.", 409)
        start = start or today_str()
    elif new_status == "Completed":
        used = db.execute("SELECT COUNT(*) FROM batch_materials WHERE batch_id = %s", (batch_id,)).fetchone()[0]
        if not used:
            return api_error("Record the raw materials used before completing the batch (needed for traceability).", 409)
        actual_in = v.number("actual_quantity", "Produced quantity", required=False, positive=True, max_value=MAX_NUMBER)
        wastage_in = v.number("wastage_quantity", "Wastage quantity", required=False, max_value=MAX_NUMBER)
        done = v.date("completion_date", "Completion date", required=False, not_before=start)
        if not v.ok:
            return api_error(v.message(), 422, v.errors)
        actual = actual_in if actual_in is not None else actual
        wastage = wastage_in if wastage_in is not None else wastage
        if not actual or actual <= 0:
            return api_error("Enter the produced quantity to complete the batch.", 422, {"actual_quantity": "Produced quantity is required."})
        completion = done or today_str()
        if start and completion < start:
            return api_error("The completion date cannot be before the start date.", 422, {"completion_date": "Completion date is before the start date."})
    elif new_status == "Rejected":
        if dispatched_quantity(db, batch_id) > 0:
            return api_error("This batch cannot be rejected because part of it has already been dispatched.", 409)
        quality = "Rejected"

    with transaction() as tx:
        tx.execute(
            """UPDATE production_batches SET status = %s, start_date = %s, completion_date = %s, actual_quantity = %s,
                      wastage_quantity = %s, quality_status = %s WHERE batch_id = %s""",
            (new_status, start, completion, actual, wastage, quality, batch_id))
        log_action("STATUS_CHANGE", "production_batches", batch_id,
                   f"{batch['batch_code']} changed from {batch['status']} to {new_status}", db=tx)
        sync_order_status(tx, batch["order_id"])
    return api_success(f"Batch {batch['batch_code']} is now {new_status}.")


# ---------------------------------------------------------------------
# API: raw material consumption (difference-based, never double-deducts)
# ---------------------------------------------------------------------
@bp.route("/api/production/<int:batch_id>/materials", methods=["PUT"])
@role_required(*PROD_ROLES)
def set_batch_materials(batch_id):
    db = get_db()
    batch = db.execute("SELECT * FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()
    if batch is None:
        return api_error("That batch does not exist.", 404)
    if batch["status"] == "Rejected":
        return api_error("Materials cannot be changed on a rejected batch.", 409)
    data = get_payload()
    rows = data.get("materials") if hasattr(data, "get") else None
    if not isinstance(rows, list):
        return api_error("Send the materials as a list.", 422, {"materials": "Materials are missing."})

    v = Validator({})
    wanted = {}
    for index, entry in enumerate(rows):
        iv = Validator(entry if isinstance(entry, dict) else {})
        material_id = iv.record_id("material_id", "Material", db, "raw_materials", "material_id")
        quantity = iv.number("quantity_used", "Quantity used", positive=True, max_value=MAX_NUMBER)
        for field, message in iv.errors.items():
            v.add_error(f"materials.{index}.{field}", f"Row {index + 1}: {message}")
        if material_id in wanted:
            v.add_error(f"materials.{index}.material_id", f"Row {index + 1}: the same material is listed twice.")
        elif material_id is not None and quantity is not None:
            wanted[material_id] = quantity
    if not v.ok:
        return api_error(v.message(), 422, v.errors)

    existing = {r["material_id"]: r["quantity_used"] for r in db.execute(
        "SELECT material_id, quantity_used FROM batch_materials WHERE batch_id = %s", (batch_id,))}
    changes = []                                       # (material_id, new_quantity, difference)
    for material_id in set(existing) | set(wanted):
        before, after = existing.get(material_id, 0), wanted.get(material_id, 0)
        if round(after - before, 4) != 0:
            changes.append((material_id, after, round(after - before, 4)))

    try:
        with transaction() as tx:
            for material_id, after, diff in changes:
                if diff > 0:                           # more used -> take from stock
                    post_stock_movement(tx, material_id, -diff, "CONSUMPTION", batch_id=batch_id,
                                        note=f"Used in {batch['batch_code']}")
                else:                                  # less used -> put back into stock
                    post_stock_movement(tx, material_id, -diff, "RETURN", batch_id=batch_id,
                                        note=f"Correction for {batch['batch_code']}")
                if after == 0:
                    tx.execute("DELETE FROM batch_materials WHERE batch_id = %s AND material_id = %s", (batch_id, material_id))
                else:
                    tx.execute(
                        """INSERT INTO batch_materials (batch_id, material_id, quantity_used, recorded_at)
                           VALUES (%s, %s, %s, %s)
                           ON CONFLICT (batch_id, material_id) DO UPDATE SET quantity_used = EXCLUDED.quantity_used""",
                        (batch_id, material_id, after, now()))
            if changes:
                log_action("UPDATE", "batch_materials", batch_id,
                           f"Materials for {batch['batch_code']} updated ({len(changes)} change(s)); inventory adjusted by the difference only",
                           db=tx)
    except StockError as exc:
        return api_error(str(exc), 409)
    return api_success("Materials were saved and inventory was updated." if changes else "No change - inventory was not touched.",
                       changed=len(changes))


# ---------------------------------------------------------------------
# API: quality approval
# ---------------------------------------------------------------------
@bp.route("/api/production/<int:batch_id>/approve", methods=["POST"])
@role_required(*QC_ROLES)
def approve_batch(batch_id):
    db = get_db()
    batch = db.execute("SELECT * FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()
    if batch is None:
        return api_error("That batch does not exist.", 404)
    if batch["status"] not in ("In Progress", "Completed"):
        return api_error("Only a batch that is In Progress or Completed can be quality-approved.", 409)
    if batch["quality_status"] == "Approved":
        return api_error("This batch is already quality-approved.", 409)
    summary = batch_quality_summary(db, batch_id)
    if not summary["ready"]:
        return api_error("Cannot approve: " + summary["message"], 409)
    with transaction() as tx:
        tx.execute("UPDATE production_batches SET quality_status = 'Approved' WHERE batch_id = %s", (batch_id,))
        log_action("STATUS_CHANGE", "production_batches", batch_id,
                   f"{batch['batch_code']} quality-approved ({summary['passed']} required check(s) passed)", db=tx)
        sync_order_status(tx, batch["order_id"])
    return api_success(f"Batch {batch['batch_code']} is quality-approved.")


@bp.route("/api/production/<int:batch_id>/unapprove", methods=["POST"])
@role_required(*QC_ROLES)
def unapprove_batch(batch_id):
    db = get_db()
    batch = db.execute("SELECT * FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()
    if batch is None:
        return api_error("That batch does not exist.", 404)
    if batch["quality_status"] != "Approved":
        return api_error("This batch is not currently approved.", 409)
    if dispatched_quantity(db, batch_id) > 0:
        return api_error("The approval cannot be withdrawn because part of this batch was already dispatched.", 409)
    with transaction() as tx:
        tx.execute("UPDATE production_batches SET quality_status = 'Pending' WHERE batch_id = %s", (batch_id,))
        log_action("STATUS_CHANGE", "production_batches", batch_id, f"{batch['batch_code']} quality approval withdrawn", db=tx)
        sync_order_status(tx, batch["order_id"])
    return api_success(f"Approval of {batch['batch_code']} was withdrawn.")
