"""
utils/inventory.py
------------------
THE ONE PLACE where raw-material stock changes.

Every receipt, consumption or correction goes through post_stock_movement(),
which (inside the caller's transaction):
  1. refuses to let stock go below zero,
  2. updates raw_materials.quantity,
  3. writes a row to material_transactions (full stock history),
  4. raises or clears the LOW_STOCK alert.

The Production module (next batch) uses the same function, so inventory
can never get out of step with its history.

Depends on: utils/helpers.py (formatting), utils/auth data in flask.g
"""

from datetime import datetime

from flask import g

from utils.helpers import fmt_qty


class StockError(Exception):
    """Raised when a movement is not allowed (e.g. not enough stock)."""


def now_stamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def stamp_for(date_text):
    """'2026-11-21' -> '2026-11-21 14:05:09' (chosen date + current time)."""
    if not date_text:
        return now_stamp()
    return f"{date_text} {datetime.now().strftime('%H:%M:%S')}"


def post_stock_movement(db, material_id, change, txn_type, *, supplier_id=None,
                        batch_id=None, note=None, when=None):
    """Add (+) or remove (-) stock and record it. Returns the new stock level.

    Call this INSIDE `with transaction() as db:` so the stock update, the
    history row and the audit log are saved together or not at all.
    """
    material = db.execute(
        "SELECT material_name, quantity, unit FROM raw_materials WHERE material_id = %s",
        (material_id,)).fetchone()
    if material is None:
        raise StockError("The selected material does not exist.")
    if change == 0:
        raise StockError("The quantity change cannot be zero.")

    new_quantity = round(material["quantity"] + change, 4)
    if new_quantity < 0:
        raise StockError(
            f"Not enough {material['material_name']}: {fmt_qty(material['quantity'])} {material['unit']} "
            f"in stock, but {fmt_qty(abs(change))} {material['unit']} was requested.")

    user = g.get("user")
    db.execute("UPDATE raw_materials SET quantity = %s WHERE material_id = %s", (new_quantity, material_id))
    db.execute(
        """INSERT INTO material_transactions
             (material_id, transaction_type, quantity_change, balance_after, transaction_date,
              supplier_id, batch_id, reference_note, performed_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (material_id, txn_type, round(change, 4), new_quantity, when or now_stamp(),
         supplier_id, batch_id, note, user["user_id"] if user else None))
    check_low_stock(db, material_id)
    return new_quantity


def check_low_stock(db, material_id):
    """Create an unread LOW_STOCK alert when stock < minimum; clear it when stock recovers."""
    m = db.execute(
        "SELECT material_name, quantity, unit, min_stock_level FROM raw_materials WHERE material_id = %s",
        (material_id,)).fetchone()
    if m is None:
        return
    if m["min_stock_level"] > 0 and m["quantity"] < m["min_stock_level"]:
        already = db.execute(
            """SELECT 1 FROM alerts WHERE alert_type = 'LOW_STOCK' AND related_table = 'raw_materials'
               AND related_id = %s AND is_read = 0""", (material_id,)).fetchone()
        if not already:
            severity = "Critical" if m["quantity"] <= 0 else "Warning"
            db.execute(
                """INSERT INTO alerts (alert_type, severity, message, related_table, related_id, created_at)
                   VALUES ('LOW_STOCK', %s, %s, 'raw_materials', %s, %s)""",
                (severity,
                 f"{m['material_name']} is below minimum stock ({fmt_qty(m['quantity'])} {m['unit']} left, "
                 f"minimum {fmt_qty(m['min_stock_level'])} {m['unit']}).",
                 material_id, now_stamp()))
    else:
        db.execute(
            """UPDATE alerts SET is_read = 1 WHERE alert_type = 'LOW_STOCK'
               AND related_table = 'raw_materials' AND related_id = %s AND is_read = 0""", (material_id,))
