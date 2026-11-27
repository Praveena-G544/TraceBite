"""
routes/system.py
----------------
Small helper pages that show the backend and the database are connected:

  /health  JSON {"status": "ok"}  (no login needed)
  /status  table row counts, loaded modules, database file location
  /        redirects to the Dashboard

Depends on: database/db.py, config.py, templates/status.html
"""

from flask import Blueprint, current_app, jsonify, redirect, render_template

import config
from database.db import DATABASE_PATH, get_db
from utils.auth import role_required

bp = Blueprint("system", __name__)


@bp.route("/")
def home():
    return redirect("/dashboard")


@bp.route("/health")
def health():
    try:
        get_db().execute("SELECT 1").fetchone()
        return jsonify({"status": "ok", "database": "connected"})
    except Exception:
        return jsonify({"status": "error", "database": "unreachable"}), 500


@bp.route("/status")
@role_required("owner")
def status():
    db = get_db()
    # config.TABLES is a fixed list written by us, not user input.
    counts = [(t, db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t in config.TABLES]
    return render_template(
        "status.html",
        counts=counts,
        db_path=str(DATABASE_PATH),
        loaded=sorted(current_app.blueprints),
        foreign_keys=db.execute("PRAGMA foreign_keys").fetchone()[0],
    )
