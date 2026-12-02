"""
routes/dashboard.py
-------------------
Module 1: Role-tailored Dashboard. Every number comes from SQL queries.

  GET  /dashboard               role-specific KPIs, charts, tables, lists
  GET  /api/dashboard-data      JSON for the charts (scoped by role)
  POST /api/alerts/mark-read    marks all alerts as read (bell icon)

Depends on: database/db.py, utils/helpers.py, templates/dashboard.html,
            static/js/dashboard.js
"""

from flask import Blueprint, g, render_template

import config
from database.db import get_db
from utils.auth import role_required
from utils.billing import sync_invoice_statuses
from utils.helpers import api_success, money, today_str

bp = Blueprint("dashboard", __name__)


def _plural(count, word):
    count = int(count or 0)
    return f"{count} {word}{'' if count == 1 else 's'}"


# ---------------------------------------------------------------------
# Shared query helpers
# ---------------------------------------------------------------------
def _stock_summary(db):
    return db.execute(
        """SELECT COUNT(*) AS total,
                  COALESCE(SUM(quantity * unit_cost), 0) AS value,
                  COALESCE(SUM(CASE WHEN quantity < min_stock_level THEN 1 ELSE 0 END), 0) AS low
           FROM raw_materials""").fetchone()


def _due_summary(db):
    return db.execute(
        """SELECT COUNT(*) AS invoices,
                  COALESCE(SUM(i.total_amount - COALESCE(p.paid, 0)), 0) AS outstanding,
                  COALESCE(SUM(CASE WHEN i.status = 'Overdue' THEN 1 ELSE 0 END), 0) AS overdue
           FROM invoices i
           LEFT JOIN (SELECT invoice_id, SUM(amount) AS paid FROM payments GROUP BY invoice_id) p
                  ON p.invoice_id = i.invoice_id
           WHERE i.total_amount - COALESCE(p.paid, 0) > 0.005""").fetchone()


def _open_invoices(db, limit=6):
    return db.execute(
        """SELECT i.invoice_id, i.invoice_number, i.due_date, i.status, i.total_amount,
                  c.customer_name,
                  ROUND((i.total_amount - COALESCE(p.paid, 0))::numeric, 2)::double precision AS balance
           FROM invoices i
           JOIN customer_orders o ON o.order_id = i.order_id
           JOIN customers c ON c.customer_id = o.customer_id
           LEFT JOIN (SELECT invoice_id, SUM(amount) AS paid FROM payments GROUP BY invoice_id) p
                  ON p.invoice_id = i.invoice_id
           WHERE i.total_amount - COALESCE(p.paid, 0) > 0.005
           ORDER BY (i.status = 'Overdue') DESC, i.due_date ASC, i.invoice_id ASC
           LIMIT %s""", (limit,)).fetchall()


def _recent_orders(db, limit=6, created_by=None, pending_first=False):
    where = "WHERE o.created_by = %s" if created_by is not None else ""
    params = [created_by] if created_by is not None else []
    order_by = "(o.status = 'Pending') DESC, o.order_date DESC, o.order_id DESC" if pending_first else "o.order_date DESC, o.order_id DESC"
    return db.execute(
        f"""SELECT o.order_id, o.order_number, o.order_date, o.required_delivery_date,
                   o.total_amount, o.status, c.customer_name
            FROM customer_orders o JOIN customers c ON c.customer_id = o.customer_id
            {where}
            ORDER BY {order_by} LIMIT %s""", params + [limit]).fetchall()


def _low_stock(db):
    return db.execute(
        """SELECT m.material_id, m.material_name, m.quantity, m.unit, m.min_stock_level,
                  m.min_stock_level - m.quantity AS shortage, s.supplier_name
           FROM raw_materials m LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
           WHERE m.quantity < m.min_stock_level
           ORDER BY m.quantity * 1.0 / m.min_stock_level ASC""").fetchall()


def _inventory_overview(db, limit=8):
    rows = db.execute(
        """SELECT material_id, material_name, quantity, unit, min_stock_level,
                  CASE WHEN min_stock_level > 0 THEN quantity * 1.0 / min_stock_level ELSE 99 END AS ratio
           FROM raw_materials ORDER BY ratio ASC, material_name LIMIT %s""", (limit,)).fetchall()
    result = []
    for r in rows:
        state = "low" if r["ratio"] < 1 else "watch" if r["ratio"] < 1.5 else "ok"
        result.append(dict(material_id=r["material_id"], name=r["material_name"], quantity=r["quantity"],
                           unit=r["unit"], minimum=r["min_stock_level"], state=state,
                           percent=max(3, min(100, round(r["ratio"] / 3 * 100)))))
    return result


def _recent_activities(db, limit=8):
    return db.execute(
        """SELECT log_time, actor, action, table_name, details
           FROM audit_logs ORDER BY log_time DESC, log_id DESC LIMIT %s""", (limit,)).fetchall()


# ---------------------------------------------------------------------
# Role-specific dashboard builders
# ---------------------------------------------------------------------
def _salesman_dashboard(db, user):
    uid = user["user_id"]
    stats = db.execute(
        """SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN status IN ('Pending','Confirmed') THEN 1 ELSE 0 END), 0) AS pending,
                  COALESCE(SUM(CASE WHEN status = 'Delivered' THEN 1 ELSE 0 END), 0) AS delivered,
                  COALESCE(SUM(CASE WHEN status <> 'Cancelled' THEN total_amount ELSE 0 END), 0) AS sales
           FROM customer_orders WHERE created_by = %s""", (uid,)).fetchone()
    kpis = [
        dict(key="my_orders", label="My orders", value=stats["total"], icon="clipboard",
             tone="green", href="/orders", sub="Orders submitted by you"),
        dict(key="my_pending", label="Pending / confirmed", value=stats["pending"], icon="inbox",
             tone="yellow", href="/orders?status=Pending", sub="Waiting for confirmation or production"),
        dict(key="my_delivered", label="Delivered", value=stats["delivered"], icon="check-circle",
             tone="green", href="/orders?status=Delivered", sub="Completed deliveries"),
        dict(key="my_sales", label="My total sales", value=money(stats["sales"]), icon="credit-card",
             tone="petrol", href="/customers", sub="Excludes cancelled orders"),
    ]
    customer_sales = db.execute(
        """SELECT c.customer_id, c.customer_name, COUNT(o.order_id) AS orders,
                  COALESCE(SUM(CASE WHEN o.status = 'Delivered' THEN 1 ELSE 0 END), 0) AS delivered,
                  COALESCE(SUM(CASE WHEN o.status <> 'Cancelled' THEN o.total_amount ELSE 0 END), 0) AS total_sales
           FROM customer_orders o
           JOIN customers c ON c.customer_id = o.customer_id
           WHERE o.created_by = %s
           GROUP BY c.customer_id, c.customer_name
           ORDER BY total_sales DESC, LOWER(c.customer_name), c.customer_name""", (uid,)).fetchall()
    return {
        "role_view": "salesman",
        "title": "Salesman dashboard",
        "subtitle": "Submit orders on the move, follow your order status and check customer-wise sales.",
        "kpis": kpis,
        "orders": _recent_orders(db, limit=8, created_by=uid),
        "customer_sales": customer_sales,
    }


def _factory_admin_dashboard(db):
    orders = db.execute(
        """SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN status = 'Pending' THEN 1 ELSE 0 END), 0) AS pending,
                  COALESCE(SUM(CASE WHEN status IN ('Confirmed','In Production','Completed') THEN 1 ELSE 0 END), 0) AS active
           FROM customer_orders""").fetchone()
    dispatch = db.execute(
        """SELECT COALESCE(SUM(CASE WHEN status = 'Ready' THEN 1 ELSE 0 END), 0) AS ready,
                  COALESCE(SUM(CASE WHEN status IN ('Dispatched','In Transit') THEN 1 ELSE 0 END), 0) AS in_transit
           FROM dispatches""").fetchone()
    stock = _stock_summary(db)
    due = _due_summary(db)
    kpis = [
        dict(key="pending_orders", label="Orders to verify", value=orders["pending"], icon="inbox",
             tone="yellow", href="/orders?status=Pending", sub="Check price, quantity & stock"),
        dict(key="active_orders", label="Confirmed & in progress", value=orders["active"], icon="clipboard",
             tone="green", href="/orders", sub=f"{orders['total']} total orders"),
        dict(key="pending_dispatches", label="Ready to dispatch", value=dispatch["ready"], icon="send",
             tone="petrol", href="/dispatch", sub=f"{dispatch['in_transit']} in transit"),
        dict(key="outstanding", label="Outstanding dues", value=money(due["outstanding"]), icon="credit-card",
             tone="rose", href="/payments", sub=f"{_plural(due['invoices'], 'invoice')} · {due['overdue']} overdue"),
        dict(key="stock_value", label="Low-stock materials", value=stock["low"], icon="package",
             tone="yellow" if stock["low"] else "green", href="/inventory?status=low",
             sub=f"Out of {_plural(stock['total'], 'material')}"),
    ]
    return {
        "role_view": "factory_admin",
        "title": "Factory admin dashboard",
        "subtitle": "Verify incoming orders and stock, raise GST invoices, record dispatch and payments.",
        "kpis": kpis,
        "orders": _recent_orders(db, limit=8, pending_first=True),
        "low_stock": _low_stock(db),
        "open_invoices": _open_invoices(db, limit=6),
    }


def _production_supervisor_dashboard(db):
    batches = db.execute(
        """SELECT COALESCE(SUM(CASE WHEN status = 'In Progress' THEN 1 ELSE 0 END), 0) AS active,
                  COALESCE(SUM(CASE WHEN status = 'Planned' THEN 1 ELSE 0 END), 0) AS planned,
                  COALESCE(SUM(CASE WHEN status = 'Completed' THEN 1 ELSE 0 END), 0) AS completed,
                  COALESCE(SUM(actual_quantity), 0) AS output_qty,
                  COALESCE(SUM(wastage_quantity), 0) AS wastage_qty
           FROM production_batches""").fetchone()
    stock = _stock_summary(db)
    quality = db.execute(
        """SELECT COUNT(*) AS failed,
                  COALESCE(SUM(CASE WHEN NOT EXISTS (
                      SELECT 1 FROM quality_checks q2
                      WHERE q2.batch_id = q.batch_id
                        AND LOWER(q2.quality_parameter) = LOWER(q.quality_parameter)
                        AND q2.result = 'Pass'
                        AND q2.inspection_id > q.inspection_id) THEN 1 ELSE 0 END), 0) AS unresolved
           FROM quality_checks q WHERE q.result = 'Fail'""").fetchone()
    kpis = [
        dict(key="active_batches", label="Active production runs", value=batches["active"], icon="factory",
             tone="petrol", href="/production?status=In+Progress", sub=f"{batches['planned']} planned"),
        dict(key="completed_batches", label="Completed batches", value=batches["completed"], icon="check-circle",
             tone="green", href="/production?status=Completed",
             sub=f"{batches['output_qty']:g} produced · {batches['wastage_qty']:g} wastage"),
        dict(key="stock_value", label="Low-stock materials", value=stock["low"], icon="package",
             tone="rose" if stock["low"] else "green", href="/inventory?status=low",
             sub=f"{_plural(stock['total'], 'material')} tracked"),
        dict(key="qc_failures", label="Open QC failures", value=quality["unresolved"], icon="check-circle",
             tone="rose" if quality["unresolved"] else "green", href="/quality?result=Fail",
             sub=f"{quality['failed']} total failed checks"),
    ]
    recent_batches = db.execute(
        """SELECT batch_id, batch_code, product_name, planned_quantity, actual_quantity, wastage_quantity, status, quality_status
           FROM production_batches ORDER BY (status = 'In Progress') DESC, batch_id DESC LIMIT 8""").fetchall()
    return {
        "role_view": "production_supervisor",
        "title": "Production floor dashboard",
        "subtitle": "Record raw-material receipts and issues, log production runs, output and wastage.",
        "kpis": kpis,
        "batches": recent_batches,
        "inventory": _inventory_overview(db),
        "low_stock": _low_stock(db),
    }


def _accountant_dashboard(db):
    month_prefix = today_str()[:7]
    sales = db.execute(
        """SELECT COUNT(*) AS invoices,
                  COALESCE(SUM(total_amount), 0) AS total_billed,
                  COALESCE(SUM(tax_amount), 0) AS total_gst,
                  COALESCE(SUM(CASE WHEN substr(invoice_date, 1, 7) = %s THEN total_amount ELSE 0 END), 0) AS month_billed
           FROM invoices""", (month_prefix,)).fetchone()
    collected = db.execute("SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS cnt FROM payments").fetchone()
    stock = _stock_summary(db)
    due = _due_summary(db)
    kpis = [
        dict(key="monthly_sales", label="Total invoiced sales", value=money(sales["total_billed"]), icon="file-text",
             tone="green", href="/reports/sales", sub=f"This month: {money(sales['month_billed'])}"),
        dict(key="gst_billed", label="GST billed", value=money(sales["total_gst"]), icon="bar-chart",
             tone="petrol", href="/reports/gst", sub=f"Across {_plural(sales['invoices'], 'invoice')}"),
        dict(key="stock_value", label="Stock valuation", value=money(stock["value"]), icon="package",
             tone="petrol", href="/reports/stock", sub=f"{_plural(stock['total'], 'material')}"),
        dict(key="collections", label="Total collections", value=money(collected["total"]), icon="credit-card",
             tone="green", href="/reports/collections", sub=f"{_plural(collected['cnt'], 'payment')} recorded"),
        dict(key="outstanding", label="Outstanding dues", value=money(due["outstanding"]), icon="inbox",
             tone="rose" if due["outstanding"] > 0.005 else "green", href="/reports/outstanding",
             sub=f"{_plural(due['invoices'], 'open invoice')} · {due['overdue']} overdue"),
    ]
    quick_reports = [
        ("sales", "Monthly sales", "Orders, taxable sales, GST and collections by month"),
        ("gst", "GST report", "Invoice-wise taxable value, GST % and GST amount"),
        ("stock", "Stock report", "Current stock levels, valuation, receipts and issues"),
        ("purchases", "Purchase report", "Raw material receipts by supplier and cost"),
        ("collections", "Collection report", "Customer payments received by method"),
        ("outstanding", "Outstanding dues", "Unpaid balances and overdue aging"),
    ]
    return {
        "role_view": "accountant",
        "title": "Accountant & auditor dashboard",
        "subtitle": "Read-only financial, GST, stock, purchase, collection and outstanding reports with CSV export.",
        "kpis": kpis,
        "quick_reports": quick_reports,
        "open_invoices": _open_invoices(db, limit=6),
        "activities": _recent_activities(db, limit=6),
    }


def _owner_dashboard(db):
    today = today_str()
    today_orders = db.execute(
        """SELECT COUNT(*) AS cnt,
                  COALESCE(SUM(CASE WHEN status <> 'Cancelled' THEN total_amount ELSE 0 END), 0) AS val
           FROM customer_orders WHERE order_date = %s""", (today,)).fetchone()
    all_orders = db.execute(
        """SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN status IN ('Pending','Confirmed') THEN 1 ELSE 0 END), 0) AS pending
           FROM customer_orders""").fetchone()
    stock = _stock_summary(db)
    due = _due_summary(db)

    # Cost per packet across completed batches with produced quantity > 0
    pkt_row = db.execute(
        """SELECT COALESCE(SUM(b.actual_quantity), 0) AS packets,
                  COALESCE(SUM(mc.cost), 0) AS total_cost
           FROM production_batches b
           LEFT JOIN (
               SELECT bm.batch_id, SUM(bm.quantity_used * m.unit_cost) AS cost
               FROM batch_materials bm
               JOIN raw_materials m ON m.material_id = bm.material_id
               GROUP BY bm.batch_id
           ) mc ON mc.batch_id = b.batch_id
           WHERE b.status = 'Completed' AND b.actual_quantity > 0""").fetchone()
    avg_cost = (pkt_row["total_cost"] / pkt_row["packets"]) if pkt_row["packets"] else 0.0

    cost_batches = db.execute(
        """SELECT b.batch_id, b.batch_code, b.product_name, b.actual_quantity, b.wastage_quantity,
                  COALESCE(SUM(bm.quantity_used * m.unit_cost), 0) AS material_cost
           FROM production_batches b
           LEFT JOIN batch_materials bm ON bm.batch_id = b.batch_id
           LEFT JOIN raw_materials m ON m.material_id = bm.material_id
           WHERE b.status = 'Completed' AND b.actual_quantity > 0
           GROUP BY b.batch_id, b.batch_code, b.product_name, b.actual_quantity, b.wastage_quantity
           ORDER BY b.batch_id DESC LIMIT 6""").fetchall()
    cost_rows = [
        {**dict(r), "cost_per_packet": round(r["material_cost"] / r["actual_quantity"], 2)}
        for r in cost_batches
    ]

    # Variance alerts: batches where actual differs from planned or wastage > 0, plus unread alerts
    variance_batches = db.execute(
        """SELECT batch_id, batch_code, product_name, planned_quantity, actual_quantity, wastage_quantity, status
           FROM production_batches
           WHERE wastage_quantity > 0
              OR (status IN ('Completed','Rejected') AND ABS(actual_quantity - planned_quantity) > 0.001)
           ORDER BY batch_id DESC LIMIT 6""").fetchall()
    unread_alerts = db.execute(
        """SELECT alert_id, alert_type, severity, message, created_at
           FROM alerts WHERE is_read = 0 ORDER BY created_at DESC, alert_id DESC LIMIT 6""").fetchall()
    variance_total = len(variance_batches) + len(unread_alerts)

    kpis = [
        dict(key="todays_orders", label="Today's orders", value=today_orders["cnt"], icon="clipboard",
             tone="green", href="/orders",
             sub=f"{money(today_orders['val'])} today · {all_orders['total']} total ({all_orders['pending']} open)"),
        dict(key="stock_value", label="Stock levels", value=money(stock["value"]), icon="package",
             tone="petrol", href="/inventory",
             sub=f"{_plural(stock['total'], 'material')} · {stock['low']} low on stock"),
        dict(key="variance_alerts", label="Variance & alerts", value=variance_total, icon="check-circle",
             tone="rose" if variance_total else "green", href="/production",
             sub=f"{len(variance_batches)} batch variances · {len(unread_alerts)} unread alerts"),
        dict(key="cost_per_packet", label="Cost per packet", value=money(avg_cost), icon="factory",
             tone="petrol", href="/reports/production",
             sub=f"Avg across {pkt_row['packets']:g} completed packs"),
        dict(key="outstanding", label="Outstanding dues", value=money(due["outstanding"]), icon="credit-card",
             tone="rose" if due["outstanding"] > 0.005 else "green", href="/payments",
             sub=f"{_plural(due['invoices'], 'invoice')} · {due['overdue']} overdue"),
    ]
    return {
        "role_view": "owner",
        "title": "Owner summary",
        "subtitle": "Today's orders, stock levels, variance alerts, cost per packet and outstanding dues.",
        "kpis": kpis,
        "orders": _recent_orders(db, limit=6),
        "todays_orders_list": db.execute(
            """SELECT o.order_id, o.order_number, o.total_amount, o.status, c.customer_name
               FROM customer_orders o JOIN customers c ON c.customer_id = o.customer_id
               WHERE o.order_date = %s ORDER BY o.order_id DESC""", (today,)).fetchall(),
        "low_stock": _low_stock(db),
        "inventory": _inventory_overview(db),
        "variance_batches": variance_batches,
        "unread_alerts_list": unread_alerts,
        "cost_rows": cost_rows,
        "open_invoices": _open_invoices(db, limit=5),
        "activities": _recent_activities(db, limit=6),
    }


# ---------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------
@bp.route("/dashboard")
def dashboard():
    db = get_db()
    sync_invoice_statuses(db)
    user = g.user
    role = user["role"] if user else "owner"

    if role == "salesman":
        ctx = _salesman_dashboard(db, user)
    elif role == "factory_admin":
        ctx = _factory_admin_dashboard(db)
    elif role == "production_supervisor":
        ctx = _production_supervisor_dashboard(db)
    elif role == "accountant":
        ctx = _accountant_dashboard(db)
    else:
        ctx = _owner_dashboard(db)

    return render_template("dashboard.html", **ctx)


@bp.route("/api/dashboard-data")
def dashboard_data():
    db = get_db()
    role = g.user["role"] if g.get("user") else "owner"
    data = {}

    if role in ("factory_admin", "accountant", "owner"):
        counts = {r["status"]: r["n"] for r in db.execute(
            "SELECT status, COUNT(*) AS n FROM customer_orders GROUP BY status")}
        data["order_status"] = {
            "labels": config.ORDER_STATUSES,
            "values": [counts.get(s, 0) for s in config.ORDER_STATUSES],
        }

    if role in ("production_supervisor", "owner"):
        batch_rows = db.execute(
            """SELECT batch_code, planned_quantity, actual_quantity
               FROM production_batches ORDER BY batch_id DESC LIMIT 8""").fetchall()[::-1]
        data["production"] = {
            "labels": [r["batch_code"].replace("BATCH-", "B-") for r in batch_rows],
            "planned": [r["planned_quantity"] for r in batch_rows],
            "actual": [r["actual_quantity"] for r in batch_rows],
        }

    if role in ("accountant", "owner"):
        months = [r["month"] for r in db.execute(
            """SELECT month FROM (SELECT substr(invoice_date, 1, 7) AS month FROM invoices
                                  UNION SELECT substr(payment_date, 1, 7) FROM payments) AS months
               ORDER BY month DESC LIMIT 6""")][::-1]
        invoiced = {r[0]: r[1] for r in db.execute("SELECT substr(invoice_date, 1, 7), SUM(total_amount) FROM invoices GROUP BY 1")}
        collected = {r[0]: r[1] for r in db.execute("SELECT substr(payment_date, 1, 7), SUM(amount) FROM payments GROUP BY 1")}
        data["money"] = {
            "labels": months,
            "invoiced": [round(invoiced.get(m, 0), 2) for m in months],
            "collected": [round(collected.get(m, 0), 2) for m in months],
        }

    return api_success("Dashboard data loaded.", data=data)


@bp.route("/api/alerts/mark-read", methods=["POST"])
@role_required("owner", "factory_admin", "production_supervisor")
def mark_alerts_read():
    cursor = get_db().execute("UPDATE alerts SET is_read = 1 WHERE is_read = 0")
    return api_success(f"{cursor.rowcount} alert(s) marked as read.", updated=cursor.rowcount)
