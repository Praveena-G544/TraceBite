"""
app.py
------
Starts TraceBite.   Run:   python app.py     then open http://127.0.0.1:5000

What happens here:
  1. create_app() builds the Flask app and loads config.py
  2. init_db() creates tracebite.db the FIRST time only (never overwrites)
  3. before-request hooks: load logged-in user, CSRF check, login gate
  4. template filters/globals (money, dates, sidebar menu, ...)
  5. error pages (HTML for browsers, JSON for fetch calls)
  6. every module listed in config.BLUEPRINT_MODULES is registered (one file per page group in routes/)

Depends on: config.py, database/db.py, utils/*, routes/*, templates/*
"""

import importlib
import secrets

import psycopg

from flask import Flask, abort, g, jsonify, render_template, request, session
from werkzeug.exceptions import HTTPException

import config
from database.db import close_db, init_db
from utils import helpers
from utils.auth import load_current_user, require_login


def create_app():
    app = Flask(__name__)
    app.config.from_object(config.Config)

    print(init_db())                       # creates DB on first run only
    app.teardown_appcontext(close_db)

    register_request_hooks(app)
    register_template_helpers(app)
    register_error_handlers(app)
    register_blueprints(app)
    return app


# ---------------------------------------------------------------------
def csrf_token():
    """Secret value that every POST form must send back (stops forged requests)."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def register_request_hooks(app):
    @app.before_request
    def _load_user():
        if request.endpoint != "static":
            load_current_user()

    @app.before_request
    def _check_csrf():
        if not app.config["CSRF_ENABLED"] or request.method in ("GET", "HEAD", "OPTIONS"):
            return
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
        expected = session.get("csrf_token", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, "Your session security token is missing or has expired. "
                       "Please reload the page and try again.")

    @app.before_request
    def _login_gate():
        return require_login()


def register_template_helpers(app):
    app.add_template_filter(helpers.money, "money")
    app.add_template_filter(helpers.nice_date, "nice_date")
    app.add_template_filter(helpers.nice_datetime, "nice_datetime")
    app.add_template_filter(helpers.status_slug, "status_slug")
    app.add_template_filter(helpers.fmt_qty, "qty")
    app.add_template_filter(helpers.fmt_code, "code")
    app.add_template_filter(lambda r: config.ROLE_LABELS.get(r, str(r or "").replace("_", " ").title()), "role_label")

    def can(*roles):
        """In templates:  {% if can("factory_admin", "owner") %} ... (owner always passes)"""
        user = g.get("user")
        return bool(user and (user["role"] == "owner" or user["role"] in roles))

    @app.context_processor
    def inject_globals():
        settings = {}
        unread = {"count": 0, "rows": []}
        user = g.get("user")
        try:
            if request.endpoint not in (None, "static"):
                settings = helpers.get_settings()
                if user is not None and user["role"] in ("owner", "factory_admin", "production_supervisor"):
                    unread = helpers.get_unread_alerts()
        except psycopg.Error:
            pass                       # never let a broken DB break the error page itself
        nav_items = config.nav_for_role(user["role"]) if user else []
        return {
            "app_name": app.config["APP_NAME"],
            "app_tagline": app.config["APP_TAGLINE"],
            "disclaimer": app.config["DISCLAIMER"],
            "csrf_token": csrf_token,
            "can": can,
            "current_user": user,
            "nav_items": nav_items,
            "role_labels": config.ROLE_LABELS,
            "settings": settings,
            "unread_alerts": unread,
            "today": helpers.today_str(),
            "ORDER_STATUSES": config.ORDER_STATUSES,
            "BATCH_STATUSES": config.BATCH_STATUSES,
            "INVOICE_STATUSES": config.INVOICE_STATUSES,
            "DISPATCH_STATUSES": config.DISPATCH_STATUSES,
            "PAYMENT_METHODS": config.PAYMENT_METHODS,
            "MATERIAL_CATEGORIES": config.MATERIAL_CATEGORIES,
            "MATERIAL_UNITS": config.MATERIAL_UNITS,
        }


def register_error_handlers(app):
    def respond(code, title, message):
        if helpers.wants_json():
            return jsonify({"success": False, "message": message, "errors": {}}), code
        return render_template("errors/error.html", code=code, title=title, message=message), code

    @app.errorhandler(HTTPException)
    def handle_http(error):
        titles = {400: "Request not accepted", 403: "Access denied", 404: "Page not found",
                  405: "Method not allowed"}
        return respond(error.code, titles.get(error.code, error.name), error.description)

    @app.errorhandler(psycopg.IntegrityError)
    def handle_integrity(error):
        # duplicate / linked / out-of-range data: the user can fix it, so not a 500
        return respond(409, "Action not allowed", helpers.friendly_db_error(error))

    @app.errorhandler(psycopg.Error)
    def handle_db(error):
        app.logger.exception("Database error")
        return respond(500, "Database problem", helpers.friendly_db_error(error))

    @app.errorhandler(Exception)
    def handle_unexpected(error):
        app.logger.exception("Unexpected error")
        return respond(500, "Something went wrong",
                       "An unexpected error occurred. The details are in the terminal window.")


def register_blueprints(app):
    """Every module listed in config.BLUEPRINT_MODULES must exist and define `bp`."""
    for name in config.BLUEPRINT_MODULES:
        module = importlib.import_module(f"routes.{name}")
        app.register_blueprint(module.bp)


app = create_app()

if __name__ == "__main__":
    app.run(host=config.Config.HOST, port=config.Config.PORT, debug=config.Config.DEBUG)
