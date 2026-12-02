"""
routes/quality.py
-----------------
Module 7: Quality Control

  GET    /quality              inspection history + filters
  POST   /api/quality          record an inspection
  PUT    /api/quality/<id>     edit an inspection
  DELETE /api/quality/<id>     delete an inspection

Quality APPROVAL of a batch is done from the batch page (Production) and is only
possible when the latest result of every required parameter is Pass
(see utils/quality.py). Recording a Fail raises a Critical alert.

This is an internal record-keeping tool, not a legally certified food safety system.
admin, manager and inspector may record inspections.

Depends on: utils/quality.py, utils/validators.py, utils/audit.py,
            templates/quality.html, templates/_quality_modal.html
"""

from datetime import datetime

from flask import Blueprint, g, render_template, request

import config
from database.db import get_db, transaction
from utils.audit import describe_changes, log_action
from utils.auth import role_required
from utils.helpers import api_error, api_success, get_payload, rows_to_dicts, today_str
from utils.orders import sync_order_status
from utils.quality import refresh_quality_status
from utils.validators import Validator

bp = Blueprint("quality", __name__)
QC_ROLES = ("production_supervisor", "owner")


def inspectable_batches(db):
    """Batches that can be inspected (anything that has started production)."""
    return db.execute(
        """SELECT batch_id, batch_code, product_name, status FROM production_batches
           WHERE status <> 'Planned' ORDER BY batch_id DESC""").fetchall()


def users_for_forms(db):
    return db.execute("SELECT user_id, full_name, role FROM users WHERE is_active = 1 ORDER BY full_name").fetchall()


def validate_check(db, data):
    v = Validator(data)
    batch_id = v.record_id("batch_id", "Batch", db, "production_batches", "batch_id")
    inspector_id = v.record_id("inspector_id", "Inspector", db, "users", "user_id")
    date = v.date("inspection_date", "Inspection date", not_after=today_str())
    values = {
        "batch_id": batch_id, "inspector_id": inspector_id, "inspection_date": date,
        "quality_parameter": v.text("quality_parameter", "Quality parameter", max_len=120),
        "expected_value": v.text("expected_value", "Expected value or standard", max_len=200),
        "observed_value": v.text("observed_value", "Observed value", max_len=200),
        "result": v.choice("result", "Result", config.QUALITY_RESULTS),
        "is_required": 0 if str(data.get("is_required", "1")).lower() in ("0", "false", "no", "off") else 1,
        "remarks": v.text("remarks", "Remarks", required=False, max_len=500),
        "corrective_action": v.text("corrective_action", "Corrective action", required=False, max_len=500),
    }
    if v.ok and values["result"] == "Fail" and not values["corrective_action"]:
        v.add_error("corrective_action", "Describe the corrective action for a failed inspection.")
    if v.ok:
        batch = db.execute("SELECT batch_code, status, start_date FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()
        if batch["status"] == "Planned":
            v.add_error("batch_id", "A planned batch has not started production, so it cannot be inspected yet.")
        elif batch["start_date"] and date < batch["start_date"]:
            v.add_error("inspection_date", f"The inspection cannot be before the production start date ({batch['start_date']}).")
    return v, values


def raise_failure_alert(tx, batch_id, values, inspection_id):
    batch = tx.execute("SELECT batch_code FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()
    tx.execute(
        """INSERT INTO alerts (alert_type, severity, message, related_table, related_id, created_at)
           VALUES ('QUALITY_FAILURE', 'Critical', %s, 'quality_checks', %s, %s)""",
        (f"{batch['batch_code']} failed {values['quality_parameter']} (observed {values['observed_value']}, expected {values['expected_value']}).",
         inspection_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))


@bp.route("/quality")
@role_required(*QC_ROLES)
def quality_list():
    db = get_db()
    q = request.args.get("q", "").strip()
    batch = request.args.get("batch", "").strip()
    result = request.args.get("result", "").strip()
    date_from = request.args.get("from", "").strip()
    date_to = request.args.get("to", "").strip()

    where, params = [], []
    if q:
        like = f"%{q.lower()}%"
        where.append("(LOWER(q.quality_parameter) LIKE %s OR LOWER(COALESCE(q.remarks,'')) LIKE %s OR LOWER(COALESCE(q.corrective_action,'')) LIKE %s OR LOWER(b.batch_code) LIKE %s)")
        params += [like] * 4
    if batch.isdigit():
        where.append("q.batch_id = %s")
        params.append(int(batch))
    if result in config.QUALITY_RESULTS:
        where.append("q.result = %s")
        params.append(result)
    if date_from:
        where.append("q.inspection_date >= %s")
        params.append(date_from)
    if date_to:
        where.append("q.inspection_date <= %s")
        params.append(date_to)

    rows = db.execute(
        f"""SELECT q.*, q.inspection_id AS id, b.batch_code, u.full_name AS inspector,
                   CASE WHEN q.result = 'Fail' AND NOT EXISTS (
                       SELECT 1 FROM quality_checks q2 WHERE q2.batch_id = q.batch_id
                         AND LOWER(q2.quality_parameter) = LOWER(q.quality_parameter)
                         AND q2.result = 'Pass' AND q2.inspection_id > q.inspection_id)
                        THEN 1 ELSE 0 END AS unresolved
            FROM quality_checks q JOIN production_batches b ON b.batch_id = q.batch_id
            LEFT JOIN users u ON u.user_id = q.inspector_id
            {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY q.inspection_date DESC, q.inspection_id DESC""", params).fetchall()

    summary = db.execute(
        """SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN result = 'Pass' THEN 1 ELSE 0 END), 0) AS passed,
                  COALESCE(SUM(CASE WHEN result = 'Fail' THEN 1 ELSE 0 END), 0) AS failed
           FROM quality_checks""").fetchone()
    unresolved = db.execute(
        """SELECT COUNT(*) FROM quality_checks q WHERE q.result = 'Fail' AND NOT EXISTS (
               SELECT 1 FROM quality_checks q2 WHERE q2.batch_id = q.batch_id
                 AND LOWER(q2.quality_parameter) = LOWER(q.quality_parameter)
                 AND q2.result = 'Pass' AND q2.inspection_id > q.inspection_id)""").fetchone()[0]
    awaiting = db.execute(
        "SELECT COUNT(*) FROM production_batches WHERE status IN ('In Progress','Completed') AND quality_status = 'Pending'").fetchone()[0]
    return render_template(
        "quality.html", checks=rows_to_dicts(rows), summary=summary, unresolved=unresolved, awaiting=awaiting,
        batches=inspectable_batches(db), users=users_for_forms(db),
        all_batches=db.execute("SELECT batch_id, batch_code FROM production_batches ORDER BY batch_id DESC").fetchall(),
        filters={"q": q, "batch": batch, "result": result, "from": date_from, "to": date_to})


@bp.route("/api/quality", methods=["POST"])
@role_required(*QC_ROLES)
def create_check():
    db = get_db()
    v, values = validate_check(db, get_payload())
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        cur = tx.execute(
            """INSERT INTO quality_checks (batch_id, inspection_date, inspector_id, quality_parameter, expected_value,
                      observed_value, result, is_required, remarks, corrective_action)
               VALUES (%(batch_id)s, %(inspection_date)s, %(inspector_id)s, %(quality_parameter)s, %(expected_value)s,
                       %(observed_value)s, %(result)s, %(is_required)s, %(remarks)s, %(corrective_action)s)""", values)
        if values["result"] == "Fail":
            raise_failure_alert(tx, values["batch_id"], values, cur.lastrowid)
        refresh_quality_status(tx, values["batch_id"])
        sync_order_status(tx, tx.execute("SELECT order_id FROM production_batches WHERE batch_id = %s", (values["batch_id"],)).fetchone()[0])
        log_action("CREATE", "quality_checks", cur.lastrowid,
                   f"{values['result']}: {values['quality_parameter']} on batch #{values['batch_id']} (observed {values['observed_value']})", db=tx)
    return api_success(f"Inspection recorded: {values['result']}.", 201, id=cur.lastrowid)


@bp.route("/api/quality/<int:inspection_id>", methods=["PUT"])
@role_required(*QC_ROLES)
def update_check(inspection_id):
    db = get_db()
    old = db.execute("SELECT * FROM quality_checks WHERE inspection_id = %s", (inspection_id,)).fetchone()
    if old is None:
        return api_error("That inspection does not exist.", 404)
    v, values = validate_check(db, get_payload())
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        tx.execute(
            """UPDATE quality_checks SET batch_id = %(batch_id)s, inspection_date = %(inspection_date)s,
                      inspector_id = %(inspector_id)s, quality_parameter = %(quality_parameter)s,
                      expected_value = %(expected_value)s, observed_value = %(observed_value)s, result = %(result)s,
                      is_required = %(is_required)s, remarks = %(remarks)s, corrective_action = %(corrective_action)s
               WHERE inspection_id = %(id)s""", {**values, "id": inspection_id})
        for batch_id in {old["batch_id"], values["batch_id"]}:
            refresh_quality_status(tx, batch_id)
            sync_order_status(tx, tx.execute("SELECT order_id FROM production_batches WHERE batch_id = %s", (batch_id,)).fetchone()[0])
        log_action("UPDATE", "quality_checks", inspection_id,
                   f"Edited inspection #{inspection_id}: {describe_changes(old, values)}", db=tx)
    return api_success("Inspection was saved.", id=inspection_id)


@bp.route("/api/quality/<int:inspection_id>", methods=["DELETE"])
@role_required("owner")
def delete_check(inspection_id):
    db = get_db()
    old = db.execute("SELECT * FROM quality_checks WHERE inspection_id = %s", (inspection_id,)).fetchone()
    if old is None:
        return api_error("That inspection does not exist.", 404)
    with transaction() as tx:
        tx.execute("DELETE FROM quality_checks WHERE inspection_id = %s", (inspection_id,))
        refresh_quality_status(tx, old["batch_id"])
        sync_order_status(tx, tx.execute("SELECT order_id FROM production_batches WHERE batch_id = %s", (old["batch_id"],)).fetchone()[0])
        log_action("DELETE", "quality_checks", inspection_id,
                   f"Deleted inspection #{inspection_id} ({old['quality_parameter']}: {old['result']})", db=tx)
    return api_success("Inspection was deleted.")
