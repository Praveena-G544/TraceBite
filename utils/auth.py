"""
utils/auth.py
-------------
Login, logout and permission checks.

  * load_current_user()  runs before every request, fills g.user
  * require_login()      sends visitors who are not logged in to /login
  * role_required(...)   decorator: @role_required("admin", "manager")
  * login_user()/logout_user()

Passwords are stored only as hashes (werkzeug.security).

Depends on: database/db.py, utils/helpers.py, config.py
"""

from functools import wraps

from flask import abort, current_app, g, redirect, request, session, url_for

from database.db import get_db
from utils.helpers import api_error, wants_json

# Pages anyone may open without logging in.
PUBLIC_ENDPOINTS = {"auth.login", "system.health", "static"}


def load_current_user():
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        g.user = get_db().execute(
            "SELECT user_id, username, full_name, role FROM users WHERE user_id = %s AND is_active = 1",
            (user_id,),
        ).fetchone()
        if g.user is None:
            session.clear()          # user was deleted/disabled meanwhile


def require_login():
    """Before-request gate. Returns a response to stop the request, or None."""
    if request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if not current_app.config["LOGIN_REQUIRED"] or g.get("user") is not None:
        return None
    if wants_json():
        return api_error("Please log in first.", 401)
    return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))


def role_required(*roles):
    """Allow a view only for the given roles (owners always pass)."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = g.get("user")
            if user is None or (user["role"] != "owner" and user["role"] not in roles):
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def login_user(user_row):
    session.clear()                      # new session id data after login
    session.permanent = True
    session["user_id"] = user_row["user_id"]


def logout_user():
    session.clear()
