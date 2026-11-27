"""
tests/test_phase2.py
Automated checks for Phase 2. Run from the project folder:

    python -m unittest tests.test_phase2 -v

Uses a temporary copy of the database, so your real tracebite.db is never touched.
"""

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import _common  # noqa: E402  (creates the shared test app + temp database)
from database import db as dbmod  # noqa: E402
from utils.audit import log_action  # noqa: E402
from utils.helpers import friendly_db_error, next_number, safe_next_url  # noqa: E402
from utils.validators import Validator  # noqa: E402


class Phase2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _common.app

    def setUp(self):
        self.client = self.app.test_client()

    # -- helpers
    def token(self, client=None):
        client = client or self.client
        with client.session_transaction() as s:
            s["csrf_token"] = "test-token"
        return "test-token"

    def login(self, username="owner@tracebite.com", password="owner123"):
        return self.client.post("/login", data={"email": username, "password": password,
                                                "csrf_token": self.token()})

    # -- database / startup
    def test_database_created_with_foreign_keys_on(self):
        self.assertTrue(_common.DB_PATH.exists())
        with self.app.app_context():
            self.assertEqual(dbmod.get_db().execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_restart_does_not_overwrite_data(self):
        c = sqlite3.connect(_common.DB_PATH)
        c.execute("UPDATE customers SET contact_number='1111111111' WHERE customer_id=1")
        c.commit(); c.close()
        self.assertIn("untouched", dbmod.init_db())
        c = sqlite3.connect(_common.DB_PATH)
        self.assertEqual(c.execute("SELECT contact_number FROM customers WHERE customer_id=1").fetchone()[0], "1111111111")
        c.close()

    def test_transaction_rolls_back_on_error(self):
        with self.app.app_context():
            try:
                with dbmod.transaction() as db:
                    db.execute("INSERT INTO customers (customer_name, contact_number) VALUES ('Temp Co','9999999999')")
                    db.execute("INSERT INTO customers (customer_name, contact_number) VALUES ('Temp Co','9999999999')")  # duplicate
            except sqlite3.IntegrityError:
                pass
            self.assertIsNone(dbmod.query_one("SELECT 1 FROM customers WHERE customer_name='Temp Co'"))

    def test_transaction_commits(self):
        with self.app.app_context():
            with dbmod.transaction() as db:
                db.execute("INSERT INTO customers (customer_name, contact_number) VALUES ('Saved Co','9999999998')")
            self.assertIsNotNone(dbmod.query_one("SELECT 1 FROM customers WHERE customer_name='Saved Co'"))

    # -- web
    def test_health_is_public(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["status"], "ok")

    def test_login_required(self):
        r = self.client.get("/status")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login", r.headers["Location"])
        r = self.client.get("/status", headers={"X-Requested-With": "fetch"})
        self.assertEqual(r.status_code, 401)

    def test_wrong_password_rejected(self):
        r = self.login(password="wrong")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Incorrect email ID or password", r.data)

    def test_login_page_asks_email_and_hides_demo_details(self):
        html = self.app.test_client().get("/login").get_data(as_text=True)
        self.assertIn("Email ID", html)
        self.assertIn('type="email"', html)
        self.assertIn("Password", html)
        for secret in ("salesman123", "factoryadmin123", "productionsupervisor123", "accountant123", "owner123", "Demo accounts", "demo-login"):
            self.assertNotIn(secret, html)

    def test_all_five_role_logins_work(self):
        creds = [
            ("salesman@tracebite.com", "salesman123", "Salesman"),
            ("factoryadmin@tracebite.com", "factoryadmin123", "Factory Admin"),
            ("productionsupervisor@tracebite.com", "productionsupervisor123", "Production Supervisor"),
            ("accountant@tracebite.com", "accountant123", "Accountant / Auditor"),
            ("owner@tracebite.com", "owner123", "Owner"),
        ]
        for email, pw, label in creds:
            c = self.app.test_client()
            tok = self.token(c)
            r = c.post("/login", data={"email": email, "password": pw, "csrf_token": tok}, follow_redirects=True)
            self.assertEqual(r.status_code, 200, email)
            self.assertIn(label, r.get_data(as_text=True), email)

    def test_login_logout_and_status_page(self):
        r = self.login()
        self.assertEqual(r.status_code, 302)
        r = self.client.get("/status")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"customer_orders", r.data)
        r = self.client.post("/logout", data={"csrf_token": self.token()})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get("/status").status_code, 302)

    def test_login_is_audited(self):
        self.login()
        c = sqlite3.connect(_common.DB_PATH)
        row = c.execute("SELECT actor FROM audit_logs WHERE action='LOGIN' ORDER BY log_id DESC").fetchone()
        c.close()
        self.assertEqual(row[0], "owner@tracebite.com")

    def test_csrf_blocks_post_without_token(self):
        r = self.client.post("/login", data={"email": "owner@tracebite.com", "password": "owner123"})
        self.assertEqual(r.status_code, 400)

    def test_unknown_page_is_404(self):
        self.login()
        self.assertEqual(self.client.get("/no-such-page").status_code, 404)

    def test_manual_sql_change_shows_on_website(self):
        self.login()
        c = sqlite3.connect(_common.DB_PATH)
        c.execute("UPDATE settings SET setting_value='7' WHERE setting_key='tax_rate_percent'")
        c.commit(); c.close()
        self.assertIn(b"tax_rate_percent</td><td>7<", self.client.get("/status").data)
        c = sqlite3.connect(_common.DB_PATH)                     # put the demo value back for the other tests
        c.execute("UPDATE settings SET setting_value='5' WHERE setting_key='tax_rate_percent'")
        c.commit(); c.close()

    def test_safe_next_url(self):
        self.assertEqual(safe_next_url("/orders"), "/orders")
        self.assertEqual(safe_next_url("//evil.com"), "/")
        self.assertEqual(safe_next_url("https://evil.com"), "/")

    # -- utilities
    def test_next_number(self):
        with self.app.app_context():
            self.assertEqual(next_number("order", 2026), "ORD-2026-0008")
            self.assertEqual(next_number("batch", 2026), "BATCH-2026-006")
            self.assertEqual(next_number("invoice", 2026), "INV-2026-0003")
            self.assertEqual(next_number("dispatch", 2026), "DSP-2026-0004")
            self.assertEqual(next_number("order", 2027), "ORD-2027-0001")

    def test_log_action_system_actor(self):
        with self.app.test_request_context("/"):
            from flask import g
            g.user = None
            log_action("CREATE", "customers", 99, "test entry")
            row = dbmod.query_one("SELECT actor FROM audit_logs WHERE record_id=99 AND details='test entry'")
            self.assertEqual(row["actor"], "system")
            with self.assertRaises(ValueError):
                log_action("EXPLODE", "customers")

    def test_friendly_errors(self):
        self.assertIn("already exists", friendly_db_error(sqlite3.IntegrityError("UNIQUE constraint failed: customers.customer_name")))
        self.assertIn("linked", friendly_db_error(sqlite3.IntegrityError("FOREIGN KEY constraint failed")))
        self.assertIn("allowed range", friendly_db_error(sqlite3.IntegrityError("CHECK constraint failed: quantity >= 0")))

    def test_validator(self):
        data = {"name": "  Fresh Mart ", "phone": "98765 00001", "email": "A@B.com", "qty": "12.5",
                "bad_qty": "-3", "zero": "0", "nan": "nan", "d": "2026-11-21", "bad_d": "2026-13-45",
                "old_d": "1999-01-01", "status": "Paid", "cid": "1", "ghost": "999"}
        with self.app.app_context():
            v = Validator(data)
            self.assertEqual(v.text("name", "Name"), "Fresh Mart")
            self.assertEqual(v.phone("phone", "Phone"), "98765 00001")
            self.assertEqual(v.email("email", "Email"), "a@b.com")
            self.assertEqual(v.number("qty", "Qty"), 12.5)
            self.assertEqual(v.date("d", "Date"), "2026-11-21")
            self.assertEqual(v.choice("status", "Status", ["Paid", "Unpaid"]), "Paid")
            self.assertEqual(v.record_id("cid", "Customer", dbmod.get_db(), "customers", "customer_id"), 1)
            self.assertTrue(v.ok)
            v = Validator(data)
            v.number("bad_qty", "Quantity"); v.number("zero", "Quantity2", positive=True)
            v.number("nan", "NaN"); v.date("bad_d", "Bad date"); v.date("old_d", "Old date")
            v.text("missing", "Missing"); v.phone("name", "Phone2")
            v.choice("status", "Status2", ["Cash"]); v.record_id("ghost", "Customer", dbmod.get_db(), "customers", "customer_id")
            v.date("d", "Late date", not_before="2026-12-01")
            self.assertEqual(len(v.errors), 10)


if __name__ == "__main__":
    unittest.main()
