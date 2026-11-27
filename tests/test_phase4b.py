"""
tests/test_phase4b.py
Orders, Production and Quality Control (Phase 4, batch 2). Run from the project folder:

    python -m unittest tests.test_phase4b -v

Uses a temporary database copy - your real tracebite.db is never touched.
"""

import re
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import _common  # noqa: E402

db_query = _common.db_query
Client = _common.Client
TODAY = date.today().strftime("%Y-%m-%d")
LATER = (date.today() + timedelta(days=10)).strftime("%Y-%m-%d")
CUSTOMER = 5            # Daily Basket Retail - only used by these tests


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = Client("owner@tracebite.com", "owner123")
        cls.manager = Client("factoryadmin@tracebite.com", "factoryadmin123")
        cls.operator = Client("productionsupervisor@tracebite.com", "productionsupervisor123")
        cls.inspector = cls.operator
        cls.salesman = Client("salesman@tracebite.com", "salesman123")

    # ---- builders
    def order(self, qty=50, price=20, product="Test Cookies", customer_id=CUSTOMER):
        status, body = self.manager.api("POST", "/api/orders", {
            "customer_id": customer_id, "order_date": TODAY, "required_delivery_date": LATER,
            "items": [{"product_name": product, "quantity": qty, "unit": "packs", "unit_price": price}]})
        self.assertEqual(status, 201, body)
        item = db_query("SELECT item_id FROM order_items WHERE order_id=?", (body["id"],))[0][0]
        return body["id"], item

    def batch(self, order_id, item_id, planned=50):
        status, body = self.operator.api("POST", "/api/production", {
            "order_id": order_id, "order_item_id": item_id, "planned_quantity": planned})
        self.assertEqual(status, 201, body)
        return body["id"]

    def material(self, qty=100, name=None, min_level="1"):
        sid = self.owner.api("POST", "/api/suppliers", {"supplier_name": f"Sup {name or qty}{id(self)}", "contact_number": "9000000001"})[1]["id"]
        status, body = self.operator.api("POST", "/api/inventory", {
            "material_name": name or f"Mat{id(self)}{qty}", "category": "Dry Ingredient", "unit": "kg", "supplier_id": sid,
            "unit_cost": "10", "min_stock_level": min_level, "opening_quantity": str(qty)})
        self.assertEqual(status, 201, body)
        return body["id"]

    def stock(self, material_id):
        return db_query("SELECT quantity FROM raw_materials WHERE material_id=?", (material_id,))[0][0]

    def set_materials(self, batch_id, rows, client=None):
        return (client or self.operator).api("PUT", f"/api/production/{batch_id}/materials", {"materials": rows})

    def check(self, batch_id, result="Pass", parameter="Moisture", **extra):
        payload = {"batch_id": batch_id, "inspection_date": TODAY, "inspector_id": 3, "quality_parameter": parameter,
                   "expected_value": "<= 5 %", "observed_value": "3 %" if result == "Pass" else "8 %", "result": result,
                   **({"corrective_action": "Re-bake"} if result == "Fail" else {}), **extra}
        return self.inspector.api("POST", "/api/quality", payload)

    def status_of(self, table, pk, value):
        return db_query(f"SELECT status FROM {table} WHERE {pk}=?", (value,))[0][0]


class OrderTests(Base):
    def test_create_order_with_multiple_products(self):
        status, body = self.manager.api("POST", "/api/orders", {
            "customer_id": CUSTOMER, "order_date": TODAY, "required_delivery_date": LATER, "notes": "Rush",
            "items": [{"product_name": "Choco Bars", "quantity": 10, "unit": "boxes", "unit_price": 12.5},
                      {"product_name": "Plain Rusk", "quantity": "2.5", "unit_price": "0.05"}]})
        self.assertEqual(status, 201, body)
        order = db_query("SELECT * FROM customer_orders WHERE order_id=?", (body["id"],))[0]
        self.assertTrue(re.fullmatch(r"ORD-\d{4}-\d{4}", order["order_number"]))
        self.assertEqual(order["status"], "Pending")
        self.assertAlmostEqual(order["total_amount"], 125.0 + 0.13)           # 12.5*10 + ROUND(2.5*0.05,2)
        self.assertEqual(len(db_query("SELECT 1 FROM order_items WHERE order_id=?", (body["id"],))), 2)
        self.assertEqual(body["redirect"], f"/orders/{body['id']}")
        html = self.manager.page(f"/orders/{body['id']}")
        for text in ("Choco Bars", "Plain Rusk", "Rush", order["order_number"]):
            self.assertIn(text, html)
        log = db_query("SELECT actor FROM audit_logs WHERE table_name='customer_orders' AND record_id=? AND action='CREATE'", (body["id"],))
        self.assertEqual(log[0][0], "factoryadmin@tracebite.com")

    def test_order_validation(self):
        base = {"customer_id": CUSTOMER, "order_date": TODAY, "required_delivery_date": LATER,
                "items": [{"product_name": "X", "quantity": 1, "unit_price": 1}]}
        for change, field in [({"items": []}, "items"),
                              ({"customer_id": 9999}, "customer_id"),
                              ({"required_delivery_date": "2000-01-01"}, "required_delivery_date"),
                              ({"order_date": "31-02-2026"}, "order_date"),
                              ({"items": [{"product_name": "", "quantity": -1, "unit_price": "abc"}]}, "items.0.product_name")]:
            status, body = self.manager.api("POST", "/api/orders", {**base, **change})
            self.assertEqual(status, 422, (change, body))
            self.assertIn(field, body["errors"])

    def test_edit_and_status_rules(self):
        oid, item = self.order(qty=20, price=5)
        status, _ = self.manager.api("PUT", f"/api/orders/{oid}", {
            "customer_id": CUSTOMER, "order_date": TODAY, "required_delivery_date": LATER,
            "items": [{"product_name": "Test Cookies", "quantity": 30, "unit": "packs", "unit_price": 5},
                      {"product_name": "Extra", "quantity": 1, "unit_price": 100}]})
        self.assertEqual(status, 200)
        self.assertEqual(db_query("SELECT total_amount FROM customer_orders WHERE order_id=?", (oid,))[0][0], 250)
        self.assertEqual(self.manager.api("POST", f"/api/orders/{oid}/status", {"status": "Confirmed"})[0], 200)
        self.assertEqual(self.manager.api("POST", f"/api/orders/{oid}/status", {"status": "In Production"})[0], 409)   # automatic only
        self.assertEqual(self.manager.api("POST", f"/api/orders/{oid}/status", {"status": "Delivered"})[0], 409)
        self.assertEqual(self.manager.api("POST", f"/api/orders/{oid}/status", {"status": "Nonsense"})[0], 422)

        items = db_query("SELECT item_id FROM order_items WHERE order_id=? ORDER BY item_id", (oid,))
        self.batch(oid, items[0][0], 30)                                           # production planned
        status, body = self.manager.api("PUT", f"/api/orders/{oid}", {
            "customer_id": CUSTOMER, "order_date": TODAY, "required_delivery_date": LATER,
            "items": [{"product_name": "Other", "quantity": 1, "unit_price": 1}]})
        self.assertEqual(status, 409)                                              # products locked once a batch exists
        status, _ = self.manager.api("PUT", f"/api/orders/{oid}", {"required_delivery_date": LATER, "notes": "Updated"})
        self.assertEqual(status, 200)                                              # header still editable
        self.assertEqual(db_query("SELECT notes FROM customer_orders WHERE order_id=?", (oid,))[0][0], "Updated")

    def test_cancel_rules(self):
        oid, _ = self.order()
        self.assertEqual(self.manager.api("POST", f"/api/orders/{oid}/status", {"status": "Cancelled"})[0], 200)
        self.assertEqual(self.manager.api("PUT", f"/api/orders/{oid}", {"required_delivery_date": LATER})[0], 409)   # closed
        status, body = self.manager.api("POST", "/api/orders/3/status", {"status": "Cancelled"})   # seed: batch in progress
        self.assertEqual(status, 409)
        self.assertEqual(self.status_of("customer_orders", "order_id", 3), "In Production")

    def test_search_filters_and_detail(self):
        html = self.manager.page("/orders?status=Dispatched")
        self.assertIn("ORD-2026-0002", html)
        self.assertNotIn("ORD-2026-0006", html)
        self.assertIn("Hotel Greenleaf", self.manager.page("/orders?q=greenleaf"))
        self.assertIn("ORD-2026-0001", self.manager.page("/orders?from=2026-10-01&to=2026-10-05"))
        detail = self.manager.page("/orders/2")
        for text in ("BATCH-2026-002", "INV-2026-0002", "DSP-2026-0002", "Choco Oat Cookies 250g", "26,200.00"):
            self.assertIn(text, detail)
        self.assertEqual(self.manager.c.get("/orders/9999").status_code, 404)

    def test_permissions(self):
        payload = {"customer_id": CUSTOMER, "order_date": TODAY, "required_delivery_date": LATER,
                   "items": [{"product_name": "X", "quantity": 1, "unit_price": 1}]}
        self.assertEqual(self.operator.api("POST", "/api/orders", payload)[0], 403)
        self.assertEqual(self.operator.c.get("/orders").status_code, 403)
        # Salesman can submit orders and see only their own orders
        status, body = self.salesman.api("POST", "/api/orders", payload)
        self.assertEqual(status, 201, body)
        self.assertEqual(self.salesman.api("POST", f"/api/orders/{body['id']}/status", {"status": "Confirmed"})[0], 403)
        self.assertEqual(self.salesman.c.get("/orders/5").status_code, 403)     # created by factory admin, not salesman


class ProductionTests(Base):
    def test_materials_are_deducted_once_and_only_the_difference(self):
        oid, item = self.order()
        bid = self.batch(oid, item)
        flour, sugar = self.material(100, f"Flour{oid}"), self.material(50, f"Sugar{oid}")

        status, body = self.set_materials(bid, [{"material_id": flour, "quantity_used": 30}, {"material_id": sugar, "quantity_used": 5}])
        self.assertEqual(status, 200, body)
        self.assertEqual((self.stock(flour), self.stock(sugar)), (70, 45))
        txn = db_query("SELECT * FROM material_transactions WHERE batch_id=? AND material_id=?", (bid, flour))[0]
        self.assertEqual((txn["transaction_type"], txn["quantity_change"], txn["balance_after"]), ("CONSUMPTION", -30, 70))

        # saving the SAME list again must not deduct again
        status, body = self.set_materials(bid, [{"material_id": flour, "quantity_used": 30}, {"material_id": sugar, "quantity_used": 5}])
        self.assertEqual((status, body["changed"]), (200, 0))
        self.assertEqual(self.stock(flour), 70)
        # editing batch details never touches inventory
        self.assertEqual(self.operator.api("PUT", f"/api/production/{bid}", {"planned_quantity": 60, "notes": "bigger"})[0], 200)
        self.assertEqual(self.stock(flour), 70)

        # use MORE: only the extra 10 is taken
        self.set_materials(bid, [{"material_id": flour, "quantity_used": 40}, {"material_id": sugar, "quantity_used": 5}])
        self.assertEqual(self.stock(flour), 60)
        # use LESS: the difference goes back as a RETURN
        self.set_materials(bid, [{"material_id": flour, "quantity_used": 25}])             # sugar removed completely
        self.assertEqual((self.stock(flour), self.stock(sugar)), (75, 50))
        last = db_query("SELECT transaction_type, quantity_change FROM material_transactions WHERE batch_id=? AND material_id=? ORDER BY transaction_id DESC", (bid, flour))[0]
        self.assertEqual((last[0], last[1]), ("RETURN", 15))
        self.assertEqual(len(db_query("SELECT 1 FROM batch_materials WHERE batch_id=?", (bid,))), 1)    # one row per material
        for mid in (flour, sugar):                                                         # stock always equals its history
            total = db_query("SELECT SUM(quantity_change) FROM material_transactions WHERE material_id=?", (mid,))[0][0]
            self.assertAlmostEqual(total, self.stock(mid))
        self.assertIn("Used in", self.operator.page(f"/inventory/{flour}"))

    def test_not_enough_stock_changes_nothing(self):
        oid, item = self.order()
        bid = self.batch(oid, item)
        plenty, scarce = self.material(100, f"Plenty{oid}"), self.material(5, f"Scarce{oid}")
        status, body = self.set_materials(bid, [{"material_id": plenty, "quantity_used": 10}, {"material_id": scarce, "quantity_used": 6}])
        self.assertEqual(status, 409)
        self.assertIn("Not enough", body["message"])
        self.assertEqual((self.stock(plenty), self.stock(scarce)), (100, 5))              # first row was rolled back too
        self.assertEqual(db_query("SELECT COUNT(*) FROM batch_materials WHERE batch_id=?", (bid,))[0][0], 0)
        for bad in ([{"material_id": plenty, "quantity_used": -1}], [{"material_id": 99999, "quantity_used": 1}],
                    [{"material_id": plenty, "quantity_used": 1}, {"material_id": plenty, "quantity_used": 2}]):
            self.assertEqual(self.set_materials(bid, bad)[0], 422)

    def test_full_workflow_order_to_completion(self):
        """The spec workflow: order -> batch -> materials -> inspection -> approval -> completion."""
        mid = self.material(200, "WorkflowFlour")
        oid, item = self.order(qty=50)
        self.assertEqual(self.manager.api("POST", f"/api/orders/{oid}/status", {"status": "Confirmed"})[0], 200)
        bid = self.batch(oid, item, 50)
        self.assertRegex(db_query("SELECT batch_code FROM production_batches WHERE batch_id=?", (bid,))[0][0], r"BATCH-\d{4}-\d{3}")

        # rules before anything is done
        self.assertEqual(self.operator.api("POST", f"/api/production/{bid}/status", {"status": "Completed"})[0], 409)   # Planned -> Completed not allowed
        self.assertEqual(self.operator.api("POST", f"/api/production/{bid}/status", {"status": "In Progress"})[0], 200)
        self.assertEqual(self.status_of("customer_orders", "order_id", oid), "In Production")                          # automatic
        self.assertEqual(db_query("SELECT start_date FROM production_batches WHERE batch_id=?", (bid,))[0][0], TODAY)
        status, body = self.operator.api("POST", f"/api/production/{bid}/status", {"status": "Completed", "actual_quantity": 50})
        self.assertEqual(status, 409)                                                                                  # no materials yet
        self.assertEqual(self.set_materials(bid, [{"material_id": mid, "quantity_used": 60}])[0], 200)
        self.assertEqual(self.stock(mid), 140)

        # quality gate
        status, body = self.inspector.api("POST", f"/api/production/{bid}/approve")
        self.assertEqual(status, 409)
        self.assertIn("No required quality check", body["message"])
        self.assertEqual(self.check(bid, "Fail")[0], 201)
        status, body = self.inspector.api("POST", f"/api/production/{bid}/approve")
        self.assertEqual(status, 409)
        self.assertIn("Moisture", body["message"])
        self.assertEqual(self.manager.api("POST", f"/api/production/{bid}/approve")[0], 403)                          # factory admin cannot approve QC
        self.assertEqual(self.check(bid, "Pass")[0], 201)                                                              # corrected + re-tested
        self.assertEqual(self.check(bid, "Pass", "Net weight", is_required=False)[0], 201)
        self.assertEqual(self.inspector.api("POST", f"/api/production/{bid}/approve")[0], 200)
        self.assertEqual(db_query("SELECT quality_status FROM production_batches WHERE batch_id=?", (bid,))[0][0], "Approved")

        # complete: quantity + wastage recorded, then the order completes automatically
        self.assertEqual(self.operator.api("POST", f"/api/production/{bid}/status", {"status": "Completed"})[0], 422)
        status, body = self.operator.api("POST", f"/api/production/{bid}/status", {"status": "Completed", "actual_quantity": 52, "wastage_quantity": 3, "completion_date": TODAY})
        self.assertEqual(status, 200, body)
        row = db_query("SELECT status, actual_quantity, wastage_quantity, completion_date FROM production_batches WHERE batch_id=?", (bid,))[0]
        self.assertEqual((row[0], row[1], row[2], row[3]), ("Completed", 52, 3, TODAY))
        self.assertEqual(self.status_of("customer_orders", "order_id", oid), "Completed")

        # a later failing check withdraws approval and re-opens the order
        self.assertEqual(self.check(bid, "Fail", "Seal integrity")[0], 201)
        self.assertEqual(db_query("SELECT quality_status FROM production_batches WHERE batch_id=?", (bid,))[0][0], "Pending")
        self.assertEqual(self.status_of("customer_orders", "order_id", oid), "In Production")
        self.assertEqual(db_query("SELECT COUNT(*) FROM alerts WHERE alert_type='QUALITY_FAILURE' AND is_read=0")[0][0] >= 1, True)

        # traceability pages show the whole chain
        html = self.operator.page(f"/production/{bid}")
        for text in ("WorkflowFlour", "Seal integrity", "Moisture", "Re-bake"):
            self.assertIn(text, html)
        self.assertGreaterEqual(db_query("SELECT COUNT(*) FROM audit_logs WHERE table_name='production_batches' AND record_id=?", (bid,))[0][0], 4)

    def test_status_transition_rules(self):
        oid, item = self.order()
        bid = self.batch(oid, item)
        self.assertEqual(self.operator.api("POST", f"/api/production/{bid}/status", {"status": "On Hold"})[0], 200)
        self.assertEqual(self.operator.api("POST", f"/api/production/{bid}/status", {"status": "Completed"})[0], 409)
        self.assertEqual(self.operator.api("POST", f"/api/production/{bid}/status", {"status": "In Progress"})[0], 200)
        self.assertEqual(self.manager.api("POST", f"/api/production/{bid}/status", {"status": "On Hold"})[0], 403)
        self.assertEqual(self.operator.api("POST", f"/api/production/{bid}/status", {"status": "Rejected"})[0], 200)
        self.assertEqual(db_query("SELECT quality_status FROM production_batches WHERE batch_id=?", (bid,))[0][0], "Rejected")
        self.assertEqual(self.operator.api("POST", f"/api/production/{bid}/status", {"status": "In Progress"})[0], 409)   # final
        mid = self.material(10, f"Rej{oid}")
        self.assertEqual(self.set_materials(bid, [{"material_id": mid, "quantity_used": 1}])[0], 409)
        self.assertEqual(self.operator.api("PUT", f"/api/production/{bid}", {"planned_quantity": 5})[0], 409)

    def test_batch_creation_rules_and_delete(self):
        oid, item = self.order()
        other_order, other_item = self.order(product="Other")
        status, body = self.operator.api("POST", "/api/production", {"order_id": oid, "order_item_id": other_item, "planned_quantity": 5})
        self.assertEqual(status, 422)                                              # line belongs to another order
        self.assertEqual(self.operator.api("POST", "/api/production", {"order_id": oid, "order_item_id": item, "planned_quantity": 0})[0], 422)
        bid = self.batch(oid, item)
        self.assertEqual(self.operator.api("DELETE", f"/api/production/{bid}")[0], 403)      # only owner deletes
        mid = self.material(10, f"Del{oid}")
        self.set_materials(bid, [{"material_id": mid, "quantity_used": 1}])
        self.assertEqual(self.owner.api("DELETE", f"/api/production/{bid}")[0], 409)       # has materials
        empty = self.batch(oid, item, 5)
        self.assertEqual(self.owner.api("DELETE", f"/api/production/{empty}")[0], 200)
        # cancelled orders cannot get batches
        self.manager.api("POST", f"/api/orders/{other_order}/status", {"status": "Cancelled"})
        status, body = self.operator.api("POST", "/api/production", {"order_id": other_order, "order_item_id": other_item, "planned_quantity": 5})
        self.assertEqual(status, 422)

    def test_inspection_form_on_batch_page_has_its_batch_and_inspectors(self):
        """Regression: the pop-up on the batch page must contain the batch, or the browser cannot submit it."""
        html = self.inspector.page("/production/3")
        modal = html.split('id="qualityModal"')[1]
        self.assertIn('<option value="3">BATCH-2026-003', modal)
        self.assertIn("Production Supervisor (production_supervisor)", modal)
        self.assertIn('data-defaults=\'{"batch_id": 3, "inspector_id": 3', html)

    def test_pages_and_filters(self):
        self.assertIn("BATCH-2026-003", self.operator.page("/production?status=In+Progress"))
        self.assertNotIn("BATCH-2026-001", self.operator.page("/production?status=In+Progress"))
        self.assertIn("BATCH-2026-005", self.operator.page("/production?q=oat+crunch"))
        html = self.operator.page("/production/2")                                    # seed batch with fail + re-test
        for text in ("Cocoa Powder", "Pack seal integrity", "Approved", "DSP-2026-0002"):
            self.assertIn(text, html)
        self.assertIn("All required checks have passed", html)
        self.assertIn("Required check not passed: Moisture content", self.operator.page("/production/5"))


class QualityTests(Base):
    def started_batch(self):
        oid, item = self.order()
        bid = self.batch(oid, item)
        self.operator.api("POST", f"/api/production/{bid}/status", {"status": "In Progress"})
        return bid

    def test_inspection_rules(self):
        oid, item = self.order()
        planned = self.batch(oid, item)
        self.assertEqual(self.check(planned)[0], 422)                                # planned batch cannot be inspected
        bid = self.started_batch()
        status, body = self.inspector.api("POST", "/api/quality", {
            "batch_id": bid, "inspection_date": TODAY, "inspector_id": 3, "quality_parameter": "Moisture",
            "expected_value": "<= 5", "observed_value": "9", "result": "Fail"})
        self.assertEqual(status, 422)
        self.assertIn("corrective_action", body["errors"])                           # fail needs a corrective action
        status, body = self.inspector.api("POST", "/api/quality", {"batch_id": bid, "inspection_date": "2999-01-01", "inspector_id": 3,
            "quality_parameter": "x", "expected_value": "x", "observed_value": "x", "result": "Pass"})
        self.assertEqual(status, 422)
        self.assertIn("inspection_date", body["errors"])
        status, body = self.check(bid, inspection_date="2000-01-01")
        self.assertEqual(status, 422)
        self.assertEqual(self.check(bid, result="Maybe")[0], 422)
        self.assertEqual(self.check(bid, inspector_id=9999)[0], 422)
        self.assertEqual(self.manager.api("POST", "/api/quality", {})[0], 403)

    def test_edit_delete_and_approval_follow_the_checks(self):
        bid = self.started_batch()
        cid = self.check(bid, "Pass")[1]["id"]
        self.assertEqual(self.inspector.api("POST", f"/api/production/{bid}/approve")[0], 200)
        # editing the passing check into a fail withdraws the approval
        status, _ = self.inspector.api("PUT", f"/api/quality/{cid}", {
            "batch_id": bid, "inspection_date": TODAY, "inspector_id": 3, "quality_parameter": "Moisture",
            "expected_value": "<= 5 %", "observed_value": "9 %", "result": "Fail", "corrective_action": "Re-bake"})
        self.assertEqual(status, 200)
        self.assertEqual(db_query("SELECT quality_status FROM production_batches WHERE batch_id=?", (bid,))[0][0], "Pending")
        self.assertEqual(self.inspector.api("DELETE", f"/api/quality/{cid}")[0], 403)           # only owner deletes
        self.assertEqual(self.owner.api("DELETE", f"/api/quality/{cid}")[0], 200)
        self.assertEqual(db_query("SELECT COUNT(*) FROM quality_checks WHERE inspection_id=?", (cid,))[0][0], 0)

    def test_history_page_filters_and_open_failures(self):
        html = self.inspector.page("/quality")
        for text in ("QC-0001", "Pack seal integrity", "Moisture content", "re-tested"):
            self.assertIn(text, html)
        def rows(url):                                   # only the table body (the filter dropdown lists every batch)
            return self.inspector.page(url).split("<tbody>")[1].split("</tbody>")[0]
        fails = rows("/quality?result=Fail")
        self.assertIn("BATCH-2026-005", fails)
        self.assertNotIn("BATCH-2026-001", fails)
        self.assertIn("BATCH-2026-002", rows("/quality?batch=2"))
        self.assertNotIn("BATCH-2026-005", rows("/quality?batch=2"))
        self.assertIn("Moisture content", rows("/quality?q=moisture"))
        self.assertNotIn("Net weight", rows("/quality?q=moisture"))
        self.assertIn("No inspections match", self.inspector.page("/quality?q=zzzz-none"))
        self.assertIn("Record inspection", self.inspector.page("/quality"))
        self.assertEqual(self.manager.c.get("/quality").status_code, 403)


if __name__ == "__main__":
    unittest.main()
