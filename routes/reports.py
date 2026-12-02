"""
routes/reports.py
-----------------
Module 11: Audit and Reports

  GET /reports                          hub: key figures, charts, trace search, list of reports
  GET /reports/trace?q=...              find an order / batch / invoice / dispatch / material and open its trace
  GET /reports/trace/<order_id>         complete order-to-audit trace of one order (print friendly)
  GET /reports/trace/material/<id>      where-used trace of one raw material (recall check)
  GET /reports/<report>                 one of the 7 reports, with ?from=&to= date filters
  GET /reports/<report>?format=csv      the same report as a CSV download
  GET /reports/audit                    audit log: who did what and when (filters + paging)

Everything is read live from SQLite, so manual SQL changes appear after a refresh.
admin and manager see everything; other roles see the reports that are relevant to them
(see REPORTS in utils/report_builders.py).

Depends on: utils/traceability.py, utils/report_builders.py, utils/billing.py,
            templates/reports.html, trace.html, trace_material.html, report.html, audit.html,
            static/js/reports.js
"""

import csv
import io
from datetime import datetime
from urllib.parse import urlencode

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request

import config
from database.db import get_db
from utils.auth import role_required
from utils.billing import sync_invoice_statuses
from utils.helpers import rows_to_dicts, today_str
from utils.report_builders import REPORTS
from utils.traceability import material_trace, order_trace

bp = Blueprint("reports", __name__)
REPORT_ROLES = ("accountant", "owner")
FINANCE_ROLES = ("accountant", "owner")
PAGE_SIZE = 50

# audit table name -> (table, id column) used to check that the record still exists before linking to it
EXISTS_IN = {"customers": ("customers", "customer_id"), "suppliers": ("suppliers", "supplier_id"),
             "raw_materials": ("raw_materials", "material_id"), "customer_orders": ("customer_orders", "order_id"),
             "production_batches": ("production_batches", "batch_id"), "batch_materials": ("production_batches", "batch_id"),
             "invoices": ("invoices", "invoice_id")}

# audit table name -> page that shows that record
RECORD_LINKS = {"customers": "/customers/{}", "suppliers": "/suppliers/{}", "raw_materials": "/inventory/{}",
                "customer_orders": "/orders/{}", "production_batches": "/production/{}", "batch_materials": "/production/{}",
                "invoices": "/invoices/{}", "quality_checks": "/quality", "dispatches": "/dispatch", "payments": "/payments",
                "users": "/settings"}


def allowed(slug):
    roles = REPORTS[slug][4]
    user = g.get("user")
    return bool(user and (user["role"] == "owner" or user["role"] in roles))


def parse_range():
    """?from= / ?to= as validated YYYY-MM-DD strings (invalid values are ignored with a message)."""
    values = []
    for name in ("from", "to"):
        text = request.args.get(name, "").strip()
        if text:
            try:
                datetime.strptime(text, "%Y-%m-%d")
            except ValueError:
                flash(f"“{text}” is not a valid date, so the {name} filter was ignored.", "warning")
                text = ""
        values.append(text or None)
    if values[0] and values[1] and values[0] > values[1]:
        flash("The From date is after the To date, so the date filter was ignored.", "warning")
        values = [None, None]
    return values


# ---------------------------------------------------------------------
# Hub
# ---------------------------------------------------------------------
def key_figures(db):
    yield_row = db.execute("SELECT COALESCE(SUM(actual_quantity), 0), COALESCE(SUM(planned_quantity), 0) FROM production_batches WHERE status = 'Completed'").fetchone()
    quality = db.execute("SELECT COALESCE(SUM(CASE WHEN result = 'Pass' THEN 1 ELSE 0 END), 0), COUNT(*) FROM quality_checks").fetchone()
    delivery = db.execute(
        """SELECT COALESCE(SUM(CASE WHEN d.delivered_date <= o.required_delivery_date THEN 1 ELSE 0 END), 0), COUNT(*)
           FROM dispatches d JOIN customer_orders o ON o.order_id = d.order_id WHERE d.delivered_date IS NOT NULL""").fetchone()
    cycle = db.execute(
        """SELECT AVG((x.last_delivery::date - o.order_date::date)::double precision) FROM customer_orders o
           JOIN (SELECT order_id, MAX(delivered_date) AS last_delivery FROM dispatches
                 WHERE delivered_date IS NOT NULL GROUP BY order_id) x ON x.order_id = o.order_id
           WHERE o.status = 'Delivered'""").fetchone()[0]
    money = db.execute(
        """SELECT COALESCE((SELECT SUM(total_amount) FROM invoices), 0), COALESCE((SELECT SUM(amount) FROM payments), 0)""").fetchone()

    def pct(a, b):
        return f"{a * 100.0 / b:.1f}%" if b else "–"

    return [
        {"label": "Production yield", "value": pct(*yield_row), "hint": "Produced ÷ planned, completed batches"},
        {"label": "Quality pass rate", "value": pct(*quality), "hint": "Passed ÷ all inspections"},
        {"label": "On-time delivery", "value": pct(*delivery), "hint": "Delivered by the required date"},
        {"label": "Order-to-delivery", "value": f"{cycle:.1f} days" if cycle is not None else "–", "hint": "Average, delivered orders"},
        {"label": "Collection rate", "value": pct(money[1], money[0]), "hint": "Payments ÷ invoiced"},
    ]


def hub_charts(db):
    months = [r["month"] for r in db.execute(
        """SELECT month FROM (SELECT substr(order_date, 1, 7) AS month FROM customer_orders
                              UNION SELECT substr(invoice_date, 1, 7) FROM invoices
                              UNION SELECT substr(payment_date, 1, 7) FROM payments) AS months ORDER BY month DESC LIMIT 6""")][::-1]
    def per_month(sql):
        return {r[0]: r[1] for r in db.execute(sql)}
    orders = per_month("SELECT substr(order_date, 1, 7), COUNT(*) FROM customer_orders GROUP BY 1")
    invoiced = per_month("SELECT substr(invoice_date, 1, 7), SUM(total_amount) FROM invoices GROUP BY 1")
    collected = per_month("SELECT substr(payment_date, 1, 7), SUM(amount) FROM payments GROUP BY 1")
    return {
        "orders": {"type": "bar", "labels": months, "yTitle": "Orders",
                   "datasets": [{"label": "Orders", "data": [orders.get(m, 0) for m in months]}]},
        "money": {"type": "bar", "labels": months, "yTitle": "Amount",
                  "datasets": [{"label": "Invoiced", "data": [round(invoiced.get(m, 0), 2) for m in months]},
                               {"label": "Collected", "data": [round(collected.get(m, 0), 2) for m in months]}]},
    }


@bp.route("/reports")
@role_required(*REPORT_ROLES)
def hub():
    db = get_db()
    sync_invoice_statuses(db)
    can_finance = g.user["role"] in FINANCE_ROLES
    return render_template(
        "reports.html",
        reports=[{"slug": s, "title": spec[0], "description": spec[1]} for s, spec in REPORTS.items() if allowed(s)],
        figures=key_figures(db) if can_finance else [], charts=hub_charts(db) if can_finance else {},
        orders=db.execute("SELECT o.order_id, o.order_number, c.customer_name FROM customer_orders o "
                          "JOIN customers c ON c.customer_id = o.customer_id ORDER BY o.order_id DESC").fetchall() if can_finance else [],
        materials=db.execute("SELECT material_id, material_name FROM raw_materials ORDER BY LOWER(material_name), material_name").fetchall(),
        can_finance=can_finance)


# ---------------------------------------------------------------------
# Trace
# ---------------------------------------------------------------------
@bp.route("/reports/trace")
@role_required(*REPORT_ROLES)
def trace_search():
    """One search box: order no., batch code, invoice no., dispatch no./tracking no., or material name."""
    db = get_db()
    q = request.args.get("q", "").strip()
    if not q:
        return redirect("/reports")
    finance = g.user["role"] in FINANCE_ROLES

    def first(sql):
        row = db.execute(sql, (q,) * sql.count("%s")).fetchone()       # the same text is used for every %s in the query
        return row[0] if row else None

    order_id = (first("SELECT order_id FROM customer_orders WHERE LOWER(order_number) = LOWER(%s)")
                or first("SELECT order_id FROM production_batches WHERE LOWER(batch_code) = LOWER(%s)")
                or first("SELECT order_id FROM invoices WHERE LOWER(invoice_number) = LOWER(%s)")
                or first("SELECT order_id FROM dispatches WHERE LOWER(dispatch_number) = LOWER(%s) OR LOWER(COALESCE(tracking_number, '')) = LOWER(%s)"))
    if order_id:
        if finance:
            return redirect(f"/reports/trace/{order_id}")
        flash("Only accountants and owners can open the full order trace.", "warning")
        return redirect("/reports")
    like = db.execute("SELECT material_id FROM raw_materials WHERE LOWER(material_name) = LOWER(%s) OR LOWER(material_name) LIKE LOWER(%s) ORDER BY material_name LIMIT 1",
                      (q, f"%{q}%")).fetchone()
    if like:
        return redirect(f"/reports/trace/material/{like[0]}")
    flash(f"Nothing found for “{q}”. Try an order number (ORD-…), batch code (BATCH-…), invoice, dispatch or tracking number, or a material name.", "warning")
    return redirect("/reports")


@bp.route("/reports/trace/<int:order_id>")
@role_required(*FINANCE_ROLES)
def trace_order(order_id):
    data = order_trace(get_db(), order_id)
    if data is None:
        abort(404, "That order does not exist.")
    return render_template("trace.html", t=data, generated=datetime.now().strftime("%d %b %Y, %H:%M"))


@bp.route("/reports/trace/material/<int:material_id>")
@role_required(*REPORT_ROLES)
def trace_material(material_id):
    date_from, date_to = parse_range()
    data = material_trace(get_db(), material_id, date_from, date_to)
    if data is None:
        abort(404, "That material does not exist.")
    return render_template("trace_material.html", t=data, filters={"from": date_from or "", "to": date_to or ""},
                           generated=datetime.now().strftime("%d %b %Y, %H:%M"))


# ---------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------
@bp.route("/reports/audit")
@role_required(*FINANCE_ROLES)
def audit():
    db = get_db()
    q = request.args.get("q", "").strip()
    actor = request.args.get("actor", "").strip()
    action = request.args.get("action", "").strip()
    table = request.args.get("table", "").strip()
    date_from, date_to = parse_range()
    page_text = request.args.get("page", "1")
    page = max(1, int(page_text)) if page_text.isdigit() else 1

    where, params = [], []
    if q:
        like = f"%{q.lower()}%"
        where.append("(LOWER(COALESCE(details, '')) LIKE %s OR LOWER(table_name) LIKE %s)")
        params += [like, like]
    if actor:
        where.append("actor = %s")
        params.append(actor)
    if action in config.AUDIT_ACTIONS:
        where.append("action = %s")
        params.append(action)
    if table:
        where.append("table_name = %s")
        params.append(table)
    if date_from:
        where.append("substr(log_time, 1, 10) >= %s")
        params.append(date_from)
    if date_to:
        where.append("substr(log_time, 1, 10) <= %s")
        params.append(date_to)
    clause = ("WHERE " + " AND ".join(where)) if where else ""

    if request.args.get("format") == "csv":                          # every matching line, up to 5000
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Time", "Actor", "Action", "Table", "Record id", "Details"])
        for r in db.execute(f"""SELECT log_time, actor, action, table_name, record_id, details FROM audit_logs {clause}
                                ORDER BY log_time DESC, log_id DESC LIMIT 5000""", params):
            writer.writerow([csv_safe(v) if v is not None else "" for v in r])
        return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="tracebite_audit_{today_str()}.csv"'})

    total = db.execute(f"SELECT COUNT(*) FROM audit_logs {clause}", params).fetchone()[0]
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(page, pages)
    rows = rows_to_dicts(db.execute(
        f"""SELECT log_id, log_time, actor, action, table_name, record_id, details FROM audit_logs {clause}
            ORDER BY log_time DESC, log_id DESC LIMIT %s OFFSET %s""", params + [PAGE_SIZE, (page - 1) * PAGE_SIZE]))
    alive = {}                                   # (table, id column) -> ids that still exist (deleted records get no link)
    for key in {EXISTS_IN[r["table_name"]] for r in rows if r["table_name"] in EXISTS_IN and r["record_id"]}:
        ids = [r["record_id"] for r in rows if r["record_id"] and EXISTS_IN.get(r["table_name"]) == key]
        marks = ",".join(["%s"] * len(ids))
        alive[key] = {row[0] for row in db.execute(f"SELECT {key[1]} FROM {key[0]} WHERE {key[1]} IN ({marks})", ids)}
    for r in rows:
        template = RECORD_LINKS.get(r["table_name"])
        key = EXISTS_IN.get(r["table_name"])
        exists = key is None or r["record_id"] in alive.get(key, set())
        r["link"] = template.format(r["record_id"]) if template and r["record_id"] and exists else None

    return render_template(
        "audit.html", rows=rows, total=total, page=page, pages=pages,
        actors=[r[0] for r in db.execute("SELECT DISTINCT actor FROM audit_logs ORDER BY actor")],
        tables=[r[0] for r in db.execute("SELECT DISTINCT table_name FROM audit_logs ORDER BY table_name")],
        by_actor=db.execute(f"SELECT actor, COUNT(*) AS n FROM audit_logs {clause} GROUP BY actor ORDER BY n DESC LIMIT 6", params).fetchall(),
        actions=config.AUDIT_ACTIONS,
        base_query=urlencode({k: v for k, v in {"q": q, "actor": actor, "action": action, "table": table,
                                                "from": date_from or "", "to": date_to or ""}.items() if v}),
        filters={"q": q, "actor": actor, "action": action, "table": table, "from": date_from or "", "to": date_to or ""})


# ---------------------------------------------------------------------
# The seven reports (+ CSV)
# ---------------------------------------------------------------------
def csv_safe(value):
    """Stop spreadsheet programs from running text that starts like a formula."""
    if isinstance(value, str) and value and (value[0] in "=+@\t\r" or (value[0] == "-" and len(value) > 1)):
        return "'" + value
    return value


@bp.route("/reports/<slug>")
@role_required(*REPORT_ROLES)
def report(slug):
    if slug not in REPORTS:
        abort(404, "That report does not exist.")
    if not allowed(slug):
        abort(403, "Your role does not have access to this report.")
    title, description, builder, has_dates, _ = REPORTS[slug]
    date_from, date_to = parse_range() if has_dates else (None, None)
    data = builder(get_db(), date_from, date_to)

    if request.args.get("format") == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow([c["label"] for c in data["columns"]])
        for row in data["rows"]:
            writer.writerow([csv_safe(round(row[c["key"]], 2) if c["kind"] == "money" and row[c["key"]] is not None else row[c["key"]])
                             if row.get(c["key"]) is not None else "" for c in data["columns"]])
        filename = f"tracebite_{slug}_{today_str()}.csv"
        return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    if g.user["role"] == "accountant":
        for row in data["rows"]:
            for c in data["columns"]:
                link_key = c.get("link")
                url = row.get(link_key) if link_key else None
                if not url:
                    continue
                if url.startswith("/inventory/"):
                    row[link_key] = "/reports/trace/material/" + url.split("/")[-1]
                elif url.startswith("/orders/"):
                    row[link_key] = "/reports/trace/" + url.split("/")[-1]
                elif url.startswith("/production/"):
                    row[link_key] = None

    return render_template("report.html", slug=slug, title=title, description=description, data=data, has_dates=has_dates,
                           filters={"from": date_from or "", "to": date_to or ""},
                           generated=datetime.now().strftime("%d %b %Y, %H:%M"))
