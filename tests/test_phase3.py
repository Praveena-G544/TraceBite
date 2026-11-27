"""
tests/test_phase3.py
Checks the role-specific Dashboards, layout and API. Run from the project folder:

    python -m unittest tests.test_phase3 -v

Uses a temporary database copy - your real tracebite.db is never touched.
"""

import re
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import _common  # noqa: E402  (creates the shared test app + temp database)


def kpi_values(html):
    pattern = r'data-kpi="(\w+)".*?kpi-value">([^<]+)<'
    return {key: value for key, value in re.findall(pattern, html, re.S)}


class Phase3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _common.app

    def setUp(self):
        self.client = self.app.test_client()
        with self.client.session_transaction() as s:
            s["csrf_token"] = "tok"
        self.client.post("/login", data={"email": "owner@tracebite.com", "password": "owner123", "csrf_token": "tok"})

    def sql(self, statement, params=()):
        c = sqlite3.connect(_common.DB_PATH)
        c.execute(statement, params)
        c.commit()
        c.close()

    # -- layout
    def test_root_opens_dashboard(self):
        r = self.client.get("/", follow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Owner summary", r.data)

    def test_layout_has_sidebar_theme_toggle_and_all_menu_pages(self):
        html = self.client.get("/dashboard").get_data(as_text=True)
        for label in ["Dashboard", "Customers", "Suppliers", "Inventory", "Orders", "Production",
                      "Quality Control", "Invoices", "Dispatch", "Payments", "Reports &amp; Audit", "Settings"]:
            self.assertIn(label, html)
        self.assertIn("data-theme-toggle", html)
        self.assertIn("tracebite-theme", html)
        self.assertIn('class="nav-link active" href="/dashboard"', html)

    def test_every_sidebar_page_opens(self):
        for path in ["/dashboard", "/customers", "/suppliers", "/inventory", "/orders", "/production",
                     "/quality", "/invoices", "/dispatch", "/payments", "/reports", "/settings"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_login_page_has_no_sidebar(self):
        anon = self.app.test_client()
        html = anon.get("/login").get_data(as_text=True)
        self.assertNotIn('id="sidebar"', html)
        self.assertIn("data-theme-toggle", html)

    # -- dashboard numbers come from the database
    def test_owner_kpis_match_demo_data(self):
        html = self.client.get("/dashboard").get_data(as_text=True)
        k = kpi_values(html)
        self.assertIn("Today&#39;s orders", html)
        self.assertEqual(k["stock_value"], "Rs. 168,363.00")
        self.assertEqual(k["outstanding"], "Rs. 26,200.00")
        self.assertIn("Variance alerts", html)
        self.assertIn("Cost per packet", html)
        self.assertIn("cost_per_packet", k)

    def test_kpis_are_not_hardcoded(self):
        today = __import__("datetime").date.today().strftime("%Y-%m-%d")
        self.sql("INSERT INTO customer_orders (order_number, customer_id, order_date, required_delivery_date, status, total_amount) "
                 "VALUES ('ORD-TEST-1', 1, ?, '2026-12-31', 'Pending', 100)", (today,))
        k = kpi_values(self.client.get("/dashboard").get_data(as_text=True))
        self.assertEqual(k["todays_orders"], "1")
        data = self.client.get("/api/dashboard-data").get_json()["data"]
        self.assertEqual(data["order_status"]["values"][0], 2)      # Pending slice
        self.sql("DELETE FROM customer_orders WHERE order_number='ORD-TEST-1'")

    def test_low_stock_list_is_live(self):
        html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("Cocoa Powder", html)
        self.assertIn("Packaging Film", html)
        self.sql("UPDATE raw_materials SET quantity = 500 WHERE material_name='Cocoa Powder'")
        html = self.client.get("/dashboard").get_data(as_text=True)
        low_block = html.split("<h2>Low-stock alerts</h2>")[1].split("<h2>Outstanding dues</h2>")[0]
        self.assertNotIn("Cocoa Powder", low_block)
        self.assertIn("Packaging Film", low_block)
        self.sql("UPDATE raw_materials SET quantity = 8 WHERE material_name='Cocoa Powder'")

    def test_recent_orders_and_activities_listed(self):
        html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("ORD-2026-0006", html)
        self.assertIn("Fresh Mart Supermarkets", html)
        self.assertIn("status-in-production", html)
        self.assertIn("Recent activities", html)

    def test_role_specific_dashboards_show_only_needed_sections(self):
        salesman = _common.Client("salesman@tracebite.com", "salesman123").page("/dashboard")
        self.assertIn("Salesman dashboard", salesman)
        self.assertIn("Customer-wise sales", salesman)
        self.assertIn("ORD-2026-0001", salesman)          # salesman's own order
        self.assertNotIn("ORD-2026-0005", salesman)       # created by factory admin
        self.assertNotIn("Variance alerts", salesman)
        self.assertNotIn("Audit log", salesman)

        fadmin = _common.Client("factoryadmin@tracebite.com", "factoryadmin123").page("/dashboard")
        self.assertIn("Factory admin dashboard", fadmin)
        self.assertIn("Orders to verify", fadmin)
        self.assertIn("Open &amp; overdue invoices", fadmin)
        self.assertNotIn("Recent activities", fadmin)

        sup = _common.Client("productionsupervisor@tracebite.com", "productionsupervisor123").page("/dashboard")
        self.assertIn("Production floor dashboard", sup)
        self.assertIn("Production runs", sup)
        self.assertIn("Inventory overview", sup)
        self.assertNotIn("Outstanding dues", sup)

        acc = _common.Client("accountant@tracebite.com", "accountant123").page("/dashboard")
        self.assertIn("Accountant &amp; auditor dashboard", acc)
        self.assertIn("Reports &amp; CSV exports", acc)
        self.assertIn("GST billed", acc)
        self.assertNotIn("New order", acc)

    def test_chart_api(self):
        r = self.client.get("/api/dashboard-data", headers={"X-Requested-With": "fetch"})
        data = r.get_json()["data"]
        self.assertEqual(sum(data["order_status"]["values"]), 7)
        self.assertEqual(len(data["production"]["labels"]), 5)
        self.assertEqual(data["production"]["planned"][0], 500)
        self.assertEqual(self.app.test_client().get("/api/dashboard-data", headers={"X-Requested-With": "fetch"}).status_code, 401)

    # -- alerts bell
    def test_alerts_bell_and_mark_read(self):
        html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn('id="alert-count">5<', html)
        token = re.search(r'name="csrf-token" content="(\w+)"', html).group(1)
        r = self.client.post("/api/alerts/mark-read", headers={"X-CSRF-Token": token, "X-Requested-With": "fetch"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["success"])
        html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertNotIn('id="alert-count"', html)
        self.assertIn("No unread alerts", html)
        self.sql("UPDATE alerts SET is_read = 0")

    def test_mark_read_needs_csrf(self):
        r = self.client.post("/api/alerts/mark-read", headers={"X-Requested-With": "fetch"})
        self.assertEqual(r.status_code, 400)

    def test_dashboard_requires_login(self):
        self.assertEqual(self.app.test_client().get("/dashboard").status_code, 302)

    def test_static_assets_served(self):
        for path in ["/static/css/style.css", "/static/js/main.js", "/static/js/dashboard.js"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        css = self.client.get("/static/css/style.css").get_data(as_text=True)
        self.assertIn('[data-theme="dark"]', css)


if __name__ == "__main__":
    unittest.main()
