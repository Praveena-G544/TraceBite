"""
utils/report_builders.py
------------------------
One function per report. Each returns a plain dict that templates/report.html shows
(and that the CSV export writes), so a new report only needs a new function here:

    {"columns": [{"key", "label", "kind", "link"?}],   kind: text | int | qty | money | pct | days | date | badge
     "rows":    [{...}],
     "summary": [{"label", "value", "kind"}],
     "chart":   {"type": "bar|doughnut|line", "labels": [...], "datasets": [{"label", "data"}], ...} or None}

All numbers come from SQL queries - nothing is hardcoded.  Dates are filtered with
?from=YYYY-MM-DD&to=YYYY-MM-DD (empty = no limit).

Depends on: utils/billing.py, utils/helpers.py
"""

from datetime import date, datetime

from utils.billing import sync_invoice_statuses
from utils.helpers import today_str


def date_clause(column, date_from, date_to):
    """SQL fragment + parameters limiting a date column to the chosen range."""
    parts, params = [], []
    if date_from:
        parts.append(f"{column} >= %s")
        params.append(date_from)
    if date_to:
        parts.append(f"{column} <= %s")
        params.append(date_to)
    return (" AND ".join(parts) if parts else "1 = 1"), params


def days_between(start, end):
    try:
        return (datetime.strptime(end, "%Y-%m-%d") - datetime.strptime(start, "%Y-%m-%d")).days
    except (TypeError, ValueError):
        return None


def pct(part, whole):
    return round(part * 100.0 / whole, 1) if whole else None


# ---------------------------------------------------------------------
# Accountant / Auditor core reports: Monthly sales, GST, Stock, Purchase, Collection, Outstanding
# ---------------------------------------------------------------------
def monthly_sales(db, date_from, date_to):
    o_where, o_params = date_clause("o.order_date", date_from, date_to)
    i_where, i_params = date_clause("i.invoice_date", date_from, date_to)
    p_where, p_params = date_clause("p.payment_date", date_from, date_to)

    orders_by_m = {
        r["month"]: r for r in db.execute(
            f"""SELECT substr(o.order_date, 1, 7) AS month, COUNT(*) AS orders,
                       COALESCE(SUM(CASE WHEN o.status <> 'Cancelled' THEN o.total_amount END), 0) AS order_value
                FROM customer_orders o WHERE {o_where} GROUP BY month""", o_params)
    }
    inv_by_m = {
        r["month"]: r for r in db.execute(
            f"""SELECT substr(i.invoice_date, 1, 7) AS month, COUNT(*) AS invoices,
                       COALESCE(SUM(i.subtotal), 0) AS taxable,
                       COALESCE(SUM(i.tax_amount), 0) AS gst,
                       COALESCE(SUM(i.total_amount), 0) AS billed
                FROM invoices i WHERE {i_where} GROUP BY month""", i_params)
    }
    pay_by_m = {
        r["month"]: r["collected"] for r in db.execute(
            f"""SELECT substr(p.payment_date, 1, 7) AS month, COALESCE(SUM(p.amount), 0) AS collected
                FROM payments p WHERE {p_where} GROUP BY month""", p_params)
    }
    months = sorted(set(orders_by_m) | set(inv_by_m) | set(pay_by_m))
    rows = []
    for m in months:
        o = orders_by_m.get(m)
        i = inv_by_m.get(m)
        rows.append({
            "month": m,
            "orders": o["orders"] if o else 0,
            "order_value": round(o["order_value"], 2) if o else 0.0,
            "invoices": i["invoices"] if i else 0,
            "taxable": round(i["taxable"], 2) if i else 0.0,
            "gst": round(i["gst"], 2) if i else 0.0,
            "billed": round(i["billed"], 2) if i else 0.0,
            "collected": round(pay_by_m.get(m, 0.0), 2),
        })
    return {
        "columns": [
            {"key": "month", "label": "Month", "kind": "text"},
            {"key": "orders", "label": "Orders", "kind": "int"},
            {"key": "order_value", "label": "Order value", "kind": "money"},
            {"key": "invoices", "label": "Invoices", "kind": "int"},
            {"key": "taxable", "label": "Taxable sales", "kind": "money"},
            {"key": "gst", "label": "GST", "kind": "money"},
            {"key": "billed", "label": "Total billed", "kind": "money"},
            {"key": "collected", "label": "Collected", "kind": "money"},
        ],
        "rows": rows,
        "summary": [
            {"label": "Orders", "value": sum(r["orders"] for r in rows), "kind": "int"},
            {"label": "Taxable sales", "value": sum(r["taxable"] for r in rows), "kind": "money"},
            {"label": "Total GST", "value": sum(r["gst"] for r in rows), "kind": "money"},
            {"label": "Total billed", "value": sum(r["billed"] for r in rows), "kind": "money"},
            {"label": "Collected", "value": sum(r["collected"] for r in rows), "kind": "money"},
        ],
        "chart": {"type": "bar", "labels": months, "yTitle": "Amount",
                  "datasets": [{"label": "Total billed", "data": [r["billed"] for r in rows]},
                               {"label": "Collected", "data": [r["collected"] for r in rows]}]},
    }


def gst_report(db, date_from, date_to):
    sync_invoice_statuses(db)
    where, params = date_clause("i.invoice_date", date_from, date_to)
    rows = []
    for r in db.execute(
            f"""SELECT i.invoice_id, i.invoice_number, i.invoice_date, o.order_number, c.customer_name,
                       i.subtotal, i.tax_rate, i.tax_amount, i.total_amount, i.status
                FROM invoices i
                JOIN customer_orders o ON o.order_id = i.order_id
                JOIN customers c ON c.customer_id = o.customer_id
                WHERE {where} ORDER BY i.invoice_date DESC, i.invoice_id DESC""", params):
        rows.append({**dict(r), "invoice_url": f"/invoices/{r['invoice_id']}"})
    by_rate = {}
    for r in rows:
        label = f"{r['tax_rate']:g}% GST"
        by_rate[label] = round(by_rate.get(label, 0.0) + r["tax_amount"], 2)
    return {
        "columns": [
            {"key": "invoice_number", "label": "Invoice", "kind": "text", "link": "invoice_url"},
            {"key": "invoice_date", "label": "Invoice date", "kind": "date"},
            {"key": "order_number", "label": "Order", "kind": "text"},
            {"key": "customer_name", "label": "Customer", "kind": "text"},
            {"key": "subtotal", "label": "Taxable value", "kind": "money"},
            {"key": "tax_rate", "label": "GST %", "kind": "pct"},
            {"key": "tax_amount", "label": "GST amount", "kind": "money"},
            {"key": "total_amount", "label": "Invoice total", "kind": "money"},
            {"key": "status", "label": "Status", "kind": "badge"},
        ],
        "rows": rows,
        "summary": [
            {"label": "Invoices", "value": len(rows), "kind": "int"},
            {"label": "Taxable value", "value": sum(r["subtotal"] for r in rows), "kind": "money"},
            {"label": "Total GST", "value": sum(r["tax_amount"] for r in rows), "kind": "money"},
            {"label": "Gross billed", "value": sum(r["total_amount"] for r in rows), "kind": "money"},
        ],
        "chart": {"type": "bar", "labels": list(by_rate), "yTitle": "GST amount",
                  "datasets": [{"label": "GST billed", "data": list(by_rate.values())}]},
    }


def stock_report(db, date_from, date_to):
    where, params = date_clause("substr(t.transaction_date, 1, 10)", date_from, date_to)
    rows = []
    for r in db.execute(
            f"""SELECT m.material_id, m.material_name, m.category, m.unit, m.quantity AS stock,
                       m.min_stock_level, m.unit_cost, s.supplier_name,
                       COALESCE(SUM(CASE WHEN t.transaction_type = 'RECEIPT' THEN t.quantity_change END), 0) AS received,
                       COALESCE(SUM(CASE WHEN t.transaction_type = 'CONSUMPTION' THEN -t.quantity_change END), 0) AS consumed
                FROM raw_materials m
                LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
                LEFT JOIN material_transactions t ON t.material_id = m.material_id AND {where}
                GROUP BY m.material_id, m.material_name, m.category, m.unit, m.quantity, m.min_stock_level, m.unit_cost, s.supplier_name
                ORDER BY LOWER(m.material_name), m.material_name""", params):
        stock_val = round(r["stock"] * r["unit_cost"], 2)
        state = "Low" if r["stock"] < r["min_stock_level"] else ("Watch" if r["min_stock_level"] > 0 and r["stock"] < r["min_stock_level"] * 1.5 else "OK")
        rows.append({**dict(r), "stock_value": stock_val, "state": state})
    top = sorted(rows, key=lambda r: r["stock_value"], reverse=True)[:8]
    return {
        "columns": [
            {"key": "material_name", "label": "Material", "kind": "text"},
            {"key": "category", "label": "Category", "kind": "text"},
            {"key": "supplier_name", "label": "Supplier", "kind": "text"},
            {"key": "unit", "label": "Unit", "kind": "text"},
            {"key": "stock", "label": "Stock now", "kind": "qty"},
            {"key": "min_stock_level", "label": "Minimum", "kind": "qty"},
            {"key": "unit_cost", "label": "Unit cost", "kind": "money"},
            {"key": "stock_value", "label": "Stock value", "kind": "money"},
            {"key": "received", "label": "Received (period)", "kind": "qty"},
            {"key": "consumed", "label": "Issued (period)", "kind": "qty"},
            {"key": "state", "label": "Status", "kind": "badge"},
        ],
        "rows": rows,
        "summary": [
            {"label": "Materials", "value": len(rows), "kind": "int"},
            {"label": "Total stock value", "value": sum(r["stock_value"] for r in rows), "kind": "money"},
            {"label": "Low stock items", "value": sum(1 for r in rows if r["state"] == "Low"), "kind": "int"},
        ],
        "chart": {"type": "bar", "labels": [r["material_name"] for r in top], "yTitle": "Stock value", "horizontal": True,
                  "datasets": [{"label": "Stock value", "data": [r["stock_value"] for r in top]}]},
    }


def purchase_report(db, date_from, date_to):
    where, params = date_clause("substr(t.transaction_date, 1, 10)", date_from, date_to)
    rows = []
    for r in db.execute(
            f"""SELECT substr(t.transaction_date, 1, 10) AS receipt_date, m.material_name, m.category,
                       COALESCE(s.supplier_name, '-') AS supplier_name, t.quantity_change AS quantity,
                       m.unit, m.unit_cost, ROUND((t.quantity_change * m.unit_cost)::numeric, 2)::double precision AS est_cost,
                       COALESCE(t.reference_note, '-') AS reference_note, COALESCE(u.full_name, 'system') AS recorded_by
                FROM material_transactions t
                JOIN raw_materials m ON m.material_id = t.material_id
                LEFT JOIN suppliers s ON s.supplier_id = COALESCE(t.supplier_id, m.supplier_id)
                LEFT JOIN users u ON u.user_id = t.performed_by
                WHERE t.transaction_type = 'RECEIPT' AND {where}
                ORDER BY t.transaction_date DESC, t.transaction_id DESC""", params):
        rows.append(dict(r))
    by_supplier = {}
    for r in rows:
        by_supplier[r["supplier_name"]] = round(by_supplier.get(r["supplier_name"], 0.0) + r["est_cost"], 2)
    return {
        "columns": [
            {"key": "receipt_date", "label": "Date", "kind": "date"},
            {"key": "material_name", "label": "Material", "kind": "text"},
            {"key": "category", "label": "Category", "kind": "text"},
            {"key": "supplier_name", "label": "Supplier", "kind": "text"},
            {"key": "quantity", "label": "Received", "kind": "qty"},
            {"key": "unit", "label": "Unit", "kind": "text"},
            {"key": "unit_cost", "label": "Unit cost", "kind": "money"},
            {"key": "est_cost", "label": "Purchase value", "kind": "money"},
            {"key": "reference_note", "label": "Reference", "kind": "text"},
            {"key": "recorded_by", "label": "Recorded by", "kind": "text"},
        ],
        "rows": rows,
        "summary": [
            {"label": "Purchase receipts", "value": len(rows), "kind": "int"},
            {"label": "Estimated purchase value", "value": sum(r["est_cost"] for r in rows), "kind": "money"},
            {"label": "Suppliers", "value": len({r["supplier_name"] for r in rows if r["supplier_name"] != "-"}), "kind": "int"},
        ],
        "chart": {"type": "bar", "labels": list(by_supplier), "yTitle": "Purchase value", "horizontal": True,
                  "datasets": [{"label": "Purchase value", "data": list(by_supplier.values())}]},
        "note": "Calculated from recorded material receipts valued at each material's current unit cost.",
    }


def collection_report(db, date_from, date_to):
    where, params = date_clause("p.payment_date", date_from, date_to)
    rows = []
    for r in db.execute(
            f"""SELECT p.payment_id, p.payment_date, i.invoice_id, i.invoice_number, c.customer_name,
                       p.payment_method, COALESCE(p.reference_number, '-') AS reference_number,
                       p.amount, COALESCE(u.full_name, '-') AS recorded_by
                FROM payments p
                JOIN invoices i ON i.invoice_id = p.invoice_id
                JOIN customer_orders o ON o.order_id = i.order_id
                JOIN customers c ON c.customer_id = o.customer_id
                LEFT JOIN users u ON u.user_id = p.recorded_by
                WHERE {where} ORDER BY p.payment_date DESC, p.payment_id DESC""", params):
        rows.append({**dict(r), "pay_code": f"PAY-{r['payment_id']:04d}", "invoice_url": f"/invoices/{r['invoice_id']}"})
    by_method = {}
    for r in rows:
        by_method[r["payment_method"]] = round(by_method.get(r["payment_method"], 0.0) + r["amount"], 2)
    return {
        "columns": [
            {"key": "pay_code", "label": "Payment ID", "kind": "text"},
            {"key": "payment_date", "label": "Date", "kind": "date"},
            {"key": "invoice_number", "label": "Invoice", "kind": "text", "link": "invoice_url"},
            {"key": "customer_name", "label": "Customer", "kind": "text"},
            {"key": "payment_method", "label": "Method", "kind": "text"},
            {"key": "reference_number", "label": "Reference", "kind": "text"},
            {"key": "amount", "label": "Collected", "kind": "money"},
            {"key": "recorded_by", "label": "Recorded by", "kind": "text"},
        ],
        "rows": rows,
        "summary": [
            {"label": "Payments", "value": len(rows), "kind": "int"},
            {"label": "Total collected", "value": sum(r["amount"] for r in rows), "kind": "money"},
            {"label": "Top method", "value": max(by_method, key=by_method.get) if by_method else "-", "kind": "text"},
        ],
        "chart": {"type": "doughnut", "labels": list(by_method),
                  "datasets": [{"label": "Collected", "data": list(by_method.values())}]},
    }


def monthly_orders(db, date_from, date_to):
    where, params = date_clause("o.order_date", date_from, date_to)
    rows = []
    for r in db.execute(
            f"""SELECT substr(o.order_date, 1, 7) AS month, COUNT(*) AS orders,
                       COALESCE(SUM(CASE WHEN o.status <> 'Cancelled' THEN o.total_amount END), 0) AS value,
                       COALESCE(SUM(CASE WHEN o.status = 'Delivered' THEN 1 ELSE 0 END), 0) AS delivered,
                       COALESCE(SUM(CASE WHEN o.status = 'Cancelled' THEN 1 ELSE 0 END), 0) AS cancelled
                FROM customer_orders o WHERE {where} GROUP BY month ORDER BY month""", params):
        active = r["orders"] - r["cancelled"]
        rows.append({"month": r["month"], "orders": r["orders"], "value": r["value"], "delivered": r["delivered"],
                     "cancelled": r["cancelled"], "average": round(r["value"] / active, 2) if active else 0})
    total_orders = sum(r["orders"] for r in rows)
    return {
        "columns": [{"key": "month", "label": "Month", "kind": "text"}, {"key": "orders", "label": "Orders", "kind": "int"},
                    {"key": "value", "label": "Order value (excl. cancelled)", "kind": "money"},
                    {"key": "average", "label": "Average order", "kind": "money"},
                    {"key": "delivered", "label": "Delivered", "kind": "int"}, {"key": "cancelled", "label": "Cancelled", "kind": "int"}],
        "rows": rows,
        "summary": [{"label": "Orders", "value": total_orders, "kind": "int"},
                    {"label": "Order value", "value": sum(r["value"] for r in rows), "kind": "money"},
                    {"label": "Delivered", "value": sum(r["delivered"] for r in rows), "kind": "int"},
                    {"label": "Cancelled", "value": sum(r["cancelled"] for r in rows), "kind": "int"}],
        "chart": {"type": "bar", "labels": [r["month"] for r in rows], "yTitle": "Orders",
                  "datasets": [{"label": "Orders", "data": [r["orders"] for r in rows]},
                               {"label": "Delivered", "data": [r["delivered"] for r in rows]}]},
    }


def production_performance(db, date_from, date_to):
    day = "COALESCE(b.start_date, substr(b.created_at, 1, 10))"
    where, params = date_clause(day, date_from, date_to)
    rows = []
    for r in db.execute(
            f"""SELECT b.batch_id, b.batch_code, o.order_number, b.product_name, b.planned_quantity, b.actual_quantity,
                       b.start_date, b.completion_date, b.status, b.quality_status,
                       COALESCE((SELECT SUM(bm.quantity_used * m.unit_cost) FROM batch_materials bm
                                 JOIN raw_materials m ON m.material_id = bm.material_id WHERE bm.batch_id = b.batch_id), 0) AS cost
                FROM production_batches b JOIN customer_orders o ON o.order_id = b.order_id
                WHERE {where} ORDER BY {day}, b.batch_id""", params):
        finished = r["status"] in ("Completed", "Rejected") and r["actual_quantity"] > 0
        rows.append({**dict(r), "batch_url": f"/production/{r['batch_id']}",
                     "yield_pct": pct(r["actual_quantity"], r["planned_quantity"]) if finished else None,
                     "lead_days": days_between(r["start_date"], r["completion_date"]),
                     "cost_per_unit": round(r["cost"] / r["actual_quantity"], 2) if finished and r["cost"] else None})
    done = [r for r in rows if r["status"] == "Completed"]
    leads = [r["lead_days"] for r in done if r["lead_days"] is not None]
    return {
        "columns": [{"key": "batch_code", "label": "Batch", "kind": "text", "link": "batch_url"},
                    {"key": "order_number", "label": "Order", "kind": "text"}, {"key": "product_name", "label": "Product", "kind": "text"},
                    {"key": "planned_quantity", "label": "Planned", "kind": "qty"}, {"key": "actual_quantity", "label": "Produced", "kind": "qty"},
                    {"key": "yield_pct", "label": "Yield", "kind": "pct"}, {"key": "start_date", "label": "Started", "kind": "date"},
                    {"key": "lead_days", "label": "Days", "kind": "days"}, {"key": "cost", "label": "Material cost", "kind": "money"},
                    {"key": "cost_per_unit", "label": "Cost / unit", "kind": "money"},
                    {"key": "status", "label": "Status", "kind": "badge"}, {"key": "quality_status", "label": "Quality", "kind": "badge"}],
        "rows": rows,
        "summary": [{"label": "Batches", "value": len(rows), "kind": "int"},
                    {"label": "Completed", "value": len(done), "kind": "int"},
                    {"label": "Rejected", "value": sum(1 for r in rows if r["status"] == "Rejected"), "kind": "int"},
                    {"label": "Overall yield (completed)", "value": pct(sum(r["actual_quantity"] for r in done), sum(r["planned_quantity"] for r in done)), "kind": "pct"},
                    {"label": "Average days to complete", "value": round(sum(leads) / len(leads), 1) if leads else None, "kind": "days"},
                    {"label": "Material cost", "value": sum(r["cost"] for r in rows), "kind": "money"}],
        "chart": {"type": "bar", "labels": [r["batch_code"].replace("BATCH-", "B-") for r in rows[-12:]], "yTitle": "Packs",
                  "datasets": [{"label": "Planned", "data": [r["planned_quantity"] for r in rows[-12:]]},
                               {"label": "Produced", "data": [r["actual_quantity"] for r in rows[-12:]]}]},
    }


def inventory_consumption(db, date_from, date_to):
    where, params = date_clause("substr(t.transaction_date, 1, 10)", date_from, date_to)
    rows = []
    for r in db.execute(
            f"""SELECT m.material_id, m.material_name, m.category, m.unit, m.unit_cost, m.quantity AS stock,
                       COALESCE(SUM(CASE WHEN t.transaction_type = 'RECEIPT' THEN t.quantity_change END), 0) AS received,
                       COALESCE(SUM(CASE WHEN t.transaction_type = 'CONSUMPTION' THEN -t.quantity_change END), 0) AS consumed,
                       COALESCE(SUM(CASE WHEN t.transaction_type = 'RETURN' THEN t.quantity_change END), 0) AS returned,
                       COALESCE(SUM(CASE WHEN t.transaction_type = 'ADJUSTMENT' THEN t.quantity_change END), 0) AS adjusted
                FROM raw_materials m
                LEFT JOIN material_transactions t ON t.material_id = m.material_id AND {where}
                GROUP BY m.material_id, m.material_name, m.category, m.unit, m.unit_cost, m.quantity
                ORDER BY LOWER(m.material_name), m.material_name""", params):
        net = round(r["consumed"] - r["returned"], 4)
        rows.append({**dict(r), "net_used": net, "value": round(net * r["unit_cost"], 2),
                     "material_url": f"/inventory/{r['material_id']}"})
    rows.sort(key=lambda r: r["value"], reverse=True)
    top = [r for r in rows if r["value"] > 0][:8]
    return {
        "columns": [{"key": "material_name", "label": "Material", "kind": "text", "link": "material_url"},
                    {"key": "category", "label": "Category", "kind": "text"}, {"key": "unit", "label": "Unit", "kind": "text"},
                    {"key": "received", "label": "Received", "kind": "qty"}, {"key": "consumed", "label": "Consumed", "kind": "qty"},
                    {"key": "returned", "label": "Returned", "kind": "qty"}, {"key": "adjusted", "label": "Adjustments", "kind": "qty"},
                    {"key": "net_used", "label": "Net used", "kind": "qty"}, {"key": "value", "label": "Value used", "kind": "money"},
                    {"key": "stock", "label": "Stock now", "kind": "qty"}],
        "rows": rows,
        "summary": [{"label": "Materials used", "value": sum(1 for r in rows if r["net_used"] > 0), "kind": "int"},
                    {"label": "Value of materials used", "value": sum(r["value"] for r in rows), "kind": "money"},
                    {"label": "Top material", "value": top[0]["material_name"] if top else "-", "kind": "text"}],
        "chart": {"type": "bar", "labels": [r["material_name"] for r in top], "yTitle": "Value used", "horizontal": True,
                  "datasets": [{"label": "Value used", "data": [r["value"] for r in top]}]},
        "note": "Stock now is today's level. Quantities are in each material's own unit; the chart compares the money value of what was used.",
    }


def low_stock(db, date_from=None, date_to=None):
    rows = []
    for r in db.execute(
            """SELECT m.material_id, m.material_name, m.category, m.unit, m.quantity, m.min_stock_level, m.unit_cost,
                      s.supplier_name, s.contact_number,
                      (SELECT MAX(substr(t.transaction_date, 1, 10)) FROM material_transactions t
                       WHERE t.material_id = m.material_id AND t.transaction_type = 'RECEIPT') AS last_receipt
               FROM raw_materials m LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
               WHERE m.quantity < m.min_stock_level ORDER BY m.quantity * 1.0 / m.min_stock_level"""):
        shortage = round(r["min_stock_level"] - r["quantity"], 4)
        rows.append({**dict(r), "shortage": shortage, "reorder_cost": round(shortage * r["unit_cost"], 2),
                     "percent": pct(r["quantity"], r["min_stock_level"]), "material_url": f"/inventory/{r['material_id']}"})
    return {
        "columns": [{"key": "material_name", "label": "Material", "kind": "text", "link": "material_url"},
                    {"key": "category", "label": "Category", "kind": "text"}, {"key": "unit", "label": "Unit", "kind": "text"},
                    {"key": "quantity", "label": "In stock", "kind": "qty"}, {"key": "min_stock_level", "label": "Minimum", "kind": "qty"},
                    {"key": "shortage", "label": "Short by", "kind": "qty"}, {"key": "percent", "label": "% of minimum", "kind": "pct"},
                    {"key": "reorder_cost", "label": "Cost to reach minimum", "kind": "money"},
                    {"key": "supplier_name", "label": "Supplier", "kind": "text"}, {"key": "contact_number", "label": "Supplier phone", "kind": "text"},
                    {"key": "last_receipt", "label": "Last receipt", "kind": "date"}],
        "rows": rows,
        "summary": [{"label": "Materials below minimum", "value": len(rows), "kind": "int"},
                    {"label": "Cost to restock to minimum", "value": sum(r["reorder_cost"] for r in rows), "kind": "money"}],
        "chart": {"type": "bar", "labels": [r["material_name"] for r in rows], "yTitle": "% of minimum level",
                  "datasets": [{"label": "Stock as % of minimum", "data": [r["percent"] or 0 for r in rows]}]},
        "note": "This report always shows the current situation, so it has no date filter.",
    }


def quality_failures(db, date_from, date_to):
    where, params = date_clause("q.inspection_date", date_from, date_to)
    rows = []
    for r in db.execute(
            f"""SELECT q.inspection_id, q.inspection_date, q.batch_id, b.batch_code, b.product_name, q.quality_parameter,
                       q.expected_value, q.observed_value, u.full_name AS inspector, q.corrective_action,
                       CASE WHEN NOT EXISTS (SELECT 1 FROM quality_checks q2 WHERE q2.batch_id = q.batch_id
                                   AND LOWER(q2.quality_parameter) = LOWER(q.quality_parameter)
                                   AND q2.result = 'Pass' AND q2.inspection_id > q.inspection_id)
                            THEN 1 ELSE 0 END AS is_open
                FROM quality_checks q JOIN production_batches b ON b.batch_id = q.batch_id
                LEFT JOIN users u ON u.user_id = q.inspector_id
                WHERE q.result = 'Fail' AND {where} ORDER BY q.inspection_date DESC, q.inspection_id DESC""", params):
        rows.append({**dict(r), "state": "Open" if r["is_open"] else "Resolved", "batch_url": f"/production/{r['batch_id']}"})
    totals = db.execute(
        f"""SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN result = 'Fail' THEN 1 ELSE 0 END), 0) AS failed FROM quality_checks q WHERE {where}""", params).fetchone()
    by_param = {}
    for r in rows:
        by_param[r["quality_parameter"]] = by_param.get(r["quality_parameter"], 0) + 1
    return {
        "columns": [{"key": "inspection_date", "label": "Date", "kind": "date"}, {"key": "batch_code", "label": "Batch", "kind": "text", "link": "batch_url"},
                    {"key": "product_name", "label": "Product", "kind": "text"}, {"key": "quality_parameter", "label": "Parameter", "kind": "text"},
                    {"key": "expected_value", "label": "Expected", "kind": "text"}, {"key": "observed_value", "label": "Observed", "kind": "text"},
                    {"key": "inspector", "label": "Inspector", "kind": "text"}, {"key": "corrective_action", "label": "Corrective action", "kind": "text"},
                    {"key": "state", "label": "State", "kind": "badge"}],
        "rows": rows,
        "summary": [{"label": "Inspections", "value": totals["total"], "kind": "int"}, {"label": "Failed", "value": totals["failed"], "kind": "int"},
                    {"label": "Failure rate", "value": pct(totals["failed"], totals["total"]), "kind": "pct"},
                    {"label": "Still open", "value": sum(1 for r in rows if r["is_open"]), "kind": "int"}],
        "chart": {"type": "bar", "labels": list(by_param), "yTitle": "Failed inspections",
                  "datasets": [{"label": "Failures", "data": list(by_param.values())}]},
        "note": "A failure is “Resolved” when the same parameter was later re-tested with a Pass.",
    }


def dispatch_performance(db, date_from, date_to):
    where, params = date_clause("d.dispatch_date", date_from, date_to)
    rows, status_counts = [], {}
    for r in db.execute(
            f"""SELECT d.*, o.order_number, o.order_id, o.required_delivery_date, c.customer_name
                FROM dispatches d JOIN customer_orders o ON o.order_id = d.order_id
                JOIN customers c ON c.customer_id = o.customer_id
                WHERE {where} ORDER BY d.dispatch_date DESC, d.dispatch_id DESC""", params):
        transit = days_between(r["dispatch_date"], r["delivered_date"]) if r["delivered_date"] else None
        timing = None
        if r["delivered_date"]:
            timing = "On time" if r["delivered_date"] <= r["required_delivery_date"] else "Late"
        rows.append({**dict(r), "transit_days": transit, "timing": timing or "-", "order_url": f"/orders/{r['order_id']}"})
        status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1
    delivered = [r for r in rows if r["delivered_date"]]
    transits = [r["transit_days"] for r in delivered if r["transit_days"] is not None]
    return {
        "columns": [{"key": "dispatch_number", "label": "Dispatch", "kind": "text"}, {"key": "order_number", "label": "Order", "kind": "text", "link": "order_url"},
                    {"key": "customer_name", "label": "Customer", "kind": "text"}, {"key": "quantity", "label": "Quantity", "kind": "qty"},
                    {"key": "dispatch_date", "label": "Dispatched", "kind": "date"}, {"key": "delivered_date", "label": "Delivered", "kind": "date"},
                    {"key": "required_delivery_date", "label": "Due by", "kind": "date"}, {"key": "transit_days", "label": "Transit days", "kind": "days"},
                    {"key": "transporter", "label": "Transporter", "kind": "text"}, {"key": "tracking_number", "label": "Tracking", "kind": "text"},
                    {"key": "timing", "label": "Delivery", "kind": "badge"}, {"key": "status", "label": "Status", "kind": "badge"}],
        "rows": rows,
        "summary": [{"label": "Dispatches", "value": len(rows), "kind": "int"}, {"label": "Delivered", "value": len(delivered), "kind": "int"},
                    {"label": "On-time rate", "value": pct(sum(1 for r in delivered if r["timing"] == "On time"), len(delivered)), "kind": "pct"},
                    {"label": "Average transit days", "value": round(sum(transits) / len(transits), 1) if transits else None, "kind": "days"},
                    {"label": "Returned", "value": status_counts.get("Returned", 0), "kind": "int"}],
        "chart": {"type": "doughnut", "labels": list(status_counts), "datasets": [{"label": "Dispatches", "data": list(status_counts.values())}]},
        "note": "On time = delivered on or before the order’s required delivery date.",
    }


def outstanding_payments(db, date_from, date_to):
    sync_invoice_statuses(db)
    where, params = date_clause("i.invoice_date", date_from, date_to)
    today = today_str()
    rows = []
    for r in db.execute(
            f"""SELECT i.invoice_id, i.invoice_number, i.invoice_date, i.due_date, i.total_amount, i.status, c.customer_name,
                       COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.invoice_id = i.invoice_id), 0) AS paid
                FROM invoices i JOIN customer_orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id
                WHERE {where} ORDER BY i.due_date, i.invoice_id""", params):
        balance = round(r["total_amount"] - r["paid"], 2)
        if balance > 0.005:
            rows.append({**dict(r), "balance": balance, "days_overdue": max(0, days_between(r["due_date"], today) or 0),
                         "invoice_url": f"/invoices/{r['invoice_id']}"})
    by_customer = {}
    for r in rows:
        by_customer[r["customer_name"]] = round(by_customer.get(r["customer_name"], 0) + r["balance"], 2)
    return {
        "columns": [{"key": "invoice_number", "label": "Invoice", "kind": "text", "link": "invoice_url"}, {"key": "customer_name", "label": "Customer", "kind": "text"},
                    {"key": "invoice_date", "label": "Invoice date", "kind": "date"}, {"key": "due_date", "label": "Due", "kind": "date"},
                    {"key": "total_amount", "label": "Total", "kind": "money"}, {"key": "paid", "label": "Paid", "kind": "money"},
                    {"key": "balance", "label": "Balance", "kind": "money"}, {"key": "days_overdue", "label": "Days overdue", "kind": "days"},
                    {"key": "status", "label": "Status", "kind": "badge"}],
        "rows": rows,
        "summary": [{"label": "Open invoices", "value": len(rows), "kind": "int"},
                    {"label": "Total outstanding", "value": sum(r["balance"] for r in rows), "kind": "money"},
                    {"label": "Overdue amount", "value": sum(r["balance"] for r in rows if r["status"] == "Overdue"), "kind": "money"},
                    {"label": "Oldest overdue (days)", "value": max([r["days_overdue"] for r in rows] or [0]), "kind": "days"}],
        "chart": {"type": "bar", "labels": list(by_customer), "yTitle": "Outstanding", "horizontal": True,
                  "datasets": [{"label": "Outstanding", "data": list(by_customer.values())}]},
        "note": "Shows the position as of today for the invoices in the chosen invoice-date range.",
    }


# slug -> (title, description, builder, has_date_filter, roles allowed besides owner)
REPORTS = {
    "sales":       ("Monthly sales", "Monthly orders, taxable sales, GST billed and collections.", monthly_sales, True, ("accountant",)),
    "gst":         ("GST report", "Invoice-wise taxable value, GST rate, GST amount and invoice totals.", gst_report, True, ("accountant",)),
    "stock":       ("Stock report", "Current stock levels, valuation, receipts and issues per raw material.", stock_report, True, ("accountant",)),
    "purchases":   ("Purchase report", "Raw material receipts by supplier with quantities and estimated cost.", purchase_report, True, ("accountant",)),
    "collections": ("Collection report", "Customer payments collected by date, invoice and payment method.", collection_report, True, ("accountant",)),
    "outstanding": ("Outstanding payments", "Unpaid invoice balances, overdue amounts and days overdue.", outstanding_payments, True, ("accountant",)),
    "orders":      ("Monthly orders", "Orders received, their value, deliveries and cancellations per month.", monthly_orders, True, ("accountant",)),
    "production":  ("Production performance", "Planned versus produced quantity, yield, days to complete and material cost per batch.",
                    production_performance, True, ("accountant",)),
    "consumption": ("Inventory consumption", "Raw materials received, consumed and returned, with the value used.",
                    inventory_consumption, True, ("accountant",)),
    "low-stock":   ("Low-stock materials", "Materials below their minimum level and what it costs to restock them.",
                    low_stock, False, ("accountant",)),
    "quality":     ("Quality failures", "Failed inspections, corrective actions and which failures are still open.",
                    quality_failures, True, ("accountant",)),
    "dispatch":    ("Dispatch performance", "Deliveries, on-time rate and transit times.", dispatch_performance, True, ("accountant",)),
}
