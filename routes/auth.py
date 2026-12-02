"""
routes/auth.py
--------------
/login  (GET shows the form, POST checks the password)
/logout (POST only)

Depends on: utils/auth.py, utils/audit.py, utils/helpers.py,
            templates/login.html
"""

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash

from database.db import get_db
from utils.audit import log_action
from utils.auth import login_user, logout_user
from utils.helpers import safe_next_url

bp = Blueprint("auth", __name__)

# Same message for "no such user" and "wrong password" (do not reveal which).
BAD_LOGIN = "Incorrect email ID or password."


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(safe_next_url(request.args.get("next"), "/"))

    next_url = request.values.get("next", "")
    if request.method == "POST":
        email = (request.form.get("email") or request.form.get("username") or "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE LOWER(username) = %s AND is_active = 1", (email,)
        ).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            login_user(user)
            g.user = user
            log_action("LOGIN", "users", user["user_id"], f"{user['username']} logged in")
            return redirect(safe_next_url(next_url, "/"))
        flash(BAD_LOGIN, "danger")

    return render_template("login.html", next_url=next_url)


@bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
