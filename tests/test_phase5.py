"""
tests/test_phase5.py
Traceability, reports, CSV export and the audit log (Phase 5). Run from the project folder:

    python -m unittest tests.test_phase5 -v

Uses a temporary database copy - your real tracebite.db is never touched.
The report tests use date filters that cover only the demonstration data, so they stay
exact even after other tests have added records dated "today".
"""

import csv
import io
import re
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import _common  # noqa: E402
from routes.reports import csv_safe  # noqa: E402
from utils.traceability import material_trace, order_trace  # noqa: E402

db_query = _common.db_query
Client = _common.Client
OCT = "from=2026-10-01&to=2026-10-31"
DEMO = "from=2026-10-01&to=2026-11-19"          # all demonstration dates (today's test records fall outside)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = Client("owner@tracebite.com", "owner123")
        cls.manager = Client("accountant@tracebite.com", "accountant123")
        cls.factory = Client("factoryadmin@tracebite.com", "factoryadmin123")
        cls.operator = Client("productionsupervisor@tracebite.com", "productionsupervisor123")
        cls.salesman = Client("salesman@tracebite.com", "salesman123")

    def rows(self, client, url):
        """Cell text of the first table's body rows, as lists."""
        html = client.page(url)
        body = html.split("<tbody>")[1].split("</tbody>")[0]
        out = []
        for tr in re.findall(r"<tr>(.*?)</tr>", body, re.S):
            cells = [re.sub(r"<[^>]+>", "", td).strip() for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            out.append([re.sub(r"\s+", " ", c) for c in cells])
        return out

    def summary(self, client, url):
        html = client.page(url)
        pairs = re.findall(r'kpi-label">([^<]+)</span><span class="kpi-value">\s*([^<]*?)\s*(?:<|$)', html)
        return {label: value.strip() for label, value in pairs}


class TraceTests(Base):
    def test_full_trace_of_a_finished_order(self):
        with _common.app.test_request_context("/"):
            from database.db import get_db
            data = order_trace(get_db(), 1)
        self.assertEqual(data["order"]["order_number"], "ORD-2026-0001")
        self.assertEqual(len(data["batches"]), 1)
        batch = data["batches"][0]
        self.assertEqual((batch["batch_code"], len(batch["materials"]), len(batch["checks"]), len(batch["movements"])), ("BATCH-2026-001", 7, 4, 7))
        self.assertTrue(batch["qc"]["ready"])
        self.assertTrue(all(m["receipts"] for m in batch["materials"]))                     # every material traced back to a delivery
        self.assertEqual({s["supplier_name"] for s in data["suppliers"]}, {"Sunrise Agro Traders", "Green Valley Dairy", "Cocoa Craft Ingredients", "PackWell Packaging"})
        self.assertEqual((data["invoice"]["invoice_number"], data["paid"], data["balance"]), ("INV-2026-0001", 42840, 0))
        self.assertEqual([d["dispatch_number"] for d in data["dispatches"]], ["DSP-2026-0001"])
        self.assertEqual(len(data["payments"]), 2)
        self.assertEqual([e["area"] for e in data["history"]][0], "Order")                  # history starts with the order
        self.assertEqual([e["date"] for e in data["history"]], sorted(e["date"] for e in data["history"]))
        self.assertTrue(any("Created BATCH-2026-001" in a["details"] for a in data["activity"]))
        self.assertTrue(any(a["actor"] == "productionsupervisor@tracebite.com" for a in data["activity"]))

    def test_trace_page_shows_the_whole_chain(self):
        html = self.manager.page("/reports/trace/1")
        for text in ("ORD-2026-0001", "Fresh Mart Supermarkets", "BATCH-2026-001", "Wheat Flour", "Salted Butter", "Sunrise Agro Traders",
                     "Demo opening stock", "Moisture content", "Metal detector", "All required checks have passed", "INV-2026-0001",
                     "DSP-2026-0001", "SML-784512", "NEFT-5521903", "UPI-9983120", "Total paid", "Order history", "Activity log"):
            self.assertIn(text, html)
        for step in ("Customer order", "Production batch", "Raw materials used", "Supplier information", "Quality inspections", "Invoice", "Dispatch", "Payments"):
            self.assertIn(step, html)

    def test_trace_with_failed_check_dispatches_and_balance(self):
        html = self.manager.page("/reports/trace/2")
        for text in ("Pack seal integrity", "Raised sealing temperature", "DSP-2026-0002", "DSP-2026-0003", "Rs. 26,200.00 outstanding", "In Transit"):
            self.assertIn(text, html)
        rejected = self.manager.page("/reports/trace/5")
        self.assertIn("Required check not passed: Moisture content", rejected)

    def test_order_without_production_still_traces(self):
        html = self.manager.page("/reports/trace/6")                                         # Pending order, nothing planned
        self.assertIn("No production batch yet", html)
        self.assertIn("Not invoiced yet", html)
        self.assertEqual(self.manager.c.get("/reports/trace/99999").status_code, 404)

    def test_every_record_belongs_to_exactly_one_trace(self):
        """Integrity: nothing is orphaned - batches, invoices, dispatches and payments all appear in an order trace."""
        with _common.app.test_request_context("/"):
            from database.db import get_db
            db = get_db()
            ids = [r[0] for r in db.execute("SELECT order_id FROM customer_orders")]
            traces = [order_trace(db, i) for i in ids]
            self.assertEqual(sum(len(t["batches"]) for t in traces), db.execute("SELECT COUNT(*) FROM production_batches").fetchone()[0])
            self.assertEqual(sum(1 for t in traces if t["invoice"]), db.execute("SELECT COUNT(*) FROM invoices").fetchone()[0])
            self.assertEqual(sum(len(t["dispatches"]) for t in traces), db.execute("SELECT COUNT(*) FROM dispatches").fetchone()[0])
            self.assertEqual(sum(len(t["payments"]) for t in traces), db.execute("SELECT COUNT(*) FROM payments").fetchone()[0])
            self.assertEqual(sum(len(b["checks"]) for t in traces for b in t["batches"]), db.execute("SELECT COUNT(*) FROM quality_checks").fetchone()[0])
            for t in traces:
                if t["invoice"]:
                    self.assertAlmostEqual(t["paid"], db.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE invoice_id=?", (t["invoice"]["invoice_id"],)).fetchone()[0])

    def test_material_where_used(self):
        with _common.app.test_request_context("/"):
            from database.db import get_db
            data = material_trace(get_db(), 1)                                                # Wheat Flour
            ranged = material_trace(get_db(), 1, "2026-11-01", "2026-11-30")
        seed_batches = {u["batch_code"] for u in data["uses"] if u["batch_code"] <= "BATCH-2026-005"}
        self.assertEqual(seed_batches, {"BATCH-2026-001", "BATCH-2026-002", "BATCH-2026-003", "BATCH-2026-005"})
        fresh = [c for c in data["customers"] if c["customer_name"] == "Fresh Mart Supermarkets"][0]
        self.assertEqual((fresh["dispatched"], fresh["orders"]), (480, ["ORD-2026-0001"]))
        sweet = [c for c in data["customers"] if c["customer_name"] == "Sweet Corner Bakery"][0]
        self.assertEqual(sweet["dispatched"], 400)                                            # 250 in transit + 150 ready
        self.assertEqual({u["batch_code"] for u in ranged["uses"] if u["batch_code"] <= "BATCH-2026-005"}, {"BATCH-2026-003", "BATCH-2026-005"})
        html = self.admin.page("/reports/trace/material/1")
        for text in ("Customers who received", "Sweet Corner Bakery", "Deliveries received", "Demo opening stock - wheat flour"):
            self.assertIn(text, html)
        self.assertEqual(self.admin.c.get("/reports/trace/material/9999").status_code, 404)

    def test_search_finds_every_kind_of_number(self):
        def target(q, client=None):
            r = (client or self.manager).c.get("/reports/trace", query_string={"q": q})
            return r.status_code, r.headers.get("Location", "")
        self.assertEqual(target("ORD-2026-0002"), (302, "/reports/trace/2"))
        self.assertEqual(target("ord-2026-0002"), (302, "/reports/trace/2"))                 # case-insensitive
        self.assertEqual(target("BATCH-2026-003"), (302, "/reports/trace/3"))
        self.assertEqual(target("INV-2026-0001"), (302, "/reports/trace/1"))
        self.assertEqual(target("DSP-2026-0002"), (302, "/reports/trace/2"))
        self.assertEqual(target("SML-784512"), (302, "/reports/trace/1"))                     # tracking number
        self.assertEqual(target("Cocoa"), (302, "/reports/trace/material/4"))                 # material by partial name
        self.assertEqual(target("nonsense-xyz"), (302, "/reports"))
        self.assertEqual(target(""), (302, "/reports"))
        self.assertEqual(self.operator.c.get("/reports/trace?q=ORD-2026-0002").status_code, 403)
        self.assertIn("Nothing found", self.manager.c.get("/reports", follow_redirects=False).get_data(as_text=True) +
                      self.manager.c.get("/reports/trace?q=zzz", follow_redirects=True).get_data(as_text=True))

    def test_permissions(self):
        self.assertEqual(self.operator.c.get("/reports/trace/1").status_code, 403)
        self.assertEqual(self.salesman.c.get("/reports/audit").status_code, 403)
        self.assertEqual(self.factory.c.get("/reports").status_code, 403)
        self.assertEqual(self.manager.c.get("/reports/audit").status_code, 200)
        self.assertEqual(self.admin.c.get("/reports/trace/1").status_code, 200)

    def test_trace_buttons_on_other_pages(self):
        self.assertIn('href="/reports/trace/2"', self.admin.page("/orders/2"))
        self.assertIn('href="/reports/trace/3#batch-3"', self.admin.page("/production/3"))
        self.assertIn('href="/reports/trace/2"', self.manager.page("/invoices/2"))
        self.assertIn('href="/reports/trace/material/1"', self.admin.page("/inventory/1"))
        self.assertNotIn("/reports/trace/", self.operator.page("/production/3"))


class ReportTests(Base):
    def test_monthly_orders(self):
        rows = self.rows(self.manager, f"/reports/orders?{OCT}")
        self.assertEqual(rows, [["2026-10", "3", "Rs. 84,800.00", "Rs. 42,400.00", "1", "1"]])
        summary = self.summary(self.manager, f"/reports/orders?{OCT}")
        self.assertEqual((summary["Orders"], summary["Order value"], summary["Delivered"], summary["Cancelled"]), ("3", "Rs. 84,800.00", "1", "1"))
        both = self.rows(self.manager, f"/reports/orders?{DEMO}")
        self.assertEqual([r[0] for r in both], ["2026-10", "2026-11"])
        self.assertEqual(both[1][1], "4")                                                      # Nov: orders 3, 4, 5, 6

    def test_accountant_core_reports_and_csv(self):
        for slug in ("sales", "gst", "stock", "purchases", "collections", "outstanding"):
            r = self.manager.c.get(f"/reports/{slug}?{DEMO}")
            self.assertEqual(r.status_code, 200, slug)
            csv_r = self.manager.c.get(f"/reports/{slug}?{DEMO}&format=csv")
            self.assertEqual(csv_r.status_code, 200, slug)
            self.assertTrue(csv_r.headers["Content-Type"].startswith("text/csv"), slug)
        gst_rows = self.rows(self.manager, f"/reports/gst?{DEMO}")
        self.assertTrue(any("INV-2026-0001" in r[0] for r in gst_rows))

    def test_production_performance(self):
        rows = self.rows(self.manager, f"/reports/production?{OCT}")
        self.assertEqual([r[0] for r in rows], ["BATCH-2026-001", "BATCH-2026-002"])
        cost1 = db_query("SELECT SUM(bm.quantity_used*m.unit_cost) FROM batch_materials bm JOIN raw_materials m USING(material_id) WHERE batch_id=1")[0][0]
        self.assertEqual(rows[0][8], f"Rs. {cost1:,.2f}")                                      # independent calculation
        self.assertEqual((rows[0][3], rows[0][4], rows[0][5]), ("500", "490", "98.0%"))
        summary = self.summary(self.manager, f"/reports/production?{OCT}")
        self.assertEqual((summary["Batches"], summary["Completed"], summary["Overall yield (completed)"]), ("2", "2", "98.9%"))
        self.assertTrue(summary["Average days to complete"].startswith("3.0"))
        self.assertEqual(self.operator.c.get(f"/reports/production?{OCT}").status_code, 403)

    def test_inventory_consumption(self):
        rows = {r[0]: r for r in self.rows(self.manager, f"/reports/consumption?{OCT}")}
        self.assertEqual(rows["Wheat Flour"][4], "100")                                        # 60 + 40 consumed in October
        self.assertEqual(rows["Salted Butter"][4], "70")
        self.assertEqual(rows["Wheat Flour"][8], "Rs. 3,800.00")                                # 100 kg x 38
        self.assertEqual(rows["Rolled Oats"][4], "30")                                         # batch 5 (Nov) excluded
        self.assertEqual(rows["Wheat Flour"][3], "0")                                          # opening stock arrived on 20 Sep, not in October
        sept = {r[0]: r for r in self.rows(self.manager, "/reports/consumption?from=2026-09-01&to=2026-09-30")}
        self.assertEqual(sept["Wheat Flour"][3], "1,000")
        self.assertEqual(sept["Wheat Flour"][4], "0")

    def test_low_stock(self):
        rows = {r[0]: r for r in self.rows(self.manager, "/reports/low-stock")}
        self.assertEqual((rows["Cocoa Powder"][3], rows["Cocoa Powder"][4], rows["Cocoa Powder"][5]), ("8", "15", "7"))
        self.assertEqual(rows["Cocoa Powder"][7], "Rs. 3,360.00")                              # 7 kg x 480
        self.assertEqual(rows["Packaging Film"][7], "Rs. 3,250.00")                             # 5 rolls x 650
        self.assertNotIn("Wheat Flour", rows)
        self.assertEqual(rows["Cocoa Powder"][8], "Cocoa Craft Ingredients")

    def test_quality_failures(self):
        rows = self.rows(self.manager, f"/reports/quality?{DEMO}")
        self.assertEqual(len(rows), 2)
        states = {r[1]: r[-1] for r in rows}
        self.assertEqual(states, {"BATCH-2026-002": "Resolved", "BATCH-2026-005": "Open"})
        summary = self.summary(self.manager, f"/reports/quality?{DEMO}")
        self.assertEqual((summary["Inspections"], summary["Failed"], summary["Failure rate"], summary["Still open"]), ("11", "2", "18.2%", "1"))
        self.assertEqual(self.operator.c.get(f"/reports/quality?{DEMO}").status_code, 403)

    def test_dispatch_performance(self):
        rows = self.rows(self.manager, f"/reports/dispatch?{DEMO}")
        self.assertEqual({r[0] for r in rows}, {"DSP-2026-0001", "DSP-2026-0002"})            # 0003 is dated 22 Nov
        summary = self.summary(self.manager, f"/reports/dispatch?{DEMO}")
        self.assertEqual((summary["Dispatches"], summary["Delivered"], summary["On-time rate"], summary["Average transit days"]), ("2", "1", "100.0%", "2.0 d"))
        delivered = [r for r in rows if r[0] == "DSP-2026-0001"][0]
        self.assertEqual(delivered[7], "2")                                                    # transit days

    def test_outstanding_payments(self):
        rows = self.rows(self.manager, f"/reports/outstanding?{OCT}")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0][0], rows[0][6]), ("INV-2026-0002", "Rs. 26,200.00"))
        self.assertEqual(int(rows[0][7]), max(0, (date.today() - date(2026, 11, 15)).days))
        summary = self.summary(self.manager, f"/reports/outstanding?{OCT}")
        self.assertEqual(summary["Total outstanding"], "Rs. 26,200.00")
        self.assertEqual(self.operator.c.get("/reports/outstanding").status_code, 403)

    def test_role_access(self):
        for client in (self.operator, self.salesman, self.factory):
            self.assertEqual(client.c.get("/reports").status_code, 403)
            self.assertEqual(client.c.get("/reports/outstanding").status_code, 403)
        hub = self.manager.page("/reports")
        for title in ("Monthly sales", "GST report", "Stock report", "Purchase report", "Collection report", "Outstanding payments", "Audit log"):
            self.assertIn(title, hub)
        # Accountant report links should never point to routes that return 403 for accountant
        for slug in ("production", "consumption", "low-stock", "quality", "dispatch"):
            html = self.manager.page(f"/reports/{slug}?{DEMO}")
            self.assertNotIn('href="/production/', html, slug)
            self.assertNotIn('href="/inventory/', html, slug)
            self.assertNotIn('href="/orders/', html, slug)
        self.assertEqual(self.manager.c.get("/reports/does-not-exist").status_code, 404)

    def test_date_filter_validation(self):
        self.assertIn("not a valid date", self.manager.c.get("/reports/orders?from=banana", follow_redirects=True).get_data(as_text=True))
        html = self.manager.c.get("/reports/orders?from=2026-12-01&to=2026-01-01").get_data(as_text=True)
        self.assertIn("From date is after the To date", html)
        self.assertIn("Nothing to report", self.manager.page("/reports/orders?from=2001-01-01&to=2001-12-31"))

    def test_csv_export(self):
        r = self.manager.c.get(f"/reports/orders?{OCT}&format=csv")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["Content-Type"].startswith("text/csv"))
        self.assertIn("tracebite_orders_", r.headers["Content-Disposition"])
        text = r.get_data(as_text=True)
        self.assertTrue(text.startswith("\ufeff"))
        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
        self.assertEqual(rows[0][:3], ["Month", "Orders", "Order value (excl. cancelled)"])
        self.assertEqual(rows[1][:3], ["2026-10", "3", "84800.0"])
        self.assertEqual(csv_safe("=HYPERLINK(1)"), "'=HYPERLINK(1)")
        self.assertEqual(csv_safe("+1"), "'+1")
        self.assertEqual(csv_safe("-5 days"), "'-5 days")
        self.assertEqual(csv_safe("Normal"), "Normal")
        self.assertEqual(csv_safe(-3.5), -3.5)
        self.assertEqual(self.operator.c.get("/reports/orders?format=csv").status_code, 403)

    def test_hub_key_figures_match_the_database(self):
        html = self.manager.page("/reports")
        invoiced = db_query("SELECT SUM(total_amount) FROM invoices")[0][0]
        paid = db_query("SELECT SUM(amount) FROM payments")[0][0]
        self.assertIn(f"{paid * 100 / invoiced:.1f}%", html)                                  # collection rate
        for text in ("Production yield", "Quality pass rate", "On-time delivery", "Order-to-delivery", "Collection rate",
                     "Traceability", "Monthly orders", "Audit log", "Orders per month", "Invoiced vs collected"):
            self.assertIn(text, html)
        chart = re.search(r'data-chart="moneyChart">(.*?)</script>', html, re.S).group(1)
        self.assertIn('"Invoiced"', chart)


class AuditTests(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # make sure there is a delete, enough lines for 2 pages, and entries for several modules
        status, body = cls.factory.api("POST", "/api/customers", {"customer_name": "Audit Temp Co", "contact_number": "9000000077"})
        cls.factory.api("DELETE", f"/api/customers/{body['id']}")
        cls.admin.api("POST", "/api/suppliers", {"supplier_name": "Audit Supplier", "contact_number": "9000000078"})
        import sqlite3
        conn = sqlite3.connect(_common.DB_PATH)
        conn.executemany("INSERT INTO audit_logs (log_time, actor, action, table_name, record_id, details) VALUES (?, 'tester', 'OTHER', 'settings', NULL, ?)",
                         [(f"2026-01-01 00:{i // 60:02d}:{i % 60:02d}", f"Bulk audit line {i}") for i in range(60)])
        conn.commit(); conn.close()

    def test_audit_page_and_filters(self):
        html = self.manager.page("/reports/audit")
        for text in ("Audit log", "Matching entries", "Create", "factoryadmin@tracebite.com"):
            self.assertIn(text, html)
        total = db_query("SELECT COUNT(*) FROM audit_logs")[0][0]
        self.assertIn(f"{total:,}", html)
        body = lambda url: self.manager.page(url).split("<tbody>")[1].split("</tbody>")[0]
        sup_rows = body("/reports/audit?actor=productionsupervisor@tracebite.com")
        self.assertIn("productionsupervisor@tracebite.com", sup_rows)
        self.assertNotIn("<td>factoryadmin@tracebite.com</td>", sup_rows)
        deletes = body("/reports/audit?action=DELETE")
        self.assertIn("Deleted customer Audit Temp Co", deletes)
        self.assertNotIn(">Create<", deletes)
        self.assertIn("BATCH-2026-005", self.manager.page("/reports/audit?q=rejected+after+failed"))
        self.assertIn("No audit entries match", self.manager.page("/reports/audit?q=zzzz-no-such-text"))
        self.assertIn("Bulk audit line 7", body("/reports/audit?actor=tester&from=2026-01-01&to=2026-01-01&q=line+7"))

    def test_audit_links_and_paging(self):
        html = self.manager.page("/reports/audit?table=customer_orders")
        self.assertRegex(html, r'href="/orders/\d+">customer_orders #\d+')
        total = db_query("SELECT COUNT(*) FROM audit_logs")[0][0]
        self.assertGreater(total, 50)
        page1 = self.manager.page("/reports/audit")
        page2 = self.manager.page("/reports/audit?page=2")
        self.assertIn("Page 1 of", page1)
        self.assertIn("Page 2 of", page2)
        self.assertNotEqual(page1.split("<tbody>")[1][:600], page2.split("<tbody>")[1][:600])
        self.assertIn("Older", page1)
        self.assertEqual(self.manager.c.get("/reports/audit?page=99999").status_code, 200)    # clamped to the last page
        self.assertEqual(self.manager.c.get("/reports/audit?page=abc").status_code, 200)
        self.assertIn("page=2", self.manager.page("/reports/audit?actor=tester"))              # filters are kept while paging

    def test_audit_csv(self):
        r = self.manager.c.get("/reports/audit?format=csv&actor=productionsupervisor@tracebite.com")
        rows = list(csv.reader(io.StringIO(r.get_data(as_text=True).lstrip("\ufeff"))))
        self.assertEqual(rows[0], ["Time", "Actor", "Action", "Table", "Record id", "Details"])
        self.assertTrue(all(row[1] == "productionsupervisor@tracebite.com" for row in rows[1:]))
        self.assertEqual(len(rows) - 1, db_query("SELECT COUNT(*) FROM audit_logs WHERE actor='productionsupervisor@tracebite.com'")[0][0])
        self.assertEqual(self.operator.c.get("/reports/audit?format=csv").status_code, 403)

    def test_workflow_actions_are_logged_with_an_actor(self):
        """The audit trail covers the modules and always names who acted."""
        self.admin.api("PUT", "/api/settings", {"company_name": "TraceBite Demo Foods", "currency_symbol": "Rs.", "tax_name": "GST",
                                                "tax_rate_percent": "5", "invoice_due_days": "30"})
        tables = {r[0] for r in db_query("SELECT DISTINCT table_name FROM audit_logs")}
        for needed in ("customers", "suppliers", "raw_materials", "customer_orders", "production_batches", "quality_checks",
                       "invoices", "dispatches", "payments", "settings"):
            self.assertIn(needed, tables, needed)
        self.assertEqual(db_query("SELECT COUNT(*) FROM audit_logs WHERE actor IS NULL OR actor = ''")[0][0], 0)
        self.assertEqual(db_query("SELECT COUNT(*) FROM audit_logs WHERE log_time IS NULL")[0][0], 0)
        actors = {r[0] for r in db_query("SELECT DISTINCT actor FROM audit_logs")}
        self.assertTrue({"factoryadmin@tracebite.com", "productionsupervisor@tracebite.com", "owner@tracebite.com"} <= actors)


if __name__ == "__main__":
    unittest.main()
