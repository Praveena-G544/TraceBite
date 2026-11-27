"""
tests/test_phase4a.py
Customers, Suppliers and Inventory (Phase 4, batch 1).  Run from the project folder:

    python -m unittest tests.test_phase4a -v

Uses a temporary database copy - your real tracebite.db is never touched.
"""

import re
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import _common  # noqa: E402


db_query = _common.db_query
Client = _common.Client


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = Client("owner@tracebite.com", "owner123")
        cls.manager = Client("factoryadmin@tracebite.com", "factoryadmin123")
        cls.operator = Client("productionsupervisor@tracebite.com", "productionsupervisor123")
        cls.salesman = Client("salesman@tracebite.com", "salesman123")
        cls.accountant = Client("accountant@tracebite.com", "accountant123")

    def supplier(self, name="Test Supplier"):
        status, body = self.owner.api("POST", "/api/suppliers", {"supplier_name": name, "contact_number": "9000000001"})
        self.assertEqual(status, 201, body)
        return body["id"]

    def material(self, supplier_id, name, **extra):
        payload = {"material_name": name, "category": "Dry Ingredient", "unit": "kg", "supplier_id": supplier_id,
                   "unit_cost": "10", "min_stock_level": "5", **extra}
        status, body = self.operator.api("POST", "/api/inventory", payload)
        self.assertEqual(status, 201, body)
        return body["id"]

    def stock(self, material_id):
        return db_query("SELECT quantity FROM raw_materials WHERE material_id=?", (material_id,))[0][0]


class CustomerTests(Base):
    def test_full_customer_cycle(self):
        status, body = self.manager.api("POST", "/api/customers", {
            "customer_name": "Cycle Cafe", "contact_number": "98765 11111", "email": "Hello@Cycle.example", "address": "1 Road"})
        self.assertEqual(status, 201)
        cid = body["id"]
        row = db_query("SELECT * FROM customers WHERE customer_id=?", (cid,))[0]
        self.assertEqual(row["email"], "hello@cycle.example")                      # cleaned
        self.assertEqual(row["registration_date"], __import__("datetime").date.today().strftime("%Y-%m-%d"))
        self.assertIn("Cycle Cafe", self.manager.page("/customers"))
        self.assertIn("Cycle Cafe", self.manager.page("/customers?q=cafe"))
        self.assertNotIn("Cycle Cafe", self.manager.page("/customers?q=zzzz"))

        status, _ = self.manager.api("PUT", f"/api/customers/{cid}", {"customer_name": "Cycle Cafe Ltd", "contact_number": "98765 11111"})
        self.assertEqual(status, 200)
        self.assertEqual(db_query("SELECT customer_name FROM customers WHERE customer_id=?", (cid,))[0][0], "Cycle Cafe Ltd")
        log = db_query("SELECT details, actor FROM audit_logs WHERE table_name='customers' AND record_id=? AND action='UPDATE'", (cid,))[0]
        self.assertIn("customer_name: Cycle Cafe -> Cycle Cafe Ltd", log["details"])
        self.assertEqual(log["actor"], "factoryadmin@tracebite.com")

        self.assertIn("Cycle Cafe Ltd", self.manager.page(f"/customers/{cid}"))
        status, _ = self.manager.api("DELETE", f"/api/customers/{cid}")
        self.assertEqual(status, 200)
        self.assertEqual(db_query("SELECT COUNT(*) FROM customers WHERE customer_id=?", (cid,))[0][0], 0)
        self.assertEqual(db_query("SELECT COUNT(*) FROM audit_logs WHERE table_name='customers' AND record_id=? AND action='DELETE'", (cid,))[0][0], 1)

    def test_validation_errors(self):
        status, body = self.manager.api("POST", "/api/customers", {"customer_name": "", "contact_number": "abc", "email": "nope"})
        self.assertEqual(status, 422)
        self.assertEqual(set(body["errors"]), {"customer_name", "contact_number", "email"})
        status, body = self.manager.api("POST", "/api/customers", {"customer_name": "Dated", "contact_number": "9000000009", "registration_date": "2999-01-01"})
        self.assertEqual(status, 422)
        self.assertIn("registration_date", body["errors"])

    def test_duplicates_rejected(self):
        status, body = self.manager.api("POST", "/api/customers", {"customer_name": "fresh mart supermarkets", "contact_number": "9000000002"})
        self.assertEqual(status, 422)
        self.assertIn("customer_name", body["errors"])
        status, body = self.manager.api("POST", "/api/customers", {"customer_name": "Unique Name X", "contact_number": "9000000002", "email": "ORDERS@sweetcorner.example"})
        self.assertEqual(status, 422)
        self.assertIn("email", body["errors"])

    def test_customer_with_orders_cannot_be_deleted(self):
        status, body = self.manager.api("DELETE", "/api/customers/1")
        self.assertEqual(status, 409)
        self.assertIn("order", body["message"])
        self.assertEqual(db_query("SELECT COUNT(*) FROM customers WHERE customer_id=1")[0][0], 1)

    def test_detail_page_shows_history_and_totals(self):
        html = self.manager.page("/customers/2")                  # Sweet Corner Bakery
        self.assertIn("ORD-2026-0002", html)
        self.assertIn("INV-2026-0002", html)
        self.assertIn("Rs. 26,200.00", html)                       # outstanding
        self.assertEqual(self.manager.c.get("/customers/9999").status_code, 404)

    def test_permissions(self):
        for client in (self.operator, self.salesman, self.accountant):
            status, _ = client.api("POST", "/api/customers", {"customer_name": "Nope Co", "contact_number": "9000000003"})
            self.assertEqual(status, 403)
        html = self.salesman.page("/customers")
        self.assertNotIn("Add customer", html)                     # no button for salesman
        self.assertIn("Fresh Mart Supermarkets", html)             # salesman can view customers + sales
        detail = self.salesman.page("/customers/1")
        self.assertIn("ORD-2026-0001", detail)
        self.assertNotIn("Outstanding", detail)
        self.assertNotIn("INV-2026-0001", detail)
        self.assertEqual(self.operator.c.get("/customers").status_code, 403)
        self.assertEqual(self.accountant.c.get("/customers").status_code, 403)


class SupplierTests(Base):
    def test_supplier_cycle_and_safe_delete(self):
        sid = self.supplier("Cycle Supplies")
        self.assertIn("Cycle Supplies", self.owner.page("/suppliers?q=cycle"))
        status, _ = self.owner.api("PUT", f"/api/suppliers/{sid}", {"supplier_name": "Cycle Supplies", "contact_number": "9000000005", "supplied_material_details": "Salt"})
        self.assertEqual(status, 200)
        mid = self.material(sid, "Cycle Salt")
        self.assertIn("Cycle Salt", self.owner.page(f"/suppliers/{sid}"))        # supplied materials
        status, body = self.owner.api("DELETE", f"/api/suppliers/{sid}")
        self.assertEqual(status, 409)                                              # still has a material
        self.assertEqual(db_query("SELECT COUNT(*) FROM suppliers WHERE supplier_id=?", (sid,))[0][0], 1)
        self.owner.api("DELETE", f"/api/inventory/{mid}")
        status, _ = self.owner.api("DELETE", f"/api/suppliers/{sid}")
        self.assertEqual(status, 200)

    def test_duplicate_and_validation(self):
        status, body = self.owner.api("POST", "/api/suppliers", {"supplier_name": "GREEN VALLEY DAIRY", "contact_number": "9000000006"})
        self.assertEqual(status, 422)
        status, body = self.owner.api("POST", "/api/suppliers", {"supplier_name": "X", "contact_number": "12"})
        self.assertEqual(status, 422)
        self.assertIn("contact_number", body["errors"])

    def test_demo_supplier_detail_lists_materials_and_deliveries(self):
        html = self.operator.page("/suppliers/1")                   # Sunrise Agro Traders
        for text in ("Wheat Flour", "Sugar", "Rolled Oats", "Demo opening stock"):
            self.assertIn(text, html)


class InventoryTests(Base):
    def test_opening_stock_receive_consume_adjust_keep_history_consistent(self):
        sid = self.supplier("Flow Supplier")
        mid = self.material(sid, "Flow Flour", opening_quantity="100")
        self.assertEqual(self.stock(mid), 100)
        self.assertEqual(db_query("SELECT transaction_type, note FROM (SELECT transaction_type, reference_note AS note FROM material_transactions WHERE material_id=?)", (mid,))[0][1], "Opening stock")

        status, body = self.operator.api("POST", f"/api/inventory/{mid}/receive", {"quantity": "50", "note": "Invoice 77"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.stock(mid), 150)
        row = db_query("SELECT * FROM material_transactions WHERE material_id=? ORDER BY transaction_id DESC", (mid,))[0]
        self.assertEqual((row["transaction_type"], row["quantity_change"], row["balance_after"], row["supplier_id"]), ("RECEIPT", 50, 150, sid))

        status, body = self.operator.api("POST", f"/api/inventory/{mid}/consume", {"quantity": "30.5", "note": "Wastage"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.stock(mid), 119.5)

        status, body = self.operator.api("POST", f"/api/inventory/{mid}/adjust", {"new_quantity": "120", "note": "Stock count"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.stock(mid), 120)
        last = db_query("SELECT transaction_type, quantity_change FROM material_transactions WHERE material_id=? ORDER BY transaction_id DESC", (mid,))[0]
        self.assertEqual((last[0], last[1]), ("ADJUSTMENT", 0.5))

        # invariant: stock == sum of all movements
        total = db_query("SELECT SUM(quantity_change) FROM material_transactions WHERE material_id=?", (mid,))[0][0]
        self.assertAlmostEqual(total, self.stock(mid))
        html = self.operator.page(f"/inventory/{mid}")
        for text in ("Opening stock", "Invoice 77", "Wastage", "Stock count", "Flow Supplier"):
            self.assertIn(text, html)
        self.assertGreaterEqual(db_query("SELECT COUNT(*) FROM audit_logs WHERE table_name='raw_materials' AND record_id=?", (mid,))[0][0], 4)

    def test_stock_can_never_go_negative(self):
        sid = self.supplier("Neg Supplier")
        mid = self.material(sid, "Neg Sugar", opening_quantity="10")
        before = db_query("SELECT COUNT(*) FROM material_transactions WHERE material_id=?", (mid,))[0][0]
        status, body = self.operator.api("POST", f"/api/inventory/{mid}/consume", {"quantity": "10.5", "note": "Too much"})
        self.assertEqual(status, 409)
        self.assertIn("Not enough", body["message"])
        self.assertEqual(self.stock(mid), 10)                                       # unchanged
        self.assertEqual(db_query("SELECT COUNT(*) FROM material_transactions WHERE material_id=?", (mid,))[0][0], before)  # no history row either
        status, _ = self.operator.api("POST", f"/api/inventory/{mid}/adjust", {"new_quantity": "-3", "note": "x"})
        self.assertEqual(status, 422)
        status, _ = self.operator.api("POST", f"/api/inventory/{mid}/receive", {"quantity": "-5"})
        self.assertEqual(status, 422)
        status, _ = self.operator.api("POST", f"/api/inventory/{mid}/receive", {"quantity": "0"})
        self.assertEqual(status, 422)
        status, _ = self.operator.api("POST", f"/api/inventory/{mid}/adjust", {"new_quantity": "10", "note": "same"})
        self.assertEqual(status, 422)                                               # nothing to adjust
        status, _ = self.operator.api("POST", f"/api/inventory/{mid}/consume", {"quantity": "1"})
        self.assertEqual(status, 422)                                               # reason required

    def test_low_stock_alert_raised_and_cleared(self):
        sid = self.supplier("Alert Supplier")
        mid = self.material(sid, "Alert Oil", opening_quantity="20", min_stock_level="10")
        def unread():
            return db_query("SELECT COUNT(*) FROM alerts WHERE alert_type='LOW_STOCK' AND related_id=? AND is_read=0", (mid,))[0][0]
        self.assertEqual(unread(), 0)
        self.operator.api("POST", f"/api/inventory/{mid}/consume", {"quantity": "15", "note": "Batch trial"})
        self.assertEqual(unread(), 1)
        self.operator.api("POST", f"/api/inventory/{mid}/consume", {"quantity": "1", "note": "More"})
        self.assertEqual(unread(), 1)                                               # no duplicate alert
        self.assertIn("Alert Oil", self.operator.page("/dashboard"))                 # bell + low-stock list
        self.operator.api("POST", f"/api/inventory/{mid}/receive", {"quantity": "50"})
        self.assertEqual(unread(), 0)                                               # cleared automatically

    def test_material_validation_and_duplicates(self):
        sid = self.supplier("Val Supplier")
        status, body = self.operator.api("POST", "/api/inventory", {"material_name": "wheat flour", "category": "Dry", "unit": "kg",
                                         "supplier_id": sid, "unit_cost": "1", "min_stock_level": "1"})
        self.assertEqual(status, 422)
        self.assertIn("material_name", body["errors"])
        status, body = self.operator.api("POST", "/api/inventory", {"material_name": "Bad One", "category": "Dry", "unit": "kg",
                                         "supplier_id": 99999, "unit_cost": "-1", "min_stock_level": "x", "expiry_date": "2026-02-31"})
        self.assertEqual(status, 422)
        self.assertEqual(set(body["errors"]), {"supplier_id", "unit_cost", "min_stock_level", "expiry_date"})

    def test_edit_details_does_not_touch_stock(self):
        sid = self.supplier("Edit Supplier")
        mid = self.material(sid, "Edit Rice", opening_quantity="40")
        status, _ = self.operator.api("PUT", f"/api/inventory/{mid}", {"material_name": "Edit Basmati", "category": "Grain", "unit": "kg",
                                       "supplier_id": sid, "unit_cost": "99", "min_stock_level": "60", "quantity": "5000"})
        self.assertEqual(status, 200)
        self.assertEqual(self.stock(mid), 40)                                       # quantity in payload is ignored
        self.assertEqual(db_query("SELECT unit_cost FROM raw_materials WHERE material_id=?", (mid,))[0][0], 99)
        self.assertEqual(db_query("SELECT COUNT(*) FROM alerts WHERE related_id=? AND alert_type='LOW_STOCK' AND is_read=0", (mid,))[0][0], 1)  # 40 < new minimum 60

    def test_delete_rules(self):
        status, body = self.owner.api("DELETE", "/api/inventory/1")               # Wheat Flour used in batches
        self.assertEqual(status, 409)
        self.assertEqual(db_query("SELECT COUNT(*) FROM raw_materials WHERE material_id=1")[0][0], 1)
        sid = self.supplier("Del Supplier")
        mid = self.material(sid, "Del Spice", opening_quantity="3")
        status, _ = self.operator.api("DELETE", f"/api/inventory/{mid}")
        self.assertEqual(status, 403)                                               # supervisors cannot delete
        status, _ = self.owner.api("DELETE", f"/api/inventory/{mid}")
        self.assertEqual(status, 200)
        self.assertEqual(db_query("SELECT COUNT(*) FROM material_transactions WHERE material_id=?", (mid,))[0][0], 0)

    def test_filters(self):
        def table(url):
            """Only the materials table (the 'Recent stock movements' box always lists everything)."""
            return self.operator.page(url).split("Recent stock movements")[0]
        self.assertIn("Cocoa Powder", table("/inventory?status=low"))
        self.assertNotIn("Wheat Flour", table("/inventory?status=low"))
        self.assertIn("Wheat Flour", table("/inventory?q=flour"))
        self.assertNotIn("Cardboard Box", table("/inventory?q=flour"))
        self.assertIn("Cardboard Box", table("/inventory?category=Packaging"))
        self.assertNotIn("Wheat Flour", table("/inventory?category=Packaging"))
        self.assertIn("Salted Butter", table("/inventory?supplier=2"))
        self.assertNotIn("Sugar", table("/inventory?supplier=2"))
        self.assertIn("No materials match", table("/inventory?q=nothing-here"))

    def test_expiry_warning(self):
        sid = self.supplier("Exp Supplier")
        mid = self.material(sid, "Old Yeast", expiry_date="2020-01-01")
        self.assertIn("Expired", self.operator.page("/inventory?status=expiring"))
        self.owner.api("DELETE", f"/api/inventory/{mid}")

    def test_permissions(self):
        mid = self.material(self.supplier("Perm Supplier"), "Perm Item", opening_quantity="5")
        status, _ = self.manager.api("POST", f"/api/inventory/{mid}/receive", {"quantity": "1"})
        self.assertEqual(status, 403)
        status, _ = self.operator.api("POST", f"/api/inventory/{mid}/receive", {"quantity": "1"})
        self.assertEqual(status, 200)
        self.assertNotIn("Add material", self.manager.page("/inventory"))
        self.assertIn("Add material", self.operator.page("/inventory"))

    def test_manual_sql_change_shows_on_page(self):
        mid = self.material(self.supplier("Sql Supplier"), "Sql Item", opening_quantity="7")
        conn = sqlite3.connect(_common.DB_PATH)
        conn.execute("UPDATE raw_materials SET material_name='Sql Item (edited in VS Code)' WHERE material_id=?", (mid,))
        conn.commit(); conn.close()
        self.assertIn("Sql Item (edited in VS Code)", self.operator.page("/inventory"))


if __name__ == "__main__":
    unittest.main()
