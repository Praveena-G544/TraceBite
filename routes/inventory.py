"""
routes/inventory.py
-------------------
Module 4: Raw Material Inventory

  GET    /inventory                     list, search, filters, summary, recent movements
  GET    /inventory/<id>                one material + its complete stock history
  POST   /api/inventory                 add a material (optional opening stock)
  PUT    /api/inventory/<id>            edit material details (NOT the stock level)
  DELETE /api/inventory/<id>            delete (only if never consumed / used in production)
  POST   /api/inventory/<id>/receive    record incoming material   (+ stock)
  POST   /api/inventory/<id>/consume    record consumption         (- stock)
  POST   /api/inventory/<id>/adjust     set the counted stock level (correction)

Stock only ever changes through utils/inventory.post_stock_movement(), so every
change has a history row and stock can never become negative.
admin, manager and operator may change inventory; inspectors can only view.

Depends on: utils/inventory.py, utils/validators.py, utils/audit.py,
            templates/inventory.html, templates/inventory_detail.html,
            templates/_inventory_modals.html, static/js/crud.js
"""

from datetime import date, timedelta

from flask import Blueprint, abort, render_template, request

import config
from database.db import get_db, transaction
from utils.audit import describe_changes, log_action
from utils.auth import role_required
from utils.helpers import api_error, api_success, fmt_qty, get_payload, today_str
from utils.inventory import StockError, check_low_stock, post_stock_movement, stamp_for
from utils.validators import Validator

bp = Blueprint("inventory", __name__)
READ_ROLES = ("factory_admin", "production_supervisor", "owner")
WRITE_ROLES = ("production_supervisor", "owner")
DELETE_ROLES = ("owner",)
EXPIRY_WARNING_DAYS = 30
MAX_QTY = 1_000_000_000


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------
def decorate(row):
    """Material row -> dict with display fields the template and JavaScript need."""
    m = dict(row)
    m["id"] = m["material_id"]
    minimum = m["min_stock_level"] or 0
    m["stock_state"] = ("low" if m["quantity"] < minimum else
                        "watch" if minimum > 0 and m["quantity"] < minimum * 1.5 else "ok")
    m["stock_text"] = f"{fmt_qty(m['quantity'])} {m['unit']}"
    m["new_quantity"] = m["quantity"]              # pre-fills the "set stock" form
    today = today_str()
    soon = (date.today() + timedelta(days=EXPIRY_WARNING_DAYS)).strftime("%Y-%m-%d")
    m["expiry_state"] = (None if not m["expiry_date"] else
                         "expired" if m["expiry_date"] < today else
                         "expiring" if m["expiry_date"] <= soon else None)
    return m


def get_material(db, material_id):
    row = db.execute(
        """SELECT m.*, s.supplier_name FROM raw_materials m
           LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id WHERE m.material_id = %s""",
        (material_id,)).fetchone()
    return decorate(row) if row else None


def suppliers_for_forms(db):
    return db.execute("SELECT supplier_id, supplier_name FROM suppliers ORDER BY LOWER(supplier_name), supplier_name").fetchall()


def validate_details(db, data, material_id=None, creating=False):
    v = Validator(data)
    values = {
        "material_name": v.text("material_name", "Material name", max_len=120),
        "category": v.text("category", "Category", max_len=60),
        "unit": v.text("unit", "Unit", max_len=20),
        "min_stock_level": v.number("min_stock_level", "Minimum stock level", max_value=MAX_QTY),
        "unit_cost": v.number("unit_cost", "Unit cost", max_value=MAX_QTY),
        "supplier_id": v.record_id("supplier_id", "Supplier", db, "suppliers", "supplier_id"),
        "expiry_date": v.date("expiry_date", "Expiry date", required=False),
    }
    opening = v.number("opening_quantity", "Opening quantity", required=False, max_value=MAX_QTY) if creating else None
    if values["material_name"]:
        clash = db.execute(
            "SELECT 1 FROM raw_materials WHERE LOWER(material_name) = LOWER(%s) AND material_id <> %s",
            (values["material_name"], material_id or 0)).fetchone()
        if clash:
            v.add_error("material_name", "A material with this name already exists.")
    return v, values, opening


def stock_error(exc):
    return api_error(str(exc), 409)


# ---------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------
@bp.route("/inventory")
@role_required(*READ_ROLES)
def inventory_list():
    db = get_db()
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    supplier = request.args.get("supplier", "").strip()
    status = request.args.get("status", "").strip()

    where, params = [], []
    if q:
        like = f"%{q.lower()}%"
        where.append("(LOWER(m.material_name) LIKE %s OR LOWER(m.category) LIKE %s OR LOWER('M-' || LPAD(m.material_id::text, 3, '0')) LIKE %s)")
        params += [like, like, like]
    if category:
        where.append("m.category = %s")
        params.append(category)
    if supplier.isdigit():
        where.append("m.supplier_id = %s")
        params.append(int(supplier))
    if status == "low":
        where.append("m.quantity < m.min_stock_level")
    elif status == "ok":
        where.append("m.quantity >= m.min_stock_level")
    elif status == "expiring":
        where.append("m.expiry_date IS NOT NULL AND m.expiry_date <= %s")
        params.append((date.today() + timedelta(days=EXPIRY_WARNING_DAYS)).strftime("%Y-%m-%d"))

    rows = db.execute(
        f"""SELECT m.*, s.supplier_name FROM raw_materials m
            LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
            {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY LOWER(m.material_name), m.material_name""", params).fetchall()
    materials = [decorate(r) for r in rows]

    summary = db.execute(
        """SELECT COUNT(*) AS total, COALESCE(SUM(quantity * unit_cost), 0) AS value,
                  COALESCE(SUM(CASE WHEN quantity < min_stock_level THEN 1 ELSE 0 END), 0) AS low FROM raw_materials""").fetchone()
    expiring = db.execute(
        "SELECT COUNT(*) FROM raw_materials WHERE expiry_date IS NOT NULL AND expiry_date <= %s",
        ((date.today() + timedelta(days=EXPIRY_WARNING_DAYS)).strftime("%Y-%m-%d"),)).fetchone()[0]

    movements = db.execute(
        """SELECT t.transaction_date, t.transaction_type, t.quantity_change, t.balance_after, t.reference_note,
                  m.material_name, m.unit, m.material_id, b.batch_code
           FROM material_transactions t
           JOIN raw_materials m ON m.material_id = t.material_id
           LEFT JOIN production_batches b ON b.batch_id = t.batch_id
           ORDER BY t.transaction_date DESC, t.transaction_id DESC LIMIT 10""").fetchall()

    categories = sorted({r[0] for r in db.execute("SELECT DISTINCT category FROM raw_materials")} | set(config.MATERIAL_CATEGORIES))
    return render_template(
        "inventory.html", materials=materials, summary=summary, expiring=expiring, movements=movements,
        suppliers=suppliers_for_forms(db), categories=categories, units=config.MATERIAL_UNITS,
        filters={"q": q, "category": category, "supplier": supplier, "status": status})


@bp.route("/inventory/<int:material_id>")
@role_required(*READ_ROLES)
def inventory_detail(material_id):
    db = get_db()
    material = get_material(db, material_id)
    if material is None:
        abort(404, "That material does not exist.")
    history = db.execute(
        """SELECT t.transaction_date, t.transaction_type, t.quantity_change, t.balance_after, t.reference_note,
                  s.supplier_name, b.batch_code, u.full_name
           FROM material_transactions t
           LEFT JOIN suppliers s ON s.supplier_id = t.supplier_id
           LEFT JOIN production_batches b ON b.batch_id = t.batch_id
           LEFT JOIN users u ON u.user_id = t.performed_by
           WHERE t.material_id = %s
           ORDER BY t.transaction_date DESC, t.transaction_id DESC LIMIT 300""", (material_id,)).fetchall()
    totals = db.execute(
        """SELECT COALESCE(SUM(CASE WHEN quantity_change > 0 THEN quantity_change END), 0) AS added,
                  COALESCE(-SUM(CASE WHEN quantity_change < 0 THEN quantity_change END), 0) AS removed
           FROM material_transactions WHERE material_id = %s""", (material_id,)).fetchone()
    return render_template("inventory_detail.html", m=material, history=history, totals=totals,
                           suppliers=suppliers_for_forms(db), categories=config.MATERIAL_CATEGORIES,
                           units=config.MATERIAL_UNITS)


# ---------------------------------------------------------------------
# API: material details
# ---------------------------------------------------------------------
@bp.route("/api/inventory", methods=["POST"])
@role_required(*WRITE_ROLES)
def create_material():
    db = get_db()
    v, values, opening = validate_details(db, get_payload(), creating=True)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    try:
        with transaction() as tx:
            cur = tx.execute(
                """INSERT INTO raw_materials (material_name, category, quantity, unit, min_stock_level,
                                              supplier_id, unit_cost, expiry_date)
                   VALUES (%s, %s, 0, %s, %s, %s, %s, %s)""",
                (values["material_name"], values["category"], values["unit"], values["min_stock_level"],
                 values["supplier_id"], values["unit_cost"], values["expiry_date"]))
            material_id = cur.lastrowid
            if opening:
                post_stock_movement(tx, material_id, opening, "RECEIPT", supplier_id=values["supplier_id"],
                                    note="Opening stock")
            else:
                check_low_stock(tx, material_id)
            log_action("CREATE", "raw_materials", material_id,
                       f"Added material {values['material_name']}" + (f" with opening stock {fmt_qty(opening)} {values['unit']}" if opening else ""),
                       db=tx)
    except StockError as exc:
        return stock_error(exc)
    return api_success(f"Material “{values['material_name']}” was added.", 201, id=material_id)


@bp.route("/api/inventory/<int:material_id>", methods=["PUT"])
@role_required(*WRITE_ROLES)
def update_material(material_id):
    db = get_db()
    old = db.execute("SELECT * FROM raw_materials WHERE material_id = %s", (material_id,)).fetchone()
    if old is None:
        return api_error("That material does not exist.", 404)
    v, values, _ = validate_details(db, get_payload(), material_id)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        tx.execute(
            """UPDATE raw_materials SET material_name = %s, category = %s, unit = %s, min_stock_level = %s,
                      supplier_id = %s, unit_cost = %s, expiry_date = %s WHERE material_id = %s""",
            (values["material_name"], values["category"], values["unit"], values["min_stock_level"],
             values["supplier_id"], values["unit_cost"], values["expiry_date"], material_id))
        check_low_stock(tx, material_id)
        log_action("UPDATE", "raw_materials", material_id,
                   f"Edited material {old['material_name']}: {describe_changes(old, values)}", db=tx)
    return api_success("Material details were saved.", id=material_id)


@bp.route("/api/inventory/<int:material_id>", methods=["DELETE"])
@role_required(*DELETE_ROLES)
def delete_material(material_id):
    db = get_db()
    material = db.execute("SELECT material_name FROM raw_materials WHERE material_id = %s", (material_id,)).fetchone()
    if material is None:
        return api_error("That material does not exist.", 404)
    used = db.execute("SELECT COUNT(*) FROM batch_materials WHERE material_id = %s", (material_id,)).fetchone()[0]
    consumed = db.execute(
        "SELECT COUNT(*) FROM material_transactions WHERE material_id = %s AND transaction_type = 'CONSUMPTION'",
        (material_id,)).fetchone()[0]
    if used or consumed:
        return api_error(f"{material['material_name']} cannot be deleted because it has been used in production "
                         f"or consumed. Its stock history is kept for traceability.", 409)
    with transaction() as tx:
        tx.execute("DELETE FROM alerts WHERE related_table = 'raw_materials' AND related_id = %s", (material_id,))
        tx.execute("DELETE FROM raw_materials WHERE material_id = %s", (material_id,))   # its history rows go with it
        log_action("DELETE", "raw_materials", material_id, f"Deleted material {material['material_name']}", db=tx)
    return api_success(f"Material “{material['material_name']}” was deleted.")


# ---------------------------------------------------------------------
# API: stock movements
# ---------------------------------------------------------------------
@bp.route("/api/inventory/<int:material_id>/receive", methods=["POST"])
@role_required(*WRITE_ROLES)
def receive_stock(material_id):
    db = get_db()
    material = get_material(db, material_id)
    if material is None:
        return api_error("That material does not exist.", 404)
    data = get_payload()
    v = Validator(data)
    quantity = v.number("quantity", "Quantity received", positive=True, max_value=MAX_QTY)
    supplier_id = v.record_id("supplier_id", "Supplier", db, "suppliers", "supplier_id", required=False)
    received = v.date("transaction_date", "Received date", required=False, not_after=today_str())
    note = v.text("note", "Reference / note", required=False, max_len=200)
    expiry = v.date("expiry_date", "New expiry date", required=False)
    cost = v.number("unit_cost", "Unit cost", required=False, max_value=MAX_QTY)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    supplier_id = supplier_id or material["supplier_id"]
    try:
        with transaction() as tx:
            balance = post_stock_movement(tx, material_id, quantity, "RECEIPT", supplier_id=supplier_id,
                                          note=note, when=stamp_for(received))
            if expiry:
                tx.execute("UPDATE raw_materials SET expiry_date = %s WHERE material_id = %s", (expiry, material_id))
            if cost is not None:
                tx.execute("UPDATE raw_materials SET unit_cost = %s WHERE material_id = %s", (cost, material_id))
            log_action("UPDATE", "raw_materials", material_id,
                       f"Received {fmt_qty(quantity)} {material['unit']} of {material['material_name']} "
                       f"(stock now {fmt_qty(balance)})", db=tx)
    except StockError as exc:
        return stock_error(exc)
    return api_success(f"Received {fmt_qty(quantity)} {material['unit']} of {material['material_name']}. "
                       f"Stock is now {fmt_qty(balance)} {material['unit']}.", balance=balance)


@bp.route("/api/inventory/<int:material_id>/consume", methods=["POST"])
@role_required(*WRITE_ROLES)
def consume_stock(material_id):
    db = get_db()
    material = get_material(db, material_id)
    if material is None:
        return api_error("That material does not exist.", 404)
    v = Validator(get_payload())
    quantity = v.number("quantity", "Quantity used", positive=True, max_value=MAX_QTY)
    used_on = v.date("transaction_date", "Date", required=False, not_after=today_str())
    note = v.text("note", "Reason / note", max_len=200)       # required: why was it used?
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    try:
        with transaction() as tx:
            balance = post_stock_movement(tx, material_id, -quantity, "CONSUMPTION", note=note, when=stamp_for(used_on))
            log_action("UPDATE", "raw_materials", material_id,
                       f"Consumed {fmt_qty(quantity)} {material['unit']} of {material['material_name']} "
                       f"({note}); stock now {fmt_qty(balance)}", db=tx)
    except StockError as exc:
        return stock_error(exc)
    return api_success(f"Recorded use of {fmt_qty(quantity)} {material['unit']} of {material['material_name']}. "
                       f"Stock is now {fmt_qty(balance)} {material['unit']}.", balance=balance)


@bp.route("/api/inventory/<int:material_id>/adjust", methods=["POST"])
@role_required(*WRITE_ROLES)
def adjust_stock(material_id):
    db = get_db()
    material = get_material(db, material_id)
    if material is None:
        return api_error("That material does not exist.", 404)
    v = Validator(get_payload())
    new_quantity = v.number("new_quantity", "Counted stock level", max_value=MAX_QTY)
    note = v.text("note", "Reason", max_len=200)
    if v.ok and round(new_quantity - material["quantity"], 4) == 0:
        v.add_error("new_quantity", "The counted stock level is the same as the current stock - nothing to adjust.")
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    change = round(new_quantity - material["quantity"], 4)
    try:
        with transaction() as tx:
            balance = post_stock_movement(tx, material_id, change, "ADJUSTMENT", note=note)
            log_action("UPDATE", "raw_materials", material_id,
                       f"Stock of {material['material_name']} adjusted from {fmt_qty(material['quantity'])} "
                       f"to {fmt_qty(balance)} {material['unit']} ({note})", db=tx)
    except StockError as exc:
        return stock_error(exc)
    return api_success(f"Stock of {material['material_name']} is now {fmt_qty(balance)} {material['unit']}.", balance=balance)
