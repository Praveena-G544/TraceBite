"""
utils/orders.py
---------------
Rules that connect customer orders with production.

  order_item_progress()  how much of each ordered product is planned / ready
  sync_order_status()    moves an order forward/backward automatically when its
                         batches change (Pending/Confirmed -> In Production -> Completed -> Dispatched -> Delivered)

An order counts as "Completed" when, for EVERY product line, the batches that are
Completed AND quality-approved produced at least the ordered quantity.
Dispatch status also counts: some goods shipped -> Dispatched; everything delivered -> Delivered;
if all shipments are returned the order goes back to Completed / In Production.
Cancelled orders are never touched here.

Depends on: utils/audit.py
"""

from datetime import datetime

from utils.audit import log_action


def order_item_progress(db, order_id):
    """One row per product line with planned and ready (completed + approved) quantities."""
    return db.execute(
        """SELECT i.item_id, i.product_name, i.quantity, i.unit, i.unit_price, i.line_total,
                  COALESCE((SELECT SUM(b.planned_quantity) FROM production_batches b
                            WHERE b.order_item_id = i.item_id AND b.status <> 'Rejected'), 0) AS planned,
                  COALESCE((SELECT SUM(b.actual_quantity) FROM production_batches b
                            WHERE b.order_item_id = i.item_id AND b.status = 'Completed'
                              AND b.quality_status = 'Approved'), 0) AS ready
           FROM order_items i WHERE i.order_id = %s ORDER BY i.item_id""", (order_id,)).fetchall()


def sync_order_status(db, order_id):
    """Recalculate the order status from its batches. Returns the (possibly new) status."""
    order = db.execute("SELECT order_number, status FROM customer_orders WHERE order_id = %s", (order_id,)).fetchone()
    if order is None:
        return None
    status = order["status"]
    if status == "Cancelled":
        return status

    started = db.execute(
        "SELECT COUNT(*) FROM production_batches WHERE order_id = %s AND status IN ('In Progress', 'Completed')",
        (order_id,)).fetchone()[0]
    shipped, delivered = db.execute(
        """SELECT COALESCE(SUM(CASE WHEN status IN ('Dispatched','In Transit','Delivered') THEN quantity END), 0),
                  COALESCE(SUM(CASE WHEN status = 'Delivered' THEN quantity END), 0)
           FROM dispatches WHERE order_id = %s""", (order_id,)).fetchone()
    ordered = db.execute("SELECT COALESCE(SUM(quantity), 0) FROM order_items WHERE order_id = %s", (order_id,)).fetchone()[0]

    if status in ("Pending", "Confirmed") and (started or shipped):
        status = "In Production"
    if status in ("In Production", "Completed", "Dispatched", "Delivered"):
        if shipped > 0:
            status = "Delivered" if delivered >= ordered - 1e-9 else "Dispatched"
        else:
            items = order_item_progress(db, order_id)
            all_ready = bool(items) and all(i["ready"] >= i["quantity"] - 1e-9 for i in items)
            status = "Completed" if all_ready else "In Production"

    if status != order["status"]:
        db.execute("UPDATE customer_orders SET status = %s, updated_at = %s WHERE order_id = %s",
                   (status, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), order_id))
        log_action("STATUS_CHANGE", "customer_orders", order_id,
                   f"{order['order_number']} changed from {order['status']} to {status} (automatic update from production / dispatch)", db=db)
    return status
