"""
config.py
---------
One place for settings and lists that several files share
(status names, payment methods, sidebar menu, ...).

Depends on: database/db.py (for the PostgreSQL database settings).
"""

import os
from datetime import timedelta
from pathlib import Path

from database.db import DATABASE_PATH, get_db_display

BASE_DIR = Path(__file__).resolve().parent


class Config:
    """Flask reads these values with app.config.from_object(Config)."""

    APP_NAME = "TraceBite"
    APP_TAGLINE = "Order-to-Audit Management System"
    DISCLAIMER = ("TraceBite is an internal record-keeping and traceability tool. "
                  "It is not a legally certified food safety system.")

    # Used to sign the login cookie. Set a real secret before any real use:
    #   PowerShell:  $env:TRACEBITE_SECRET_KEY = "some-long-random-text"
    SECRET_KEY = os.environ.get("TRACEBITE_SECRET_KEY") or "dev-only-change-me"

    DATABASE_PATH = DATABASE_PATH
    DATABASE_DISPLAY = get_db_display()
    DEBUG = os.environ.get("TRACEBITE_DEBUG", "1") == "1"
    HOST = "127.0.0.1"
    PORT = int(os.environ.get("TRACEBITE_PORT", "5000"))

    LOGIN_REQUIRED = True            # False = open the app without login (not recommended)
    CSRF_ENABLED = True              # protects forms against forged requests
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)


# ---------------------------------------------------------------------
# Allowed values. These match the CHECK constraints in schema.sql.
# ---------------------------------------------------------------------
ORDER_STATUSES    = ["Pending", "Confirmed", "In Production", "Completed",
                     "Dispatched", "Delivered", "Cancelled"]
BATCH_STATUSES    = ["Planned", "In Progress", "Completed", "On Hold", "Rejected"]
QUALITY_STATUSES  = ["Pending", "Approved", "Rejected"]
QUALITY_RESULTS   = ["Pass", "Fail"]
INVOICE_STATUSES  = ["Unpaid", "Partially Paid", "Paid", "Overdue"]
DISPATCH_STATUSES = ["Ready", "Dispatched", "In Transit", "Delivered", "Returned"]
PAYMENT_METHODS   = ["Cash", "Bank Transfer", "UPI", "Other"]
USER_ROLES        = ["salesman", "factory_admin", "production_supervisor", "accountant", "owner"]
ROLE_LABELS       = {
    "salesman": "Salesman",
    "factory_admin": "Factory Admin",
    "production_supervisor": "Production Supervisor",
    "accountant": "Accountant / Auditor",
    "owner": "Owner",
}
AUDIT_ACTIONS     = ["CREATE", "UPDATE", "DELETE", "STATUS_CHANGE", "LOGIN", "OTHER"]
MATERIAL_CATEGORIES = ["Dry Ingredient", "Dairy", "Flavouring", "Additive", "Packaging", "Other"]
MATERIAL_UNITS      = ["kg", "g", "litre", "ml", "pcs", "roll", "box"]

# Tables shown on the status page (fixed list, never user input).
TABLES = ["users", "customers", "suppliers", "raw_materials", "material_transactions",
          "customer_orders", "order_items", "production_batches", "batch_materials",
          "quality_checks", "invoices", "invoice_items", "dispatches", "payments",
          "alerts", "audit_logs", "settings"]

# ---------------------------------------------------------------------
# Sidebar menu (used by templates/base.html)
# (label, url path, icon name, group, allowed roles)
# ---------------------------------------------------------------------
NAV_MENU = [
    ("Dashboard",         "/dashboard",  "grid",         "Overview",    ("salesman", "factory_admin", "production_supervisor", "accountant", "owner")),
    ("Customers",         "/customers",  "users",        "Master data", ("salesman", "factory_admin", "owner")),
    ("Suppliers",         "/suppliers",  "truck",        "Master data", ("production_supervisor", "owner")),
    ("Inventory",         "/inventory",  "package",      "Operations",  ("factory_admin", "production_supervisor", "owner")),
    ("Orders",            "/orders",     "clipboard",    "Operations",  ("salesman", "factory_admin", "owner")),
    ("Production",        "/production", "factory",      "Operations",  ("production_supervisor", "owner")),
    ("Quality Control",   "/quality",    "check-circle", "Operations",  ("production_supervisor", "owner")),
    ("Invoices",          "/invoices",   "file-text",    "Finance",     ("factory_admin", "owner")),
    ("Dispatch",          "/dispatch",   "send",         "Finance",     ("factory_admin", "owner")),
    ("Payments",          "/payments",   "credit-card",  "Finance",     ("factory_admin", "owner")),
    ("Reports & Audit",   "/reports",    "bar-chart",    "Insight",     ("accountant", "owner")),
    ("Settings",          "/settings",   "settings",     "Insight",     ("owner",)),
]

NAV_ITEMS = [(label, path, icon) for label, path, icon, _, _ in NAV_MENU]


def nav_for_role(role):
    """Return sidebar items visible to `role`, marking the first item of each visible group."""
    items = []
    seen_groups = set()
    for label, path, icon, group, roles in NAV_MENU:
        if role in roles:
            heading = group if group not in seen_groups else None
            seen_groups.add(group)
            items.append((label, path, icon, heading))
    return items

# ---------------------------------------------------------------------
# Route modules loaded by app.py. Each file in routes/ must define `bp` (a Flask Blueprint).
# ---------------------------------------------------------------------
BLUEPRINT_MODULES = ["auth", "system", "dashboard", "customers", "suppliers", "inventory",
                     "orders", "production", "quality", "invoices", "dispatch",
                     "payments", "reports", "settings"]
