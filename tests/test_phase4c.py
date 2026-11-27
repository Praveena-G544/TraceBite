"""
tests/test_phase4c.py
Invoices, Payments, Dispatch and Settings (Phase 4, batch 3). Run from the project folder:

    python -m unittest tests.test_phase4c -v

Uses a temporary database copy - your real tracebite.db is never touched.
"""

import re
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import _common  # noqa: E402
from utils.orders import sync_order_status  # noqa: E402

db_query = _common.db_query
Client = _common.Client
TODAY = date.today().strftime("%Y-%m-%d")
LATER = (date.today() + timedelta(days=10)).strftime("%Y-%m-%d")
CUSTOMER = 5


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = Client("owner@tracebite.com", "owner123")
        cls.manager = Client("factoryadmin@tracebite.com", "factoryadmin123")
        cls.operator = Client("productionsupervisor@tracebite.com", "productionsupervisor123")
        cls.inspector = cls.operator
        cls.accountant = Client("accountant@tracebite.com", "accountant123")

    def order(self, qty=50, price=20, confirmed=True, product="Test Cookies"):
        status, body = self.manager.api("POST", "/api/orders", {
            "customer_id": CUSTOMER, "order_date": TODAY, "required_delivery_date": LATER,
            "items": [{"product_name": product, "quantity": qty, "unit": "packs", "unit_price": price}]})
        self.assertEqual(status, 201, body)
        if confirmed:
            self.assertEqual(self.manager.api("POST", f"/api/orders/{body['id']}/status", {"status": "Confirmed"})[0], 200)
        return body["id"]

    def invoice(self, order_id=None, **extra):
        order_id = order_id or self.order()
        status, body = self.manager.api("POST", "/api/invoices", {"order_id": order_id, **extra})
        self.assertEqual(status, 201, body)
        return body["id"]

    def inv_row(self, invoice_id):
        return db_query("SELECT * FROM invoices WHERE invoice_id=?", (invoice_id,))[0]

    def ready_batch(self, ordered=50, produced=55):
        """An order with a COMPLETED, QUALITY-APPROVED batch - ready to dispatch."""
        order_id = self.order(qty=ordered)
        item = db_query("SELECT item_id FROM order_items WHERE order_id=?", (order_id,))[0][0]
        batch = self.operator.api("POST", "/api/production", {"order_id": order_id, "order_item_id": item, "planned_quantity": ordered})[1]["id"]
        sid = self.admin.api("POST", "/api/suppliers", {"supplier_name": f"DSup{batch}x{order_id}", "contact_number": "9000000001"})[1]["id"]
        mid = self.operator.api("POST", "/api/inventory", {"material_name": f"DMat{batch}x{order_id}", "category": "Dry", "unit": "kg",
                                "supplier_id": sid, "unit_cost": 1, "min_stock_level": 1, "opening_quantity": 500})[1]["id"]
        self.operator.api("POST", f"/api/production/{batch}/status", {"status": "In Progress"})
        self.operator.api("PUT", f"/api/production/{batch}/materials", {"materials": [{"material_id": mid, "quantity_used": 10}]})
        self.inspector.api("POST", "/api/quality", {"batch_id": batch, "inspection_date": TODAY, "inspector_id": 3, "quality_parameter": "Moisture",
                           "expected_value": "<=5", "observed_value": "3", "result": "Pass"})
        self.assertEqual(self.inspector.api("POST", f"/api/production/{batch}/approve")[0], 200)
        self.assertEqual(self.operator.api("POST", f"/api/production/{batch}/status", {"status": "Completed", "actual_quantity": produced})[0], 200)
        return order_id, batch

    def dispatch(self, batch, qty):
        return self.manager.api("POST", "/api/dispatch", {"batch_id": batch, "quantity": qty, "dispatch_date": TODAY})

    def order_status(self, order_id):
        return db_query("SELECT status FROM customer_orders WHERE order_id=?", (order_id,))[0][0]


class InvoiceTests(Base):
    def test_generate_invoice_with_tax_and_items(self):
        oid = self.order(qty=3, price=33.33)
        iid = self.invoice(oid)
        inv = self.inv_row(iid)
        self.assertRegex(inv["invoice_number"], r"INV-\d{4}-\d{4}")
        self.assertEqual((inv["subtotal"], inv["tax_rate"], inv["tax_amount"], inv["total_amount"], inv["status"]),
                         (99.99, 5, 5.0, 104.99, "Unpaid"))                       # 99.99 x 5 % = 4.9995 -> 5.00
        self.assertEqual(inv["due_date"], (date.today() + timedelta(days=30)).strftime("%Y-%m-%d"))
        items = db_query("SELECT description, quantity, unit_price, line_total FROM invoice_items WHERE invoice_id=?", (iid,))
        self.assertEqual([tuple(i) for i in items], [("Test Cookies", 3, 33.33, 99.99)])
        html = self.manager.page(f"/invoices/{iid}")
        for text in ("TraceBite Demo Foods", "GST (5%)", "Balance due", "Test Cookies", "Rs. 104.99"):
            self.assertIn(text, html)
        self.assertEqual(db_query("SELECT actor FROM audit_logs WHERE table_name='invoices' AND record_id=? AND action='CREATE'", (iid,))[0][0], "factoryadmin@tracebite.com")

    def test_rules(self):
        pending = self.order(confirmed=False)
        self.assertEqual(self.manager.api("POST", "/api/invoices", {"order_id": pending})[0], 422)           # Pending order
        cancelled = self.order(confirmed=False)
        self.manager.api("POST", f"/api/orders/{cancelled}/status", {"status": "Cancelled"})
        self.assertEqual(self.manager.api("POST", "/api/invoices", {"order_id": cancelled})[0], 422)
        oid = self.order()
        iid = self.invoice(oid)
        status, body = self.manager.api("POST", "/api/invoices", {"order_id": oid})
        self.assertEqual(status, 409)                                                                         # one invoice per order
        self.assertIn("already has an invoice", body["message"])
        self.assertEqual(self.manager.api("POST", "/api/invoices", {"order_id": self.order(), "tax_rate": 150})[0], 422)
        self.assertEqual(self.manager.api("POST", "/api/invoices", {"order_id": self.order(), "invoice_date": TODAY, "due_date": "2000-01-01"})[0], 422)
        self.assertEqual(self.manager.api("POST", "/api/invoices", {"order_id": 99999})[0], 422)
        self.assertEqual(self.operator.api("POST", "/api/invoices", {"order_id": self.order()})[0], 403)
        # delete frees the order for re-invoicing
        self.assertEqual(self.manager.api("DELETE", f"/api/invoices/{iid}")[0], 200)
        self.invoice(oid)

    def test_custom_tax_and_dates(self):
        iid = self.invoice(self.order(qty=10, price=10), tax_rate=12, invoice_date="2026-01-05", due_date="2026-03-01")
        inv = self.inv_row(iid)
        self.assertEqual((inv["subtotal"], inv["tax_amount"], inv["total_amount"], inv["due_date"]), (100, 12, 112, "2026-03-01"))
        self.assertEqual(inv["status"], "Overdue")                                                           # due date long past
        self.assertEqual(db_query("SELECT COUNT(*) FROM alerts WHERE alert_type='OVERDUE_INVOICE' AND related_id=? AND is_read=0", (iid,))[0][0], 1)

    def test_delete_blocked_when_payments_exist_and_due_date_edit(self):
        iid = self.invoice()
        self.assertEqual(self.manager.api("POST", "/api/payments", {"invoice_id": iid, "amount": 10, "payment_date": TODAY, "payment_method": "Cash"})[0], 201)
        self.assertEqual(self.manager.api("DELETE", f"/api/invoices/{iid}")[0], 409)
        self.assertEqual(self.manager.api("PUT", f"/api/invoices/{iid}", {"due_date": "2000-01-01"})[0], 422)
        self.assertEqual(self.manager.api("PUT", f"/api/invoices/{iid}", {"due_date": "2099-01-01"})[0], 200)

    def test_generate_form_shows_default_tax_rate(self):
        html = self.manager.page("/invoices")
        self.assertIn('name="tax_rate" type="number" step="any" min="0" max="100" data-default="5.0"', html)

    def test_list_filters_and_seed_data(self):
        html = self.manager.page("/invoices?status=Overdue")
        self.assertIn("INV-2026-0002", html)
        self.assertNotIn("INV-2026-0001</strong>", html)
        self.assertIn("Rs. 26,200.00", html)
        self.assertIn("INV-2026-0001", self.manager.page("/invoices?q=fresh"))
        self.assertEqual(self.manager.c.get("/invoices/99999").status_code, 404)


class PaymentTests(Base):
    def test_partial_then_full_payment_updates_status(self):
        iid = self.invoice(self.order(qty=10, price=100))                        # total 1000 + 5 % = 1050
        total = self.inv_row(iid)["total_amount"]
        self.assertEqual(total, 1050)
        status, body = self.manager.api("POST", "/api/payments", {"invoice_id": iid, "amount": 400, "payment_date": TODAY,
                                        "payment_method": "UPI", "reference_number": "UPI-1"})
        self.assertEqual(status, 201, body)
        self.assertEqual(self.inv_row(iid)["status"], "Partially Paid")
        self.assertIn("650.00", body["message"])
        # more than the balance is refused and nothing is saved
        status, body = self.manager.api("POST", "/api/payments", {"invoice_id": iid, "amount": 650.01, "payment_date": TODAY, "payment_method": "Cash"})
        self.assertEqual(status, 409)
        self.assertIn("outstanding balance", body["message"])
        self.assertEqual(db_query("SELECT COUNT(*) FROM payments WHERE invoice_id=?", (iid,))[0][0], 1)
        self.assertEqual(self.manager.api("POST", "/api/payments", {"invoice_id": iid, "amount": 650, "payment_date": TODAY, "payment_method": "Bank Transfer"})[0], 201)
        self.assertEqual(self.inv_row(iid)["status"], "Paid")
        self.assertEqual(self.manager.api("POST", "/api/payments", {"invoice_id": iid, "amount": 1, "payment_date": TODAY, "payment_method": "Cash"})[0], 409)   # nothing left to pay
        html = self.manager.page(f"/invoices/{iid}")
        for text in ("UPI-1", "PAY-", "Rs. 1,050.00"):
            self.assertIn(text, html)
        self.assertGreaterEqual(db_query("SELECT COUNT(*) FROM audit_logs WHERE table_name='payments' AND action='CREATE' AND details LIKE ?", (f"%{self.inv_row(iid)['invoice_number']}%",))[0][0], 2)

    def test_payment_validation(self):
        iid = self.invoice()
        base = {"invoice_id": iid, "amount": 10, "payment_date": TODAY, "payment_method": "Cash"}
        for change, field in [({"amount": 0}, "amount"), ({"amount": -5}, "amount"), ({"amount": 1.005}, "amount"),
                              ({"amount": "abc"}, "amount"), ({"payment_method": "Cheque"}, "payment_method"),
                              ({"payment_date": "2999-01-01"}, "payment_date"), ({"invoice_id": 99999}, "invoice_id"),
                              ({"payment_date": ""}, "payment_date")]:
            status, body = self.manager.api("POST", "/api/payments", {**base, **change})
            self.assertEqual(status, 422, (change, body))
            self.assertIn(field, body["errors"])
        self.assertEqual(self.operator.api("POST", "/api/payments", base)[0], 403)

    def test_edit_and_delete_recalculate_status(self):
        iid = self.invoice(self.order(qty=10, price=10))                         # total 105
        pid = self.manager.api("POST", "/api/payments", {"invoice_id": iid, "amount": 105, "payment_date": TODAY, "payment_method": "Cash"})[1]["id"]
        self.assertEqual(self.inv_row(iid)["status"], "Paid")
        status, body = self.manager.api("PUT", f"/api/payments/{pid}", {"amount": 50, "payment_date": TODAY, "payment_method": "UPI"})
        self.assertEqual(status, 200)
        self.assertEqual(self.inv_row(iid)["status"], "Partially Paid")
        self.assertEqual(self.manager.api("PUT", f"/api/payments/{pid}", {"amount": 105.01, "payment_date": TODAY, "payment_method": "UPI"})[0], 409)
        self.assertEqual(self.manager.api("DELETE", f"/api/payments/{pid}")[0], 200)
        self.assertEqual(self.inv_row(iid)["status"], "Unpaid")
        self.assertEqual(self.manager.api("DELETE", f"/api/payments/{pid}")[0], 404)

    def test_overdue_alert_cleared_when_paid(self):
        iid = self.invoice(self.order(qty=1, price=100), invoice_date="2026-01-01", due_date="2026-01-31")
        self.assertEqual(self.inv_row(iid)["status"], "Overdue")
        self.manager.api("POST", "/api/payments", {"invoice_id": iid, "amount": 50, "payment_date": TODAY, "payment_method": "Cash"})
        self.assertEqual(self.inv_row(iid)["status"], "Overdue")                  # partial payment does not cure overdue
        self.manager.api("POST", "/api/payments", {"invoice_id": iid, "amount": 55, "payment_date": TODAY, "payment_method": "Cash"})
        self.assertEqual(self.inv_row(iid)["status"], "Paid")
        self.assertEqual(db_query("SELECT COUNT(*) FROM alerts WHERE alert_type='OVERDUE_INVOICE' AND related_id=? AND is_read=0", (iid,))[0][0], 0)

    def test_status_follows_dates_without_any_action(self):
        iid = self.invoice(self.order(qty=1, price=100))
        _common_conn = __import__("sqlite3").connect(_common.DB_PATH)           # simulate time passing: due date in the past
        _common_conn.execute("UPDATE invoices SET due_date='2026-01-31', invoice_date='2026-01-01' WHERE invoice_id=?", (iid,))
        _common_conn.commit(); _common_conn.close()
        self.manager.page("/payments")                                           # just opening the page recalculates
        self.assertEqual(self.inv_row(iid)["status"], "Overdue")
        log = db_query("SELECT actor FROM audit_logs WHERE table_name='invoices' AND record_id=? AND action='STATUS_CHANGE' ORDER BY log_id DESC", (iid,))[0]
        self.assertEqual(log[0], "system")

    def test_payments_page_seed_data_and_filters(self):
        html = self.manager.page("/payments")
        for text in ("PAY-0001", "NEFT-5521903", "Outstanding invoices", "INV-2026-0002"):
            self.assertIn(text, html)
        rows = lambda url: self.manager.page(url).split("Payment history")[1]
        self.assertIn("UPI-9983120", rows("/payments?method=UPI"))
        self.assertNotIn("NEFT-5521903", rows("/payments?method=UPI"))
        self.assertIn("NEFT-5530077", rows("/payments?q=5530077"))
        self.assertIn("Record payment", self.manager.page("/payments"))
        self.assertNotIn("Record payment", self.accountant.page("/payments"))
        self.assertEqual(self.operator.c.get("/payments").status_code, 403)


class DispatchTests(Base):
    def test_quantity_and_eligibility_rules(self):
        oid, batch = self.ready_batch(ordered=50, produced=55)
        status, body = self.dispatch(batch, 56)
        self.assertEqual(status, 422)
        self.assertIn("55", body["message"])                                      # more than produced
        status, body = self.dispatch(batch, 51)
        self.assertEqual(status, 422)
        self.assertIn("left to dispatch", body["message"])                         # more than ordered (50)
        self.assertEqual(self.dispatch(batch, 0)[0], 422)
        status, body = self.dispatch(batch, 30)
        self.assertEqual(status, 201, body)
        self.assertRegex(db_query("SELECT dispatch_number FROM dispatches WHERE dispatch_id=?", (body["id"],))[0][0], r"DSP-\d{4}-\d{4}")
        self.assertEqual(self.dispatch(batch, 21)[0], 422)                          # only 20 left to dispatch
        self.assertEqual(self.dispatch(batch, 20)[0], 201)
        self.assertEqual(self.dispatch(batch, 1)[0], 422)                           # nothing left
        # an unapproved / unfinished batch cannot be dispatched
        o2 = self.order()
        item = db_query("SELECT item_id FROM order_items WHERE order_id=?", (o2,))[0][0]
        b2 = self.operator.api("POST", "/api/production", {"order_id": o2, "order_item_id": item, "planned_quantity": 5})[1]["id"]
        self.assertEqual(self.dispatch(b2, 5)[0], 422)
        # even when Completed, a batch without quality approval cannot be dispatched
        sid2 = self.admin.api("POST", "/api/suppliers", {"supplier_name": f"UnappSup{o2}", "contact_number": "9000000011"})[1]["id"]
        mid2 = self.operator.api("POST", "/api/inventory", {"material_name": f"UnappMat{o2}", "category": "Dry", "unit": "kg",
                                 "supplier_id": sid2, "unit_cost": 1, "min_stock_level": 1, "opening_quantity": 100})[1]["id"]
        self.operator.api("POST", f"/api/production/{b2}/status", {"status": "In Progress"})
        self.operator.api("PUT", f"/api/production/{b2}/materials", {"materials": [{"material_id": mid2, "quantity_used": 2}]})
        self.assertEqual(self.operator.api("POST", f"/api/production/{b2}/status", {"status": "Completed", "actual_quantity": 5})[0], 200)
        self.assertEqual(self.dispatch(b2, 5)[0], 422)
        self.assertEqual(self.operator.api("POST", "/api/dispatch", {"batch_id": batch, "quantity": 1, "dispatch_date": TODAY})[0], 403)

    def test_status_flow_updates_the_order(self):
        oid, batch = self.ready_batch(ordered=50, produced=50)
        self.assertEqual(self.order_status(oid), "Completed")
        d1 = self.dispatch(batch, 30)[1]["id"]
        d2 = self.dispatch(batch, 20)[1]["id"]
        self.assertEqual(self.order_status(oid), "Completed")                       # Ready = not shipped yet
        api = lambda d, payload: self.manager.api("POST", f"/api/dispatch/{d}/status", payload)
        self.assertEqual(api(d1, {"status": "Delivered"})[0], 409)                  # cannot skip steps
        status, body = api(d1, {"status": "Dispatched"})
        self.assertEqual(status, 422)                                               # transporter needed
        self.assertIn("transporter", body["errors"])
        self.assertEqual(api(d1, {"status": "Dispatched", "transporter": "FastMove", "tracking_number": "FM-1"})[0], 200)
        self.assertEqual(self.order_status(oid), "Dispatched")
        self.assertEqual(api(d1, {"status": "In Transit"})[0], 200)
        self.assertEqual(api(d1, {"status": "Delivered", "delivered_date": "2000-01-01"})[0], 422)   # before dispatch date
        self.assertEqual(api(d1, {"status": "Delivered", "delivered_date": TODAY})[0], 200)
        self.assertEqual(self.order_status(oid), "Dispatched")                      # only 30 of 50 delivered
        api(d2, {"status": "Dispatched", "transporter": "FastMove"})
        api(d2, {"status": "Delivered"})
        self.assertEqual(self.order_status(oid), "Delivered")
        row = db_query("SELECT status, tracking_number, delivered_date FROM dispatches WHERE dispatch_id=?", (d1,))[0]
        self.assertEqual((row[0], row[1], row[2]), ("Delivered", "FM-1", TODAY))
        # returned goods: order goes back, quantity becomes available again
        self.assertEqual(api(d2, {"status": "Returned"})[0], 200)
        self.assertEqual(self.order_status(oid), "Dispatched")
        self.assertEqual(api(d2, {"status": "Dispatched"})[0], 409)                  # Returned is final
        self.assertEqual(self.dispatch(batch, 20)[0], 201)                           # the 20 can be dispatched again
        self.assertEqual(api(d1, {"status": "Returned"})[0], 200)
        self.assertGreaterEqual(db_query("SELECT COUNT(*) FROM audit_logs WHERE table_name='dispatches' AND record_id=?", (d1,))[0][0], 4)

    def test_edit_delete_and_batch_protection(self):
        oid, batch = self.ready_batch(ordered=50, produced=50)
        d = self.dispatch(batch, 10)[1]["id"]
        self.assertEqual(self.manager.api("PUT", f"/api/dispatch/{d}", {"quantity": 40, "dispatch_date": TODAY, "transporter": "X"})[0], 200)
        self.assertEqual(self.manager.api("PUT", f"/api/dispatch/{d}", {"quantity": 51, "dispatch_date": TODAY})[0], 422)
        self.assertEqual(self.operator.api("DELETE", f"/api/dispatch/{d}")[0], 403)                 # only factory_admin / owner
        self.manager.api("POST", f"/api/dispatch/{d}/status", {"status": "Dispatched", "transporter": "X"})
        status, body = self.manager.api("PUT", f"/api/dispatch/{d}", {"quantity": 5, "transporter": "Y", "tracking_number": "T1"})
        self.assertEqual(status, 200)
        self.assertEqual(db_query("SELECT quantity, transporter, tracking_number FROM dispatches WHERE dispatch_id=?", (d,))[0][0], 40)   # quantity locked after dispatch
        self.assertEqual(self.manager.api("DELETE", f"/api/dispatch/{d}")[0], 409)
        # a dispatched batch cannot be rejected or un-approved
        self.assertEqual(self.operator.api("POST", f"/api/production/{batch}/status", {"status": "Rejected"})[0], 409)
        self.assertEqual(self.inspector.api("POST", f"/api/production/{batch}/unapprove")[0], 409)
        ready = self.dispatch(batch, 5)[1]["id"]
        self.assertEqual(self.manager.api("DELETE", f"/api/dispatch/{ready}")[0], 200)

    def test_seed_orders_keep_their_status_after_recalculation(self):
        expected = {1: "Delivered", 2: "Dispatched", 3: "In Production", 4: "Confirmed", 5: "In Production", 6: "Pending", 7: "Cancelled"}
        with _common.app.test_request_context("/"):
            from database.db import get_db
            db = get_db()
            for order_id, status in expected.items():
                self.assertEqual(sync_order_status(db, order_id), status, order_id)
            db.close()

    def test_page(self):
        html = self.manager.page("/dispatch")
        for text in ("DSP-2026-0002", "SML-791034", "In Transit", "New dispatch"):
            self.assertIn(text, html)
        rows = lambda url: self.manager.page(url).split("<tbody>")[1].split("</tbody>")[0]
        self.assertIn("DSP-2026-0003", rows("/dispatch?status=Ready"))
        self.assertNotIn("DSP-2026-0001", rows("/dispatch?status=Ready"))
        self.assertEqual(self.operator.c.get("/dispatch").status_code, 403)


class SettingsTests(Base):
    def test_business_settings(self):
        ok = {"company_name": "Test Foods", "currency_symbol": "INR", "tax_name": "VAT", "tax_rate_percent": "7.5", "invoice_due_days": "15"}
        self.assertEqual(self.admin.api("PUT", "/api/settings", ok)[0], 200)
        try:
            iid = self.invoice(self.order(qty=10, price=10))
            inv = self.inv_row(iid)
            self.assertEqual((inv["tax_rate"], inv["tax_amount"]), (7.5, 7.5))
            self.assertEqual(inv["due_date"], (date.today() + timedelta(days=15)).strftime("%Y-%m-%d"))
            html = self.manager.page(f"/invoices/{iid}")
            self.assertIn("Test Foods", html)
            self.assertIn("VAT (7.5%)", html)
            self.assertIn("INR 107.50", html)
        finally:
            self.assertEqual(self.admin.api("PUT", "/api/settings", {"company_name": "TraceBite Demo Foods", "currency_symbol": "Rs.",
                             "tax_name": "GST", "tax_rate_percent": "5", "invoice_due_days": "30"})[0], 200)
        for bad, field in [({"tax_rate_percent": "101"}, "tax_rate_percent"), ({"invoice_due_days": "-1"}, "invoice_due_days"),
                           ({"company_name": ""}, "company_name"), ({"invoice_due_days": "2.5"}, "invoice_due_days")]:
            status, body = self.admin.api("PUT", "/api/settings", {**ok, **bad})
            self.assertEqual(status, 422, bad)
            self.assertIn(field, body["errors"])
        self.assertEqual(self.manager.api("PUT", "/api/settings", ok)[0], 403)
        self.assertEqual(self.operator.api("PUT", "/api/settings", ok)[0], 403)
        self.assertEqual(db_query("SELECT setting_value FROM settings WHERE setting_key='currency_symbol'")[0][0], "Rs.")

    def test_users(self):
        status, body = self.admin.api("POST", "/api/users", {"username": "priya@tracebite.com", "full_name": "Priya S", "role": "production_supervisor", "password": "secret-pass-1"})
        self.assertEqual(status, 201, body)
        row = db_query("SELECT * FROM users WHERE username='priya@tracebite.com'")[0]
        self.assertNotIn("secret-pass-1", row["password_hash"])                          # hashed, never plain text
        self.assertTrue(row["password_hash"].startswith(("scrypt:", "pbkdf2:")))
        self.assertIn("Priya", Client("priya@tracebite.com", "secret-pass-1").page("/dashboard"))         # can log in
        for bad, field in [({"username": "priya@tracebite.com"}, "username"), ({"username": "ab"}, "username"), ({"username": "bad name!"}, "username"),
                           ({"password": "short"}, "password"), ({"role": "boss"}, "role"), ({"full_name": ""}, "full_name")]:
            payload = {"username": "newone@tracebite.com", "full_name": "N", "role": "salesman", "password": "long-enough-pw", **bad}
            self.assertEqual(self.admin.api("POST", "/api/users", payload)[0], 422, bad)
        self.assertEqual(self.manager.api("POST", "/api/users", {"username": "x1@tracebite.com", "full_name": "X", "role": "salesman", "password": "long-enough-pw"})[0], 403)

        uid = row["user_id"]
        self.assertEqual(self.admin.api("PUT", f"/api/users/{uid}", {"full_name": "Priya Sharma", "role": "factory_admin", "is_active": "1", "password": "another-pass-2"})[0], 200)
        self.assertIn("Priya", Client("priya@tracebite.com", "another-pass-2").page("/dashboard"))
        self.assertNotIn("Priya", Client("priya@tracebite.com", "secret-pass-1").page("/dashboard"))      # old password no longer works
        self.assertEqual(self.admin.api("PUT", f"/api/users/{uid}", {"full_name": "Priya Sharma", "role": "factory_admin", "is_active": "0"})[0], 200)
        self.assertNotIn("Priya", Client("priya@tracebite.com", "another-pass-2").page("/dashboard"))     # disabled
        self.assertEqual(db_query("SELECT COUNT(*) FROM audit_logs WHERE table_name='users' AND details LIKE '%password%' AND details LIKE '%secret%'")[0][0], 0)

    def test_owner_safety_rules(self):
        owner_id = db_query("SELECT user_id FROM users WHERE username='owner@tracebite.com'")[0][0]
        status, body = self.admin.api("PUT", f"/api/users/{owner_id}", {"full_name": "Owner", "role": "owner", "is_active": "0"})
        self.assertEqual(status, 422)                                                      # cannot disable yourself
        status, body = self.admin.api("PUT", f"/api/users/{owner_id}", {"full_name": "Owner", "role": "factory_admin", "is_active": "1"})
        self.assertEqual(status, 422)                                                      # last owner cannot be demoted
        self.assertIn("at least one active owner", body["message"])

    def test_backup(self):
        status, body = self.admin.api("POST", "/api/settings/backup")
        self.assertEqual(status, 200, body)
        name = re.search(r"(tracebite_\d{8}_\d{6}\.db)", body["message"]).group(1)
        self.assertTrue((_common.DB_PATH.parent / "backups" / name).exists())
        self.assertIn(name, self.admin.page("/settings"))
        self.assertEqual(self.manager.api("POST", "/api/settings/backup")[0], 403)

    def test_page_visibility(self):
        self.assertIn("Add user", self.admin.page("/settings"))
        self.assertEqual(self.manager.c.get("/settings").status_code, 403)
        self.assertEqual(self.operator.c.get("/settings").status_code, 403)


if __name__ == "__main__":
    unittest.main()
