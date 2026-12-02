"""
utils/quality.py
----------------
Quality rules shared by the Production and Quality Control modules.

A batch may be QUALITY-APPROVED only when:
  * at least one REQUIRED inspection exists, and
  * for every required quality parameter, the LATEST inspection result is Pass.
(A failed check that was corrected and re-tested with a Pass counts as resolved.)

This is an internal record-keeping rule, not a legal food-safety certification.

Depends on: utils/audit.py
"""

from utils.audit import log_action


def batch_quality_summary(db, batch_id):
    """Latest result per required parameter + whether the batch may be approved."""
    rows = db.execute(
        """SELECT inspection_id, quality_parameter, result, inspection_date
           FROM quality_checks WHERE batch_id = %s AND is_required = 1
           ORDER BY inspection_date, inspection_id""", (batch_id,)).fetchall()
    latest = {}
    for row in rows:                                   # later rows replace earlier ones
        latest[row["quality_parameter"].strip().lower()] = row
    params = [{"parameter": r["quality_parameter"], "result": r["result"]} for r in latest.values()]
    failed = [p["parameter"] for p in params if p["result"] == "Fail"]
    passed = len(params) - len(failed)
    if not params:
        message = "No required quality check has been recorded yet."
    elif failed:
        message = "Required check not passed: " + ", ".join(failed) + "."
    else:
        message = "All required checks have passed."
    return {"params": params, "total": len(params), "passed": passed, "failed": failed,
            "ready": bool(params) and not failed, "message": message}


def refresh_quality_status(db, batch_id):
    """After an inspection is added/edited/deleted: an Approved batch whose
    required checks no longer all pass goes back to 'Pending' approval."""
    batch = db.execute("SELECT batch_code, quality_status FROM production_batches WHERE batch_id = %s",
                       (batch_id,)).fetchone()
    if batch is None or batch["quality_status"] != "Approved":
        return
    if not batch_quality_summary(db, batch_id)["ready"]:
        db.execute("UPDATE production_batches SET quality_status = 'Pending' WHERE batch_id = %s", (batch_id,))
        log_action("STATUS_CHANGE", "production_batches", batch_id,
                   f"{batch['batch_code']} quality approval withdrawn: required checks no longer all pass", db=db)
