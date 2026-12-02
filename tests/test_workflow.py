"""
tests/test_workflow.py
End-to-end acceptance tests (Phase 6). Run from the project folder:

    python -m unittest tests.test_workflow -v

  1. WorkflowTest      - the 16-step workflow of the project brief, step by step
  2. ManualSqlTests    - data changed by hand in the database file shows up on the website
  3. SqlExamplesTests  - every example in database/sql_examples.sql really runs
  4. SiteTests         - every link on every page works; no page prints "None"
  5. ZIntegrityTests   - after ALL tests, the database still passes verify_database.py

Uses a temporary database copy - your real tracebite.db is never touched.
"""

import re
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import _common  # noqa: E402
from database import verify_database  # noqa: E402

db_query = _common.db_query
Client = _common.Client
TODAY = date.today().strftime("%Y-%m-%d")
LATER = (date.today() + timedelta(days=14)).strftime("%Y-%m-%d")
ROOT = Path(__file__).resolve().parents[1]


def one(sql, params=()):
    return db_query(sql, params)[0][0]


class WorkflowTest(unittest.TestCase):
    """Steps 1-16 of section 12 'FUNCTIONAL TESTING' in the project brief."""

    def test_the_sixteen_step_workflow(self):
        salesman = Client("salesman@tracebite.com", "salesman123")
        manager = Client("factoryadmin@tracebite.com", "factoryadmin123")
        operator = Client("productionsupervisor@tracebite.com", "productionsupervisor123")
        accountant = Client("accountant@tracebite.com", "accountant123")
        admin = Client("owner@tracebite.com", "owner123")
        ok = lambda response, code=200: (self.assertEqual(response[0], code, response[1]), response[1])[1]

        # 1. Add a supplier (owner)
        supplier = ok(admin.api("POST", "/api/suppliers", {"supplier_name": "Workflow Mills Pvt Ltd", "contact_number": "98111 22233",
                      "email": "sales@workflowmills.example", "supplied_material_details": "Flour and sugar"}), 201)["id"]
        self.assertEqual(one("SELECT supplier_name FROM suppliers WHERE supplier_id=?", (supplier,)), "Workflow Mills Pvt Ltd")
        self.assertIn("Workflow Mills Pvt Ltd", operator.page("/suppliers"))

        # 2. Add raw materials associated with that supplier (production supervisor)
        flour = ok(operator.api("POST", "/api/inventory", {"material_name": "Workflow Flour", "category": "Dry Ingredient", "unit": "kg",
                   "supplier_id": supplier, "unit_cost": 40, "min_stock_level": 50}), 201)["id"]
        sugar = ok(operator.api("POST", "/api/inventory", {"material_name": "Workflow Sugar", "category": "Dry Ingredient", "unit": "kg",
                   "supplier_id": supplier, "unit_cost": 48, "min_stock_level": 20}), 201)["id"]
        self.assertEqual(one("SELECT COUNT(*) FROM raw_materials WHERE supplier_id=?", (supplier,)), 2)
        self.assertIn("Workflow Flour", operator.page(f"/suppliers/{supplier}"))                 # supplier page lists its materials

        # 3. Record incoming inventory (production supervisor)
        ok(operator.api("POST", f"/api/inventory/{flour}/receive", {"quantity": 300, "note": "Invoice WM-1001"}))
        ok(operator.api("POST", f"/api/inventory/{sugar}/receive", {"quantity": 120, "note": "Invoice WM-1001"}))
        self.assertEqual((one("SELECT quantity FROM raw_materials WHERE material_id=?", (flour,)),
                          one("SELECT quantity FROM raw_materials WHERE material_id=?", (sugar,))), (300, 120))

        # 4. Create a customer (factory admin)
        customer = ok(manager.api("POST", "/api/customers", {"customer_name": "Workflow Cafe", "contact_number": "98765 43210",
                      "email": "orders@workflowcafe.example", "address": "5 Test Lane, Pune"}), 201)["id"]

        # 5. Salesman submits an order; Factory Admin verifies & confirms it
        order = ok(salesman.api("POST", "/api/orders", {"customer_id": customer, "order_date": TODAY, "required_delivery_date": LATER,
                   "items": [{"product_name": "Workflow Cookies 200g", "quantity": 100, "unit": "packs", "unit_price": 90}]}), 201)
        order_id = order["id"]
        order_number = one("SELECT order_number FROM customer_orders WHERE order_id=?", (order_id,))
        self.assertEqual((one("SELECT total_amount FROM customer_orders WHERE order_id=?", (order_id,)), self.status(order_id)), (9000, "Pending"))
        self.assertIn("Workflow Cafe", salesman.page("/customers"))
        ok(manager.api("POST", f"/api/orders/{order_id}/status", {"status": "Confirmed"}))
        item_id = one("SELECT item_id FROM order_items WHERE order_id=?", (order_id,))

        # 6. Create a production batch linked to the order (production supervisor)
        batch = ok(operator.api("POST", "/api/production", {"order_id": order_id, "order_item_id": item_id, "planned_quantity": 100}), 201)["id"]
        batch_code = one("SELECT batch_code FROM production_batches WHERE batch_id=?", (batch,))
        self.assertEqual(one("SELECT order_id FROM production_batches WHERE batch_id=?", (batch,)), order_id)
        ok(operator.api("POST", f"/api/production/{batch}/status", {"status": "In Progress"}))
        self.assertEqual(self.status(order_id), "In Production")

        # 7. Record raw material consumption
        ok(operator.api("PUT", f"/api/production/{batch}/materials", {"materials": [
            {"material_id": flour, "quantity_used": 60}, {"material_id": sugar, "quantity_used": 25}]}))

        # 8. Verify inventory quantity changes (and are not deducted twice when saved again)
        ok(operator.api("PUT", f"/api/production/{batch}/materials", {"materials": [
            {"material_id": flour, "quantity_used": 60}, {"material_id": sugar, "quantity_used": 25}]}))
        self.assertEqual((one("SELECT quantity FROM raw_materials WHERE material_id=?", (flour,)),
                          one("SELECT quantity FROM raw_materials WHERE material_id=?", (sugar,))), (240, 95))
        self.assertEqual(one("SELECT COUNT(*) FROM material_transactions WHERE batch_id=? AND transaction_type='CONSUMPTION'", (batch,)), 2)

        # 9. Perform quality inspection (first a failure with a corrective action, then a passing re-test)
        ok(operator.api("POST", "/api/quality", {"batch_id": batch, "inspection_date": TODAY, "inspector_id": 3, "quality_parameter": "Moisture content",
           "expected_value": "<= 5 %", "observed_value": "6.1 %", "result": "Fail", "corrective_action": "Baked 3 more minutes"}), 201)
        status, body = operator.api("POST", f"/api/production/{batch}/approve")
        self.assertEqual(status, 409)                                                           # cannot approve with an open failure
        ok(operator.api("POST", "/api/quality", {"batch_id": batch, "inspection_date": TODAY, "inspector_id": 3, "quality_parameter": "Moisture content",
           "expected_value": "<= 5 %", "observed_value": "4.2 %", "result": "Pass"}), 201)
        ok(operator.api("POST", "/api/quality", {"batch_id": batch, "inspection_date": TODAY, "inspector_id": 3, "quality_parameter": "Net weight",
           "expected_value": "200 g +/- 3", "observed_value": "201 g", "result": "Pass"}), 201)

        # 10. Approve the batch if all required checks pass
        ok(operator.api("POST", f"/api/production/{batch}/approve"))
        self.assertEqual(one("SELECT quality_status FROM production_batches WHERE batch_id=?", (batch,)), "Approved")

        # 11. Complete production with actual output and wastage
        ok(operator.api("POST", f"/api/production/{batch}/status", {"status": "Completed", "actual_quantity": 102, "wastage_quantity": 2, "completion_date": TODAY}))
        self.assertEqual((one("SELECT status FROM production_batches WHERE batch_id=?", (batch,)), self.status(order_id)), ("Completed", "Completed"))

        # 12. Generate a GST invoice (5 % tax from Settings) - Factory Admin
        invoice = ok(manager.api("POST", "/api/invoices", {"order_id": order_id}), 201)["id"]
        inv = db_query("SELECT * FROM invoices WHERE invoice_id=?", (invoice,))[0]
        self.assertEqual((inv["subtotal"], inv["tax_amount"], inv["total_amount"], inv["status"]), (9000, 450, 9450, "Unpaid"))
        self.assertEqual(one("SELECT order_id FROM invoices WHERE invoice_id=?", (invoice,)), order_id)
        self.assertEqual(manager.api("POST", "/api/invoices", {"order_id": order_id})[0], 409)   # no duplicate invoice

        # 13. Record a partial payment - Factory Admin
        ok(manager.api("POST", "/api/payments", {"invoice_id": invoice, "amount": 4000, "payment_date": TODAY, "payment_method": "Bank Transfer",
           "reference_number": "NEFT-WF-1"}), 201)
        self.assertEqual(one("SELECT status FROM invoices WHERE invoice_id=?", (invoice,)), "Partially Paid")
        self.assertEqual(manager.api("POST", "/api/payments", {"invoice_id": invoice, "amount": 5450.01, "payment_date": TODAY,
                                                              "payment_method": "UPI"})[0], 409)     # cannot exceed the balance

        # 14. Record dispatch (more than produced is refused, then Ready -> Dispatched -> Delivered) - Factory Admin
        self.assertEqual(manager.api("POST", "/api/dispatch", {"batch_id": batch, "quantity": 103, "dispatch_date": TODAY})[0], 422)
        self.assertEqual(manager.api("POST", "/api/dispatch", {"batch_id": batch, "quantity": 101, "dispatch_date": TODAY})[0], 422)   # more than ordered
        dispatch = ok(manager.api("POST", "/api/dispatch", {"batch_id": batch, "quantity": 100, "dispatch_date": TODAY}), 201)["id"]
        ok(manager.api("POST", f"/api/dispatch/{dispatch}/status", {"status": "Dispatched", "transporter": "Workflow Logistics", "tracking_number": "WL-7788"}))
        self.assertEqual(self.status(order_id), "Dispatched")
        ok(manager.api("POST", f"/api/dispatch/{dispatch}/status", {"status": "Delivered", "delivered_date": TODAY}))
        self.assertEqual(self.status(order_id), "Delivered")

        # 15. Complete the payment
        ok(manager.api("POST", "/api/payments", {"invoice_id": invoice, "amount": 5450, "payment_date": TODAY, "payment_method": "UPI", "reference_number": "UPI-WF-2"}), 201)
        self.assertEqual(one("SELECT status FROM invoices WHERE invoice_id=?", (invoice,)), "Paid")

        # 16. View the complete order traceability report (Accountant / Auditor read-only)
        html = accountant.page(f"/reports/trace/{order_id}")
        for expected in (order_number, "Workflow Cafe", batch_code, "Workflow Flour", "Workflow Sugar", "Workflow Mills Pvt Ltd",
                         "Invoice WM-1001", "Moisture content", "Baked 3 more minutes", "All required checks have passed", inv["invoice_number"],
                         "WL-7788", "NEFT-WF-1", "UPI-WF-2", "Total paid", "Rs. 9,450.00"):
            self.assertIn(expected, html, expected)
        self.assertIn("Consumption", html)                                                    # the stock movements of the batch
        # the audit log names who did each step
        who = {r[0] for r in db_query("SELECT DISTINCT actor FROM audit_logs WHERE details LIKE ? OR details LIKE ?", (f"%{order_number}%", f"%{batch_code}%"))}
        self.assertTrue({"salesman@tracebite.com", "factoryadmin@tracebite.com", "productionsupervisor@tracebite.com"} <= who, who)
        # and the same journey is available from the material side (recall check)
        self.assertIn("Workflow Cafe", accountant.page(f"/reports/trace/material/{flour}"))
        # the whole database is consistent after the workflow
        conn = _common.get_test_conn()
        failures = [name for name, passed, _, _ in verify_database.run_checks(conn) if not passed]
        conn.close()
        self.assertEqual(failures, [])

    @staticmethod
    def status(order_id):
        return one("SELECT status FROM customer_orders WHERE order_id=?", (order_id,))


class ManualSqlTests(unittest.TestCase):
    """The website must reflect changes made directly in tracebite.db (e.g. from VS Code)."""

    @classmethod
    def setUpClass(cls):
        cls.manager = Client("factoryadmin@tracebite.com", "factoryadmin123")
        cls.owner = Client("owner@tracebite.com", "owner123")
        cls.operator = Client("productionsupervisor@tracebite.com", "productionsupervisor123")

    def sql(self, statement, params=()):
        conn = _common.get_test_conn()
        try:
            cur = conn.execute(statement, params)
            return cur
        finally:
            conn.close()

    def test_insert_update_delete_select_round_trip(self):
        # INSERT by hand -> visible on the website (list, search and detail page)
        cur = self.sql("INSERT INTO customers (customer_name, contact_number, email) VALUES ('Hand Inserted Co', '9000011111', 'hand@inserted.example')")
        cid = cur.lastrowid
        self.assertIn("Hand Inserted Co", self.manager.page("/customers"))
        self.assertIn("Hand Inserted Co", self.manager.page("/customers?q=inserted"))
        self.assertIn("hand@inserted.example", self.manager.page(f"/customers/{cid}"))
        # website edit -> visible to SELECT
        self.assertEqual(self.manager.api("PUT", f"/api/customers/{cid}", {"customer_name": "Hand Inserted Co", "contact_number": "9000022222"})[0], 200)
        self.assertEqual(one("SELECT contact_number FROM customers WHERE customer_id=?", (cid,)), "9000022222")
        # UPDATE by hand -> visible on the website
        self.sql("UPDATE customers SET customer_name = 'Hand Renamed Co' WHERE customer_id = ?", (cid,))
        html = self.manager.page("/customers")
        self.assertIn("Hand Renamed Co", html)
        self.assertNotIn("Hand Inserted Co", html)
        # DELETE by hand -> gone from the website, API says 404
        self.sql("DELETE FROM customers WHERE customer_id = ?", (cid,))
        self.assertNotIn("Hand Renamed Co", self.manager.page("/customers"))
        self.assertEqual(self.manager.api("DELETE", f"/api/customers/{cid}")[0], 404)
        self.assertEqual(self.manager.c.get(f"/customers/{cid}").status_code, 404)

    def test_manual_changes_in_other_modules_show_up(self):
        self.sql("UPDATE customer_orders SET status = 'Confirmed', notes = 'Edited in VS Code' WHERE order_id = 6")
        html = self.manager.page("/orders/6")
        self.assertIn("Edited in VS Code", html)
        self.assertIn("Confirmed", html)
        self.sql("UPDATE customer_orders SET status = 'Pending', notes = 'Demo order - waiting for confirmation' WHERE order_id = 6")
        self.sql("UPDATE settings SET setting_value = '12' WHERE setting_key = 'tax_rate_percent'")
        self.assertIn('data-default="12.0"', self.manager.page("/invoices"))
        self.sql("UPDATE settings SET setting_value = '5' WHERE setting_key = 'tax_rate_percent'")
        self.sql("UPDATE raw_materials SET min_stock_level = 900 WHERE material_name = 'Wheat Flour'")
        self.assertIn("Wheat Flour", self.manager.page("/inventory?status=low").split("Recent stock movements")[0])
        self.sql("UPDATE raw_materials SET min_stock_level = 100 WHERE material_name = 'Wheat Flour'")
        self.assertNotIn("Wheat Flour", self.manager.page("/inventory?status=low").split("Recent stock movements")[0])

    def test_database_refuses_bad_manual_changes_when_foreign_keys_are_on(self):
        for statement in ("UPDATE raw_materials SET quantity = -1 WHERE material_id = 1",
                          "DELETE FROM customers WHERE customer_id = 1",
                          "INSERT INTO payments (invoice_id, payment_date, amount, payment_method) VALUES (999, '2026-01-01', 5, 'Cash')",
                          "INSERT INTO production_batches (batch_code, order_id, product_name, planned_quantity, status) VALUES ('B-X', 1, 'X', 5, 'Flying')"):
            with self.assertRaises(psycopg.IntegrityError, msg=statement):
                self.sql(statement)

    def test_health_check_notices_a_hand_edited_stock_level(self):
        sid = self.owner.api("POST", "/api/suppliers", {"supplier_name": "Health Check Supplier", "contact_number": "9000000055"})[1]["id"]
        mid = self.operator.api("POST", "/api/inventory", {"material_name": "Health Check Rice", "category": "Dry", "unit": "kg", "supplier_id": sid,
                                "unit_cost": 5, "min_stock_level": 1, "opening_quantity": 10})[1]["id"]
        conn = _common.get_test_conn()
        failing = lambda: [n for n, passed, _, _ in verify_database.run_checks(conn) if not passed]
        self.assertEqual(failing(), [])
        conn.execute("UPDATE raw_materials SET quantity = quantity + 5 WHERE material_id = %s", (mid,))      # stock changed, history not
        self.assertEqual(failing(), ["Stock equals the sum of its stock movements"])
        conn.execute("INSERT INTO material_transactions (material_id, transaction_type, quantity_change, balance_after, reference_note) "
                     "VALUES (%s, 'ADJUSTMENT', 5, 15, 'Fixed by hand')", (mid,))                              # now the history agrees again
        self.assertEqual(failing(), [])
        conn.close()
        self.assertIn("Fixed by hand", self.operator.page(f"/inventory/{mid}"))
        self.owner.api("DELETE", f"/api/inventory/{mid}")
        self.owner.api("DELETE", f"/api/suppliers/{sid}")

    def test_restart_keeps_manual_data(self):
        self.sql("INSERT INTO customers (customer_name, contact_number) VALUES ('Survives Restart', '9000033333')")
        from database import db as dbmod
        self.assertIn("untouched", dbmod.init_db())                       # what python app.py does on every start
        self.assertIn("Survives Restart", self.manager.page("/customers"))
        self.sql("DELETE FROM customers WHERE customer_name = 'Survives Restart'")


class SqlExamplesTests(unittest.TestCase):
    """Every statement in database/sql_examples.sql must run (or fail, where marked EXPECT ERROR)."""

    @staticmethod
    def statements():
        buffer, expect_error, result = "", False, []
        for line in (ROOT / "database" / "sql_examples.sql").read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("--"):
                if line.strip() == "-- EXPECT ERROR":
                    expect_error = True
                continue
            if not line.strip() and not buffer:
                continue
            buffer += line + "\n"
            if line.rstrip().endswith(";"):
                result.append((buffer.strip(), expect_error))
                buffer, expect_error = "", False
        return result

    def test_all_examples_run_on_a_fresh_demo_database(self):
        examples_db = f"{_common.TEST_DB_NAME}_examples"
        _common.dbmod._ensure_database_exists(examples_db)
        conn = _common.dbmod.get_connection(examples_db)
        try:
            conn.executescript("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;")
            conn.executescript((ROOT / "database" / "schema.sql").read_text(encoding="utf-8"))
            conn.executescript((ROOT / "database" / "seed.sql").read_text(encoding="utf-8"))
            statements = self.statements()
            self.assertGreaterEqual(len(statements), 35)
            self.assertGreaterEqual(sum(1 for _, bad in statements if bad), 5)
            returned = []                                              # (statement, rows) of every statement that ran
            for sql, expect_error in statements:
                if expect_error:
                    with self.assertRaises(psycopg.Error, msg=sql):
                        conn.execute(sql)
                else:
                    cur = conn.execute(sql)
                    rows = cur.fetchall() if cur.description is not None else []
                    returned.append((sql, rows))
            rows_of = lambda start: next(rows for sql, rows in returned if sql.startswith(start))
            # spot-check a few results so the examples are not just "running", but right
            self.assertEqual(len(rows_of("SELECT customer_id, customer_name")), 5)                                         # A1
            self.assertEqual({r[0] for r in rows_of("SELECT m.material_name, m.quantity, m.unit, m.min_stock_level")},      # A3
                             {"Cocoa Powder", "Packaging Film"})
            self.assertEqual(rows_of("SELECT m.material_name, m.quantity, SUM(t.quantity_change) AS history"), [])         # B5: consistent
            self.assertEqual(rows_of("SELECT * FROM v_order_overview")[0][0][:4], "ORD-")                                  # E4
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM customers WHERE customer_name LIKE 'Sample%'").fetchone()[0], 0)   # cleaned up
            self.assertEqual(conn.execute("SELECT conname FROM pg_constraint WHERE NOT convalidated").fetchall(), [])
            # (a database built straight from the .sql files still has placeholder passwords - the app hashes them on first start)
            self.assertEqual([n for n, ok, _, _ in verify_database.run_checks(conn) if not ok and "hashed password" not in n], [])
        finally:
            conn.close()


class SiteTests(unittest.TestCase):
    def test_every_link_works_and_no_page_prints_none(self):
        admin = Client("owner@tracebite.com", "owner123")
        seen, queue, problems = set(), ["/dashboard", "/reports", "/status"], []
        while queue and len(seen) < 600:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            response = admin.c.get(url, follow_redirects=True)
            if response.status_code >= 400:
                problems.append((url, response.status_code))
                continue
            if "text/html" not in response.content_type:
                continue
            html = response.get_data(as_text=True)
            if re.search(r">\s*None\s*<", html) or "{{" in html or "{%" in html:
                problems.append((url, "page shows None or unrendered template code"))
            for href in re.findall(r'href="(/[^"#]*)"', html):
                href = href.replace("&amp;", "&")
                if href.startswith("/static/") or href == "/logout" or "format=csv" in href or href in seen:
                    continue
                queue.append(href)
        self.assertEqual(problems, [])
        self.assertGreater(len(seen), 60)                                               # the crawl really reached the whole site

    def test_role_based_access_matrix_across_all_five_roles(self):
        matrix = [
            ("salesman@tracebite.com", "salesman123",
             {"/dashboard", "/customers", "/orders"},
             {"/suppliers", "/inventory", "/production", "/quality", "/invoices", "/dispatch", "/payments", "/reports", "/settings"}),
            ("factoryadmin@tracebite.com", "factoryadmin123",
             {"/dashboard", "/customers", "/inventory", "/orders", "/invoices", "/dispatch", "/payments"},
             {"/suppliers", "/production", "/quality", "/reports", "/settings"}),
            ("productionsupervisor@tracebite.com", "productionsupervisor123",
             {"/dashboard", "/suppliers", "/inventory", "/production", "/quality"},
             {"/customers", "/orders", "/invoices", "/dispatch", "/payments", "/reports", "/settings"}),
            ("accountant@tracebite.com", "accountant123",
             {"/dashboard", "/reports", "/reports/sales", "/reports/gst", "/reports/stock", "/reports/purchases", "/reports/collections", "/reports/outstanding", "/reports/audit"},
             {"/customers", "/suppliers", "/inventory", "/orders", "/production", "/quality", "/dispatch", "/settings"}),
            ("owner@tracebite.com", "owner123",
             {"/dashboard", "/customers", "/suppliers", "/inventory", "/orders", "/production", "/quality", "/invoices", "/dispatch", "/payments", "/reports", "/settings"},
             set()),
        ]
        for username, password, allowed_paths, denied_paths in matrix:
            client = Client(username, password)
            for path in allowed_paths:
                self.assertEqual(client.c.get(path).status_code, 200, (username, path))
            for path in denied_paths:
                self.assertEqual(client.c.get(path).status_code, 403, (username, path))


class ZIntegrityTests(unittest.TestCase):
    """Runs last: after every test above (hundreds of records created, edited, deleted) the data must still be consistent."""

    def test_database_passes_all_health_checks(self):
        conn = _common.get_test_conn()
        failures = [(name, [tuple(r) for r in bad[:3]]) for name, ok, bad, _ in verify_database.run_checks(conn) if not ok]
        unvalidated = conn.execute("SELECT conname FROM pg_constraint WHERE NOT convalidated").fetchall()
        conn.close()
        self.assertEqual(failures, [])
        self.assertEqual(unvalidated, [])


if __name__ == "__main__":
    unittest.main()
