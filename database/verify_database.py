"""
database/verify_database.py
---------------------------
Read-only health check of tracebite.db. Run it after you edited data by hand in VS Code:

    python database/verify_database.py

It prints PASS / FAIL for each rule and ends with a summary. It never changes any data.
A FAIL names the records to look at, so you can fix them with an UPDATE or DELETE.
"""

import sqlite3
import sys
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "tracebite.db"

# (name, SQL that returns the BAD rows, hint)  - an empty result means the rule holds
CHECKS = [
    ("Foreign keys are valid (no record points to a missing record)", "PRAGMA foreign_key_check", "Run PRAGMA foreign_key_check; in VS Code to see the table and row."),
    ("No negative stock",
     "SELECT material_id, material_name, quantity FROM raw_materials WHERE quantity < 0", "Stock can never be below zero."),
    ("Stock equals the sum of its stock movements",
     """SELECT m.material_id, m.material_name, m.quantity, COALESCE(SUM(t.quantity_change), 0) AS history
        FROM raw_materials m LEFT JOIN material_transactions t USING (material_id)
        GROUP BY m.material_id HAVING ABS(m.quantity - COALESCE(SUM(t.quantity_change), 0)) > 0.0001""",
     "If you changed raw_materials.quantity by hand, also insert a matching row in material_transactions (see sql_examples.sql)."),
    ("Every material used in a batch has a matching consumption record",
     """SELECT bm.batch_id, bm.material_id, bm.quantity_used,
               COALESCE((SELECT -SUM(t.quantity_change) FROM material_transactions t
                         WHERE t.batch_id = bm.batch_id AND t.material_id = bm.material_id
                           AND t.transaction_type IN ('CONSUMPTION', 'RETURN')), 0) AS recorded
        FROM batch_materials bm
        WHERE ABS(bm.quantity_used - COALESCE((SELECT -SUM(t.quantity_change) FROM material_transactions t
                         WHERE t.batch_id = bm.batch_id AND t.material_id = bm.material_id
                           AND t.transaction_type IN ('CONSUMPTION', 'RETURN')), 0)) > 0.0001""",
     "Batch materials should only be changed from the Production page so inventory stays in step."),
    ("Order total equals the sum of its product lines",
     """SELECT o.order_id, o.order_number, o.total_amount, SUM(i.line_total) AS lines
        FROM customer_orders o JOIN order_items i USING (order_id)
        GROUP BY o.order_id HAVING ABS(o.total_amount - SUM(i.line_total)) > 0.005""",
     "UPDATE customer_orders SET total_amount = (SELECT SUM(line_total) FROM order_items WHERE order_id = X) WHERE order_id = X;"),
    ("Orders without any product line",
     "SELECT order_id, order_number FROM customer_orders WHERE order_id NOT IN (SELECT order_id FROM order_items)", "An order needs at least one product."),
    ("Invoice subtotal equals the sum of its lines",
     """SELECT v.invoice_id, v.invoice_number, v.subtotal, SUM(i.line_total) AS lines
        FROM invoices v JOIN invoice_items i USING (invoice_id)
        GROUP BY v.invoice_id HAVING ABS(v.subtotal - SUM(i.line_total)) > 0.005""", ""),
    ("No invoice is overpaid",
     """SELECT v.invoice_id, v.invoice_number, v.total_amount, SUM(p.amount) AS paid
        FROM invoices v JOIN payments p USING (invoice_id)
        GROUP BY v.invoice_id HAVING SUM(p.amount) > v.total_amount + 0.005""", "Payments must not exceed the invoice total."),
    ("Invoice status matches its payments (Paid only when fully paid)",
     """SELECT v.invoice_id, v.invoice_number, v.status, v.total_amount, COALESCE(SUM(p.amount), 0) AS paid
        FROM invoices v LEFT JOIN payments p USING (invoice_id)
        GROUP BY v.invoice_id
        HAVING (v.status = 'Paid' AND ABS(v.total_amount - COALESCE(SUM(p.amount), 0)) > 0.005)
            OR (v.status <> 'Paid' AND ABS(v.total_amount - COALESCE(SUM(p.amount), 0)) <= 0.005)""",
     "Open the Invoices page once: statuses are recalculated automatically."),
    ("Dispatched quantity never exceeds the quantity produced",
     """SELECT b.batch_id, b.batch_code, b.actual_quantity, SUM(d.quantity) AS dispatched
        FROM production_batches b JOIN dispatches d USING (batch_id)
        WHERE d.status <> 'Returned' GROUP BY b.batch_id HAVING SUM(d.quantity) > b.actual_quantity + 0.0001""", ""),
    ("Only quality-approved batches were dispatched",
     """SELECT d.dispatch_id, d.dispatch_number, b.batch_code, b.quality_status
        FROM dispatches d JOIN production_batches b USING (batch_id)
        WHERE d.status <> 'Ready' AND b.quality_status <> 'Approved'""", "Goods that left must come from an approved batch."),
    ("Approved batches have no unresolved failed required check",
     """SELECT b.batch_id, b.batch_code, q.quality_parameter
        FROM production_batches b JOIN quality_checks q USING (batch_id)
        WHERE b.quality_status = 'Approved' AND q.is_required = 1 AND q.result = 'Fail'
          AND NOT EXISTS (SELECT 1 FROM quality_checks q2 WHERE q2.batch_id = q.batch_id
                          AND LOWER(q2.quality_parameter) = LOWER(q.quality_parameter)
                          AND q2.result = 'Pass' AND q2.inspection_id > q.inspection_id)""",
     "Withdraw the approval on the batch page or add a passing re-test."),
    ("Completed batches have a produced quantity and a completion date",
     "SELECT batch_id, batch_code FROM production_batches WHERE status = 'Completed' AND (actual_quantity <= 0 OR completion_date IS NULL)", ""),
    ("Every user has a hashed password (never plain text)",
     "SELECT user_id, username FROM users WHERE length(password_hash) < 40 OR password_hash NOT LIKE '%:%'",
     "Passwords must be set through Settings > Users so they are hashed."),
]


def run_checks(conn):
    """Returns a list of (name, ok, bad_rows, hint)."""
    results = []
    for name, sql, hint in CHECKS:
        bad = conn.execute(sql).fetchall()
        results.append((name, not bad, bad, hint))
    return results


def main():
    if not DB_PATH.exists():
        print(f"{DB_PATH} does not exist yet - run the app (python app.py) once to create it.")
        return 1
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)       # read-only connection
    conn.row_factory = sqlite3.Row
    failed = 0
    for name, ok, bad, hint in run_checks(conn):
        print(("PASS  " if ok else "FAIL  ") + name)
        if not ok:
            failed += 1
            for row in bad[:5]:
                print("        ", dict(row) if isinstance(row, sqlite3.Row) else tuple(row))
            if len(bad) > 5:
                print(f"         ... and {len(bad) - 5} more")
            if hint:
                print("         Hint:", hint)
    print()
    print("Row counts:")
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        print(f"  {table:24}{conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]}")
    print()
    print("All checks passed." if not failed else f"{failed} check(s) need attention.")
    conn.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
