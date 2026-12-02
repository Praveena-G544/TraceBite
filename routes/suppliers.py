"""
routes/suppliers.py
-------------------
Module 3: Supplier Management

  GET    /suppliers            list + search (?q=...)
  GET    /suppliers/<id>       details, materials supplied, recent deliveries
  POST   /api/suppliers        add
  PUT    /api/suppliers/<id>   edit
  DELETE /api/suppliers/<id>   delete (only when no material is linked to the supplier)

Only owner may add / edit / delete; production_supervisor may view.

Depends on: utils/validators.py, utils/audit.py, utils/auth.py, utils/helpers.py,
            templates/suppliers.html, templates/supplier_detail.html, static/js/crud.js
"""

from flask import Blueprint, abort, render_template, request

from database.db import get_db, transaction
from utils.audit import describe_changes, log_action
from utils.auth import role_required
from utils.helpers import api_error, api_success, get_payload, rows_to_dicts
from utils.validators import Validator

bp = Blueprint("suppliers", __name__)
READ_ROLES = ("production_supervisor", "owner")
WRITE_ROLES = ("owner",)


def _validate(db, data, supplier_id=None):
    v = Validator(data)
    values = {
        "supplier_name": v.text("supplier_name", "Supplier name", max_len=120),
        "contact_number": v.phone("contact_number", "Contact number"),
        "email": v.email("email", "Email", required=False),
        "address": v.text("address", "Address", required=False, max_len=300),
        "supplied_material_details": v.text("supplied_material_details", "Supplied material details",
                                            required=False, max_len=500),
    }
    if values["supplier_name"]:
        clash = db.execute(
            "SELECT 1 FROM suppliers WHERE LOWER(supplier_name) = LOWER(%s) AND supplier_id <> %s",
            (values["supplier_name"], supplier_id or 0)).fetchone()
        if clash:
            v.add_error("supplier_name", "A supplier with this name already exists.")
    if values["email"]:
        clash = db.execute(
            "SELECT 1 FROM suppliers WHERE LOWER(email) = %s AND supplier_id <> %s",
            (values["email"], supplier_id or 0)).fetchone()
        if clash:
            v.add_error("email", "Another supplier already uses this email address.")
    return v, values


@bp.route("/suppliers")
@role_required(*READ_ROLES)
def supplier_list():
    q = request.args.get("q", "").strip()
    sql = """SELECT s.supplier_id AS id, s.*,
                    (SELECT COUNT(*) FROM raw_materials m WHERE m.supplier_id = s.supplier_id) AS material_count
             FROM suppliers s"""
    params = []
    if q:
        like = f"%{q.lower()}%"
        sql += """ WHERE LOWER(s.supplier_name) LIKE %s OR s.contact_number LIKE %s
                   OR LOWER(COALESCE(s.email, '')) LIKE %s OR LOWER(COALESCE(s.supplied_material_details, '')) LIKE %s
                   OR LOWER('S-' || LPAD(s.supplier_id::text, 3, '0')) LIKE %s"""
        params = [like, f"%{q}%", like, like, like]
    sql += " ORDER BY LOWER(s.supplier_name), s.supplier_name"
    return render_template("suppliers.html", suppliers=rows_to_dicts(get_db().execute(sql, params)), q=q)


@bp.route("/suppliers/<int:supplier_id>")
@role_required(*READ_ROLES)
def supplier_detail(supplier_id):
    db = get_db()
    supplier = db.execute("SELECT supplier_id AS id, * FROM suppliers WHERE supplier_id = %s", (supplier_id,)).fetchone()
    if supplier is None:
        abort(404, "That supplier does not exist.")
    materials = db.execute(
        """SELECT material_id, material_name, category, quantity, unit, min_stock_level, unit_cost, expiry_date
           FROM raw_materials WHERE supplier_id = %s ORDER BY LOWER(material_name), material_name""", (supplier_id,)).fetchall()
    deliveries = db.execute(
        """SELECT t.transaction_date, t.quantity_change, t.reference_note, m.material_name, m.unit, m.material_id
           FROM material_transactions t JOIN raw_materials m ON m.material_id = t.material_id
           WHERE t.supplier_id = %s AND t.transaction_type = 'RECEIPT'
           ORDER BY t.transaction_date DESC, t.transaction_id DESC LIMIT 15""", (supplier_id,)).fetchall()
    return render_template("supplier_detail.html", supplier=dict(supplier), materials=materials, deliveries=deliveries)


@bp.route("/api/suppliers", methods=["POST"])
@role_required(*WRITE_ROLES)
def create_supplier():
    v, values = _validate(get_db(), get_payload())
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        cur = tx.execute(
            """INSERT INTO suppliers (supplier_name, contact_number, email, address, supplied_material_details)
               VALUES (%s, %s, %s, %s, %s)""",
            (values["supplier_name"], values["contact_number"], values["email"], values["address"],
             values["supplied_material_details"]))
        log_action("CREATE", "suppliers", cur.lastrowid, f"Added supplier {values['supplier_name']}", db=tx)
    return api_success(f"Supplier “{values['supplier_name']}” was added.", 201, id=cur.lastrowid)


@bp.route("/api/suppliers/<int:supplier_id>", methods=["PUT"])
@role_required(*WRITE_ROLES)
def update_supplier(supplier_id):
    db = get_db()
    old = db.execute("SELECT * FROM suppliers WHERE supplier_id = %s", (supplier_id,)).fetchone()
    if old is None:
        return api_error("That supplier does not exist.", 404)
    v, values = _validate(db, get_payload(), supplier_id)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        tx.execute(
            """UPDATE suppliers SET supplier_name = %s, contact_number = %s, email = %s, address = %s,
                      supplied_material_details = %s WHERE supplier_id = %s""",
            (values["supplier_name"], values["contact_number"], values["email"], values["address"],
             values["supplied_material_details"], supplier_id))
        log_action("UPDATE", "suppliers", supplier_id,
                   f"Edited supplier {old['supplier_name']}: {describe_changes(old, values)}", db=tx)
    return api_success("Supplier details were saved.", id=supplier_id)


@bp.route("/api/suppliers/<int:supplier_id>", methods=["DELETE"])
@role_required(*WRITE_ROLES)
def delete_supplier(supplier_id):
    db = get_db()
    supplier = db.execute("SELECT supplier_name FROM suppliers WHERE supplier_id = %s", (supplier_id,)).fetchone()
    if supplier is None:
        return api_error("That supplier does not exist.", 404)
    count = db.execute("SELECT COUNT(*) FROM raw_materials WHERE supplier_id = %s", (supplier_id,)).fetchone()[0]
    if count:
        return api_error(f"{supplier['supplier_name']} cannot be deleted because {count} raw material"
                         f"{'s are' if count != 1 else ' is'} linked to it. Re-assign or remove those materials first.", 409)
    with transaction() as tx:
        tx.execute("DELETE FROM suppliers WHERE supplier_id = %s", (supplier_id,))
        log_action("DELETE", "suppliers", supplier_id, f"Deleted supplier {supplier['supplier_name']}", db=tx)
    return api_success(f"Supplier “{supplier['supplier_name']}” was deleted.")
