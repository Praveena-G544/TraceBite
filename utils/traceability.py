"""
utils/traceability.py
---------------------
Builds the complete journey of ONE customer order from the database:

    Customer order -> Production batch(es) -> Raw materials used -> Supplier(s)
        -> Quality inspections -> Invoice -> Dispatch(es) -> Payment(s)

plus the order history (key dates), the inventory movements of every batch and the
audit-log activity of every record that belongs to the order.

Also provides the reverse trace for one raw material ("where was it used and which
customers received those products?") - the starting point of a recall check.

Everything is read with plain SELECT statements, so data changed manually in VS Code
shows up here too.

Depends on: utils/orders.py, utils/quality.py, utils/helpers.py
"""

from utils.helpers import rows_to_dicts, today_str
from utils.orders import order_item_progress
from utils.quality import batch_quality_summary


def order_trace(db, order_id):
    order = db.execute(
        """SELECT o.*, c.customer_id, c.customer_name, c.contact_number, c.email, c.address
           FROM customer_orders o JOIN customers c ON c.customer_id = o.customer_id
           WHERE o.order_id = %s""", (order_id,)).fetchone()
    if order is None:
        return None

    items = rows_to_dicts(order_item_progress(db, order_id))
    related = [("customer_orders", order_id)]                       # records whose audit log we collect
    batches = []

    for b in db.execute("SELECT * FROM production_batches WHERE order_id = %s ORDER BY batch_id", (order_id,)).fetchall():
        related += [("production_batches", b["batch_id"]), ("batch_materials", b["batch_id"])]

        materials = []
        for m in db.execute(
                """SELECT bm.material_id, bm.quantity_used, bm.recorded_at, m.material_name, m.unit, m.unit_cost,
                          m.supplier_id, s.supplier_name, s.contact_number, s.email
                   FROM batch_materials bm JOIN raw_materials m ON m.material_id = bm.material_id
                   LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
                   WHERE bm.batch_id = %s ORDER BY LOWER(m.material_name), m.material_name""", (b["batch_id"],)).fetchall():
            receipts = db.execute(
                """SELECT t.transaction_date, t.quantity_change, t.reference_note, s.supplier_name
                   FROM material_transactions t LEFT JOIN suppliers s ON s.supplier_id = t.supplier_id
                   WHERE t.material_id = %s AND t.transaction_type = 'RECEIPT' AND substr(t.transaction_date, 1, 10) <= %s
                   ORDER BY t.transaction_date DESC, t.transaction_id DESC LIMIT 3""",
                (m["material_id"], (m["recorded_at"] or today_str())[:10])).fetchall()
            item = dict(m)
            item["receipts"] = rows_to_dicts(receipts)             # deliveries that could have supplied this batch
            materials.append(item)

        movements = db.execute(
            """SELECT t.transaction_date, t.transaction_type, t.quantity_change, t.balance_after, t.reference_note,
                      m.material_name, m.unit, u.full_name
               FROM material_transactions t JOIN raw_materials m ON m.material_id = t.material_id
               LEFT JOIN users u ON u.user_id = t.performed_by
               WHERE t.batch_id = %s ORDER BY t.transaction_date, t.transaction_id""", (b["batch_id"],)).fetchall()

        checks = db.execute(
            """SELECT q.*, u.full_name FROM quality_checks q LEFT JOIN users u ON u.user_id = q.inspector_id
               WHERE q.batch_id = %s ORDER BY q.inspection_date, q.inspection_id""", (b["batch_id"],)).fetchall()
        related += [("quality_checks", c["inspection_id"]) for c in checks]

        batch = dict(b)
        batch.update(materials=materials, movements=rows_to_dicts(movements), checks=rows_to_dicts(checks),
                     qc=batch_quality_summary(db, b["batch_id"]),
                     material_cost=sum(m["quantity_used"] * m["unit_cost"] for m in materials))
        batches.append(batch)

    invoice = db.execute("SELECT * FROM invoices WHERE order_id = %s", (order_id,)).fetchone()
    invoice_items, payments = [], []
    if invoice:
        related.append(("invoices", invoice["invoice_id"]))
        invoice_items = rows_to_dicts(db.execute("SELECT * FROM invoice_items WHERE invoice_id = %s ORDER BY invoice_item_id",
                                                 (invoice["invoice_id"],)))
        payments = rows_to_dicts(db.execute(
            """SELECT p.*, u.full_name FROM payments p LEFT JOIN users u ON u.user_id = p.recorded_by
               WHERE p.invoice_id = %s ORDER BY p.payment_date, p.payment_id""", (invoice["invoice_id"],)))
        related += [("payments", p["payment_id"]) for p in payments]
    paid = round(sum(p["amount"] for p in payments), 2)

    dispatches = rows_to_dicts(db.execute(
        """SELECT d.*, b.batch_code FROM dispatches d JOIN production_batches b ON b.batch_id = d.batch_id
           WHERE d.order_id = %s ORDER BY d.dispatch_date, d.dispatch_id""", (order_id,)))
    related += [("dispatches", d["dispatch_id"]) for d in dispatches]

    return {
        "order": dict(order), "items": items, "batches": batches,
        "invoice": dict(invoice) if invoice else None, "invoice_items": invoice_items,
        "payments": payments, "paid": paid,
        "balance": round(invoice["total_amount"] - paid, 2) if invoice else None,
        "dispatches": dispatches,
        "history": order_history(order, batches, invoice, payments, dispatches),
        "activity": activity_for(db, related),
        "suppliers": distinct_suppliers(batches),
    }


def distinct_suppliers(batches):
    seen = {}
    for b in batches:
        for m in b["materials"]:
            if m["supplier_id"] and m["supplier_id"] not in seen:
                seen[m["supplier_id"]] = {"supplier_id": m["supplier_id"], "supplier_name": m["supplier_name"],
                                          "contact_number": m["contact_number"], "email": m["email"], "materials": []}
            if m["supplier_id"]:
                seen[m["supplier_id"]]["materials"].append(m["material_name"])
    return list(seen.values())


def order_history(order, batches, invoice, payments, dispatches):
    """Key events in date order (built from the dates stored in each table)."""
    events = [(order["order_date"], "Order", f"Order {order['order_number']} placed by {order['customer_name']}")]
    for b in batches:
        if b["start_date"]:
            events.append((b["start_date"], "Production", f"{b['batch_code']} started ({b['product_name']})"))
        for c in b["checks"]:
            events.append((c["inspection_date"], "Quality",
                           f"{b['batch_code']}: {c['quality_parameter']} - {c['result']} (observed {c['observed_value']})"))
        if b["completion_date"]:
            events.append((b["completion_date"], "Production", f"{b['batch_code']} {b['status'].lower()} - produced {b['actual_quantity']:g}"))
    if invoice:
        events.append((invoice["invoice_date"], "Invoice", f"{invoice['invoice_number']} issued for {invoice['total_amount']:,.2f}"))
    for d in dispatches:
        events.append((d["dispatch_date"], "Dispatch", f"{d['dispatch_number']}: {d['quantity']:g} from {d['batch_code']} ({d['status']})"))
        if d["delivered_date"]:
            events.append((d["delivered_date"], "Dispatch", f"{d['dispatch_number']} delivered"))
    for p in payments:
        events.append((p["payment_date"], "Payment", f"{p['amount']:,.2f} received by {p['payment_method']}"
                       + (f" (ref {p['reference_number']})" if p["reference_number"] else "")))
    events.sort(key=lambda e: e[0])                                 # stable: same-day events keep their order
    return [{"date": d, "area": a, "text": t} for d, a, t in events]


def activity_for(db, related):
    """Audit-log lines for every record that belongs to the order."""
    if not related:
        return []
    clause = " OR ".join("(table_name = %s AND record_id = %s)" for _ in related)
    params = [value for pair in related for value in pair]
    return rows_to_dicts(db.execute(
        f"""SELECT log_time, actor, action, table_name, record_id, details FROM audit_logs
            WHERE {clause} ORDER BY log_time, log_id""", params))


def material_trace(db, material_id, date_from=None, date_to=None):
    """Where was this material used, and which customers received products made with it?"""
    material = db.execute(
        """SELECT m.*, s.supplier_name, s.contact_number, s.email FROM raw_materials m
           LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id WHERE m.material_id = %s""", (material_id,)).fetchone()
    if material is None:
        return None
    where, params = ["bm.material_id = %s"], [material_id]
    if date_from:
        where.append("COALESCE(b.start_date, substr(bm.recorded_at, 1, 10)) >= %s")
        params.append(date_from)
    if date_to:
        where.append("COALESCE(b.start_date, substr(bm.recorded_at, 1, 10)) <= %s")
        params.append(date_to)
    uses = rows_to_dicts(db.execute(
        f"""SELECT bm.quantity_used, b.batch_id, b.batch_code, b.product_name, b.status, b.quality_status, b.start_date,
                   b.completion_date, b.actual_quantity, o.order_id, o.order_number, o.status AS order_status,
                   c.customer_id, c.customer_name, c.contact_number,
                   COALESCE((SELECT SUM(d.quantity) FROM dispatches d WHERE d.batch_id = b.batch_id AND d.status <> 'Returned'), 0) AS dispatched
            FROM batch_materials bm JOIN production_batches b ON b.batch_id = bm.batch_id
            JOIN customer_orders o ON o.order_id = b.order_id JOIN customers c ON c.customer_id = o.customer_id
            WHERE {' AND '.join(where)} ORDER BY COALESCE(b.start_date, bm.recorded_at), b.batch_id""", params))
    receipts = rows_to_dicts(db.execute(
        """SELECT t.transaction_date, t.quantity_change, t.balance_after, t.reference_note, s.supplier_name
           FROM material_transactions t LEFT JOIN suppliers s ON s.supplier_id = t.supplier_id
           WHERE t.material_id = %s AND t.transaction_type = 'RECEIPT' ORDER BY t.transaction_date DESC, t.transaction_id DESC""",
        (material_id,)))
    customers = {}
    for u in uses:
        entry = customers.setdefault(u["customer_id"], {"customer_id": u["customer_id"], "customer_name": u["customer_name"],
                                                        "contact_number": u["contact_number"], "dispatched": 0, "orders": set()})
        entry["dispatched"] += u["dispatched"]
        entry["orders"].add(u["order_number"])
    affected = [{**c, "orders": sorted(c["orders"])} for c in customers.values()]
    return {"material": dict(material), "uses": uses, "receipts": receipts, "customers": affected,
            "total_used": sum(u["quantity_used"] for u in uses)}
