"""
tests/_common.py
One shared test app + temporary PostgreSQL test database (tracebite_test) for ALL test files:
    python -m unittest discover -s tests -t . -v
Your real PostgreSQL `tracebite` database is never touched.
"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database import db as dbmod  # noqa: E402

# Redirect to the dedicated test database BEFORE importing app (which runs init_db())
TEST_DB_NAME = os.environ.get("PGTESTDATABASE", dbmod.PGTESTDATABASE)
dbmod.PGDATABASE = TEST_DB_NAME
dbmod._ensure_database_exists(TEST_DB_NAME)

# Start each test run with a clean demo database in tracebite_test
_init_conn = dbmod.get_connection(TEST_DB_NAME)
_init_conn.executescript("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;")
_init_conn.close()

import app as app_module  # noqa: E402

app = app_module.app
app.config["TESTING"] = True
DB_PATH = dbmod.DATABASE_PATH


def get_test_conn():
    return dbmod.get_connection(TEST_DB_NAME)


def db_query(sql, params=()):
    """Read straight from the PostgreSQL test database."""
    conn = get_test_conn()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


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
