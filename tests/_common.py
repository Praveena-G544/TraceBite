"""
tests/_common.py
One shared test app + temporary database for ALL test files, so they can be
run together:   python -m unittest discover -s tests -t . -v
Your real tracebite.db is never touched.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database import db as dbmod  # noqa: E402

_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
dbmod.DATABASE_PATH = Path(_tmp.name) / "test.db"     # redirect BEFORE the app is created

import app as app_module  # noqa: E402

app = app_module.app
app.config["TESTING"] = True
DB_PATH = dbmod.DATABASE_PATH


# ---------------------------------------------------------------------
# Shared helpers for the module tests
# ---------------------------------------------------------------------
import re        # noqa: E402
import sqlite3   # noqa: E402


def db_query(sql, params=()):
    """Read straight from the test database file (like VS Code would)."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return rows


class Client:
    """A logged-in test browser that sends JSON like static/js/crud.js does."""

    def __init__(self, username, password):
        self.c = app.test_client()
        with self.c.session_transaction() as s:
            s["csrf_token"] = "x"
        self.c.post("/login", data={"username": username, "password": password, "csrf_token": "x"})

    def token(self):
        html = self.c.get("/dashboard").get_data(as_text=True)
        return re.search(r'name="csrf-token" content="(\w+)"', html).group(1)

    def api(self, method, url, payload=None):
        r = self.c.open(url, method=method, json=payload,
                        headers={"X-CSRF-Token": self.token(), "X-Requested-With": "fetch"})
        return r.status_code, r.get_json()

    def page(self, url):
        return self.c.get(url).get_data(as_text=True)
