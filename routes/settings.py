"""
routes/settings.py
------------------
Settings page (Owner only)

  GET  /settings                  business settings, users, database info
  PUT  /api/settings              save business settings (owner)
  POST /api/users                 add a user            (owner)
  PUT  /api/users/<id>            edit / disable a user (owner)
  POST /api/settings/backup       save a copy of tracebite.db into database/backups/ (owner)

Passwords are stored only as hashes. The last active owner cannot be disabled or demoted,
and nobody can disable their own account.

Depends on: database/db.py, utils/validators.py, utils/audit.py, templates/settings.html
"""

from pathlib import Path

from flask import Blueprint, g, render_template
from werkzeug.security import generate_password_hash

import config
import database.db as dbmod
from database.db import get_db, transaction
from utils.audit import describe_changes, log_action
from utils.auth import role_required
from utils.helpers import api_error, api_success, get_payload, rows_to_dicts
from utils.validators import Validator

bp = Blueprint("settings", __name__)
SETTING_KEYS = ["company_name", "currency_symbol", "tax_name", "tax_rate_percent", "invoice_due_days"]


def count_active_owners(db, excluding=0):
    return db.execute("SELECT COUNT(*) FROM users WHERE role = 'owner' AND is_active = 1 AND user_id <> %s", (excluding,)).fetchone()[0]


@bp.route("/settings")
@role_required("owner")
def settings_page():
    db = get_db()
    users = rows_to_dicts(db.execute(
        "SELECT user_id AS id, user_id, username, full_name, role, is_active, created_at FROM users ORDER BY username"))
    backups = []
    folder = Path(dbmod.BACKUP_DIR)
    if folder.exists():
        backups = sorted(
            (p.name for p in folder.iterdir() if p.is_file() and p.name.startswith("tracebite_") and p.suffix in (".sql", ".db")),
            reverse=True,
        )[:5]
    size = db.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    return render_template("settings.html", users=users, roles=config.USER_ROLES, backups=backups,
                           db_path=dbmod.get_db_display(), db_size=size)


@bp.route("/api/settings", methods=["PUT"])
@role_required("owner")
def save_settings():
    db = get_db()
    v = Validator(get_payload())
    values = {
        "company_name": v.text("company_name", "Company name", max_len=120),
        "currency_symbol": v.text("currency_symbol", "Currency symbol", max_len=8),
        "tax_name": v.text("tax_name", "Tax name", max_len=20),
        "tax_rate_percent": v.number("tax_rate_percent", "Default tax rate (%)", min_value=0, max_value=100),
        "invoice_due_days": v.integer("invoice_due_days", "Invoice due days", min_value=0, max_value=365),
    }
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    old = {r["setting_key"]: r["setting_value"] for r in db.execute("SELECT setting_key, setting_value FROM settings")}
    new = {k: (f"{val:g}" if k == "tax_rate_percent" else str(val)) for k, val in values.items()}
    with transaction() as tx:
        for key, value in new.items():
            tx.execute(
                """INSERT INTO settings (setting_key, setting_value) VALUES (%s, %s)
                   ON CONFLICT (setting_key) DO UPDATE SET setting_value = EXCLUDED.setting_value""", (key, value))
        changes = "; ".join(f"{k}: {old.get(k, '-')} -> {new[k]}" for k in new if old.get(k) != new[k])
        log_action("UPDATE", "settings", None, "Settings changed: " + (changes or "no change"), db=tx)
    return api_success("Settings were saved.")


def validate_user(db, data, user_id=None, creating=False):
    v = Validator(data)
    values = {
        "full_name": v.text("full_name", "Full name", max_len=120),
        "role": v.choice("role", "Role", config.USER_ROLES),
        "is_active": 1 if str(data.get("is_active", "1")) in ("1", "true", "True", "on") else 0,
    }
    if creating:
        email = v.email("username", "Email ID", required=True)
        if email and db.execute("SELECT 1 FROM users WHERE LOWER(username) = LOWER(%s)", (email,)).fetchone():
            v.add_error("username", "This email ID is already in use.")
        values["username"] = email.lower() if email else email
    password = v.text("password", "Password", required=creating, max_len=100, min_len=8) if (creating or data.get("password")) else None
    return v, values, password


@bp.route("/api/users", methods=["POST"])
@role_required("owner")
def create_user():
    db = get_db()
    v, values, password = validate_user(db, get_payload(), creating=True)
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        cur = tx.execute(
            "INSERT INTO users (username, full_name, password_hash, role, is_active) VALUES (%s, %s, %s, %s, %s)",
            (values["username"], values["full_name"], generate_password_hash(password), values["role"], values["is_active"]))
        log_action("CREATE", "users", cur.lastrowid, f"Added user {values['username']} ({values['role']})", db=tx)
    return api_success(f"User “{values['username']}” was added.", 201, id=cur.lastrowid)


@bp.route("/api/users/<int:user_id>", methods=["PUT"])
@role_required("owner")
def update_user(user_id):
    db = get_db()
    old = db.execute("SELECT * FROM users WHERE user_id = %s", (user_id,)).fetchone()
    if old is None:
        return api_error("That user does not exist.", 404)
    v, values, password = validate_user(db, get_payload(), user_id)
    if v.ok:
        is_self = g.user["user_id"] == user_id
        if is_self and not values["is_active"]:
            v.add_error("is_active", "You cannot disable your own account.")
        if old["role"] == "owner" and old["is_active"] and (values["role"] != "owner" or not values["is_active"]) \
                and count_active_owners(db, excluding=user_id) == 0:
            v.add_error("role", "There must be at least one active owner.")
    if not v.ok:
        return api_error(v.message(), 422, v.errors)
    with transaction() as tx:
        tx.execute("UPDATE users SET full_name = %s, role = %s, is_active = %s WHERE user_id = %s",
                   (values["full_name"], values["role"], values["is_active"], user_id))
        note = ""
        if password:
            tx.execute("UPDATE users SET password_hash = %s WHERE user_id = %s", (generate_password_hash(password), user_id))
            note = "; password was reset"
        log_action("UPDATE", "users", user_id, f"Edited user {old['username']}: {describe_changes(old, values)}{note}", db=tx)
    return api_success("User was saved.", id=user_id)


@bp.route("/api/settings/backup", methods=["POST"])
@role_required("owner")
def make_backup():
    path = dbmod.backup_db()
    log_action("OTHER", "settings", None, f"Database backup saved as {Path(path).name}")
    return api_success(f"Backup saved: database/backups/{Path(path).name}")
