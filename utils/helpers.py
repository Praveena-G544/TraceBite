"""
utils/helpers.py
----------------
Small shared tools used by many modules:

  * settings      get_setting(), get_settings()
  * numbering     next_number()   -> ORD-2026-0008, BATCH-2026-006, ...
  * formatting    money(), nice_date(), status_slug()   (also template filters)
  * JSON replies  api_success(), api_error(), wants_json()
  * db errors     friendly_db_error()
  * redirects     safe_next_url()

Depends on: database/db.py
"""

import re
from datetime import date, datetime

import psycopg
from flask import g, jsonify, request

from database.db import get_db

# ---------------------------------------------------------------------
# Settings table
# ---------------------------------------------------------------------
def get_settings(db=None):
    """All rows of the settings table as a dict (cached for one request,
    so a manual SQL change shows up on the next page load)."""
    if "settings_cache" not in g:
        rows = (db or get_db()).execute(
            "SELECT setting_key, setting_value FROM settings").fetchall()
        g.settings_cache = {r["setting_key"]: r["setting_value"] for r in rows}
    return g.settings_cache


def get_setting(key, default=None, db=None):
    return get_settings(db).get(key, default)


def get_unread_alerts(limit=6, db=None):
    """Unread alerts for the bell icon in the top bar: {"count": n, "rows": [...]}."""
    db = db or get_db()
    count = db.execute("SELECT COUNT(*) FROM alerts WHERE is_read = 0").fetchone()[0]
    rows = db.execute(
        """SELECT alert_id, alert_type, severity, message, created_at
           FROM alerts WHERE is_read = 0
           ORDER BY created_at DESC, alert_id DESC LIMIT %s""", (limit,)).fetchall()
    return {"count": count, "rows": rows}


# ---------------------------------------------------------------------
# Document numbers
# ---------------------------------------------------------------------
# kind -> (table, column, prefix, digits)
NUMBER_FORMATS = {
    "order":    ("customer_orders",    "order_number",   "ORD",   4),
    "batch":    ("production_batches", "batch_code",     "BATCH", 3),
    "invoice":  ("invoices",           "invoice_number", "INV",   4),
    "dispatch": ("dispatches",         "dispatch_number", "DSP",  4),
}


def next_number(kind, year=None, db=None):
    """Next free number for 'order', 'batch', 'invoice' or 'dispatch'.

    Looks at the numbers already stored for that year and adds one, e.g.
    ORD-2026-0007 exists -> returns ORD-2026-0008. Call it inside the same
    transaction() as the INSERT so two users cannot get the same number.
    """
    table, column, prefix, digits = NUMBER_FORMATS[kind]
    year = year or date.today().year
    stem = f"{prefix}-{year}-"
    rows = (db or get_db()).execute(
        f"SELECT {column} FROM {table} WHERE {column} LIKE %s", (stem + "%",)).fetchall()
    highest = 0
    for row in rows:
        tail = row[0][len(stem):]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{stem}{highest + 1:0{digits}d}"


# ---------------------------------------------------------------------
# Formatting (registered as Jinja filters in app.py)
# ---------------------------------------------------------------------
def money(value):
    """1234.5 -> 'Rs. 1,234.50' (symbol comes from the settings table)."""
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0.0
    symbol = get_setting("currency_symbol", "Rs.")
    return f"{symbol} {amount:,.2f}"


def nice_date(value):
    """'2026-11-21' -> '21 Nov 2026'. Unknown formats are returned as they are."""
    if not value:
        return "-"
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(str(value), fmt).strftime("%d %b %Y")
        except ValueError:
            continue
    return str(value)


def nice_datetime(value):
    """'2026-11-21 14:05:09' -> '21 Nov 2026, 14:05'."""
    if not value:
        return "-"
    try:
        return datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S").strftime("%d %b %Y, %H:%M")
    except ValueError:
        return nice_date(value)


def status_slug(value):
    """'In Production' -> 'in-production' (used for CSS badge classes)."""
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")


def fmt_qty(value):
    """Quantity without useless zeros: 2855.0 -> '2,855', 17.40 -> '17.4'."""
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return "0"
    return f"{number:,.3f}".rstrip("0").rstrip(".") or "0"


def fmt_code(value, prefix, width=3):
    """4 -> 'M-004' (display codes for ids)."""
    try:
        return f"{prefix}-{int(value):0{width}d}"
    except (TypeError, ValueError):
        return "-"


def today_str():
    return date.today().strftime("%Y-%m-%d")


# ---------------------------------------------------------------------
# JSON replies for fetch() calls from JavaScript
# ---------------------------------------------------------------------
def wants_json():
    """True when the caller is JavaScript (fetch) rather than a normal page."""
    return (request.is_json
            or request.path.startswith("/api/")
            or request.headers.get("X-Requested-With") == "fetch"
            or request.accept_mimetypes.best == "application/json")


def get_payload():
    """JSON body (from fetch) or normal form fields - whichever was sent."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else request.form


def rows_to_dicts(rows):
    """Database row objects -> plain dicts (needed for |tojson in templates)."""
    return [dict(row) for row in rows]


def api_success(message="Done.", status=200, **data):
    return jsonify({"success": True, "message": message, **data}), status


def api_error(message="Something went wrong.", status=400, errors=None):
    return jsonify({"success": False, "message": message, "errors": errors or {}}), status


# ---------------------------------------------------------------------
# Database errors -> messages a normal person understands
# ---------------------------------------------------------------------
def friendly_db_error(exc):
    text = str(exc)
    diag = getattr(exc, "diag", None)
    column = ""
    if diag and getattr(diag, "column_name", None):
        column = diag.column_name.replace("_", " ")
    elif diag and getattr(diag, "constraint_name", None):
        column = diag.constraint_name.replace("_", " ")
    elif ":" in text:
        column = text.split(":", 1)[1].strip().split(",")[0].split(".")[-1].replace("_", " ")

    if isinstance(exc, psycopg.errors.UniqueViolation) or "duplicate key value violates unique constraint" in text or "UNIQUE constraint failed" in text:
        return f"A record with the same {column or 'value'} already exists."
    if isinstance(exc, psycopg.errors.ForeignKeyViolation) or "violates foreign key constraint" in text or "FOREIGN KEY constraint failed" in text:
        return ("This action is not allowed because the record is linked to other records, "
                "or it points to a record that does not exist.")
    if isinstance(exc, psycopg.errors.NotNullViolation) or "violates not-null constraint" in text or "NOT NULL constraint failed" in text:
        return f"{(column or 'A required field').capitalize()} is required."
    if isinstance(exc, psycopg.errors.CheckViolation) or "violates check constraint" in text or "CHECK constraint failed" in text:
        return "One of the values is outside the allowed range (for example a negative quantity or an invalid status)."
    if isinstance(exc, psycopg.OperationalError):
        return "Could not connect to the PostgreSQL database. Check that the PostgreSQL service is running and try again."
    return "A database error occurred. Please check your input and try again."


# ---------------------------------------------------------------------
# Redirect safety (after login)
# ---------------------------------------------------------------------
def safe_next_url(target, fallback="/"):
    """Only allow redirects to a path on THIS site (blocks //evil.com tricks)."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return fallback
