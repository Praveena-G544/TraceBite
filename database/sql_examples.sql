-- =====================================================================
-- TraceBite - SQL examples for VS Code
-- File: database/sql_examples.sql
--
-- HOW TO USE
--   1. Open database/tracebite.db with a SQLite extension (see README.md).
--   2. Open a new query editor and paste one example at a time (or open this file and
--      run the statement under your cursor).
--   3. After INSERT / UPDATE / DELETE, press F5 in the browser - the website reads the
--      database on every page load, so your change appears.
--
-- IMPORTANT
--   * SQLite switches foreign-key checking OFF for every new connection. Run the first
--     line below at the start of each editing session so deletes/inserts that would
--     break relationships are refused.
--   * The examples that change data use made-up "Sample ..." rows, so they are safe.
--     They are numbered in the order they should be run.
--   * Prefer the website for stock, production, invoices and payments: it keeps the
--     history tables and the audit log consistent. Use SQL for browsing, fixing typos
--     and learning.
--   * After manual changes, run:  python database/verify_database.py
--   * Lines starting with "-- EXPECT ERROR" are examples that SHOULD be refused.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- =====================================================================
-- A. SELECT  (read data - always safe)
-- =====================================================================

-- A1. All customers
SELECT customer_id, customer_name, contact_number, email, registration_date
FROM customers ORDER BY customer_name;

-- A2. Orders with their customer
SELECT o.order_number, c.customer_name, o.order_date, o.required_delivery_date, o.status, o.total_amount
FROM customer_orders o JOIN customers c ON c.customer_id = o.customer_id
ORDER BY o.order_date DESC;

-- A3. Materials below their minimum stock level
SELECT m.material_name, m.quantity, m.unit, m.min_stock_level, s.supplier_name
FROM raw_materials m LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
WHERE m.quantity < m.min_stock_level;

-- A4. Stock history of one material (every movement, oldest first)
SELECT t.transaction_date, t.transaction_type, t.quantity_change, t.balance_after, t.reference_note
FROM material_transactions t JOIN raw_materials m ON m.material_id = t.material_id
WHERE m.material_name = 'Wheat Flour' ORDER BY t.transaction_id;

-- A5. Traceability with plain SQL: order -> batch -> materials -> supplier
SELECT o.order_number, b.batch_code, m.material_name, bm.quantity_used, m.unit, s.supplier_name
FROM customer_orders o
JOIN production_batches b ON b.order_id = o.order_id
JOIN batch_materials bm ON bm.batch_id = b.batch_id
JOIN raw_materials m ON m.material_id = bm.material_id
LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
WHERE o.order_number = 'ORD-2026-0001' ORDER BY m.material_name;

-- A6. Quality inspections of one batch
SELECT q.inspection_date, q.quality_parameter, q.expected_value, q.observed_value, q.result, q.corrective_action
FROM quality_checks q JOIN production_batches b ON b.batch_id = q.batch_id
WHERE b.batch_code = 'BATCH-2026-002' ORDER BY q.inspection_id;

-- A7. Invoices with amount paid and balance
SELECT i.invoice_number, i.status, i.total_amount, COALESCE(SUM(p.amount), 0) AS paid,
       i.total_amount - COALESCE(SUM(p.amount), 0) AS balance
FROM invoices i LEFT JOIN payments p ON p.invoice_id = i.invoice_id
GROUP BY i.invoice_id ORDER BY i.invoice_number;

-- A8. Dispatches that are not delivered yet
SELECT d.dispatch_number, o.order_number, d.quantity, d.status, d.transporter, d.tracking_number
FROM dispatches d JOIN customer_orders o ON o.order_id = d.order_id
WHERE d.status NOT IN ('Delivered', 'Returned');

-- A9. The latest 10 audit-log lines
SELECT log_time, actor, action, table_name, record_id, details
FROM audit_logs ORDER BY log_id DESC LIMIT 10;

-- A10. Health checks built into SQLite
PRAGMA foreign_key_check;
PRAGMA integrity_check;

-- =====================================================================
-- B. INSERT  (add rows)
-- =====================================================================

-- B1. A customer
INSERT INTO customers (customer_name, contact_number, email, address)
VALUES ('Sample Customer', '9000000099', 'sample@customer.example', '1 Sample Road');

-- B2. A supplier
INSERT INTO suppliers (supplier_name, contact_number, email)
VALUES ('Sample Supplier', '9000000098', 'sample@supplier.example');

-- B3. A raw material linked to that supplier (starts with no stock)
INSERT INTO raw_materials (material_name, category, quantity, unit, min_stock_level, supplier_id, unit_cost)
VALUES ('Sample Salt', 'Dry Ingredient', 0, 'kg', 5,
        (SELECT supplier_id FROM suppliers WHERE supplier_name = 'Sample Supplier'), 20);

-- B4. Receive 50 kg the correct way: change the stock AND record the movement.
--     (Two statements - run them together. The website does this for you in Inventory.)
UPDATE raw_materials SET quantity = quantity + 50 WHERE material_name = 'Sample Salt';

INSERT INTO material_transactions (material_id, transaction_type, quantity_change, balance_after, supplier_id, reference_note)
SELECT material_id, 'RECEIPT', 50, quantity, supplier_id, 'Added by hand in VS Code'
FROM raw_materials WHERE material_name = 'Sample Salt';

-- B5. Check that stock and history agree (this returns NO rows when everything is consistent)
SELECT m.material_name, m.quantity, SUM(t.quantity_change) AS history
FROM raw_materials m JOIN material_transactions t ON t.material_id = m.material_id
WHERE m.material_name = 'Sample Salt'
GROUP BY m.material_id HAVING ABS(m.quantity - SUM(t.quantity_change)) > 0.0001;

-- =====================================================================
-- C. UPDATE  (change rows - always use WHERE!)
-- =====================================================================

-- C1. Fix a phone number
UPDATE customers SET contact_number = '9000000100' WHERE customer_name = 'Sample Customer';

-- C2. Move a delivery date
UPDATE customer_orders SET required_delivery_date = '2026-12-31' WHERE order_number = 'ORD-2026-0004';

-- C3. Change the default tax rate used for NEW invoices (existing invoices keep their rate)
UPDATE settings SET setting_value = '12' WHERE setting_key = 'tax_rate_percent';
UPDATE settings SET setting_value = '5'  WHERE setting_key = 'tax_rate_percent';

-- C4. Rename a material
UPDATE raw_materials SET material_name = 'Sample Table Salt' WHERE material_name = 'Sample Salt';

-- =====================================================================
-- D. DELETE  (remove rows - the database refuses deletes that would break relationships)
-- =====================================================================

-- D1. Delete the sample material (its stock history is deleted with it)
DELETE FROM raw_materials WHERE material_name = 'Sample Table Salt';

-- D2. Delete the sample supplier (works because nothing refers to it any more)
DELETE FROM suppliers WHERE supplier_name = 'Sample Supplier';

-- D3. Delete the sample customer
DELETE FROM customers WHERE customer_name = 'Sample Customer';

-- =====================================================================
-- E. CREATE and ALTER  (change the structure - the website keeps working)
-- =====================================================================

-- E1. Add a column to customers
ALTER TABLE customers ADD COLUMN gst_number TEXT;

-- E2. Use it
UPDATE customers SET gst_number = '27ABCDE1234F1Z5' WHERE customer_name = 'Fresh Mart Supermarkets';
SELECT customer_name, gst_number FROM customers WHERE gst_number IS NOT NULL;

-- E3. Remove it again (needs SQLite 3.35 or newer, which current VS Code extensions include)
ALTER TABLE customers DROP COLUMN gst_number;

-- E4. A view = a saved query you can SELECT from like a table
CREATE VIEW IF NOT EXISTS v_order_overview AS
SELECT o.order_number, c.customer_name, o.status, o.total_amount
FROM customer_orders o JOIN customers c ON c.customer_id = o.customer_id;

SELECT * FROM v_order_overview;

DROP VIEW IF EXISTS v_order_overview;

-- E5. An extra index to speed up searches
CREATE INDEX IF NOT EXISTS idx_customers_email ON customers(email);

-- =====================================================================
-- F. Things the database SHOULD refuse (rules are enforced in the database itself)
-- =====================================================================

-- F1. Stock cannot be negative
-- EXPECT ERROR
UPDATE raw_materials SET quantity = -5 WHERE material_name = 'Wheat Flour';

-- F2. An order must belong to a customer that exists (needs PRAGMA foreign_keys = ON)
-- EXPECT ERROR
INSERT INTO customer_orders (order_number, customer_id, order_date, required_delivery_date)
VALUES ('ORD-TEST-1', 9999, '2026-01-01', '2026-01-02');

-- F3. A customer who has orders cannot be deleted (needs PRAGMA foreign_keys = ON)
-- EXPECT ERROR
DELETE FROM customers WHERE customer_name = 'Fresh Mart Supermarkets';

-- F4. Only one invoice per order
-- EXPECT ERROR
INSERT INTO invoices (invoice_number, order_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, total_amount)
VALUES ('INV-TEST-1', 1, '2026-01-01', '2026-02-01', 10, 5, 0.5, 10.5);

-- F5. Payments must be positive and use a valid method
-- EXPECT ERROR
INSERT INTO payments (invoice_id, payment_date, amount, payment_method) VALUES (2, '2026-11-01', 0, 'Cash');

-- F6. Delivery date cannot be before the order date
-- EXPECT ERROR
INSERT INTO customer_orders (order_number, customer_id, order_date, required_delivery_date)
VALUES ('ORD-TEST-2', 1, '2026-05-10', '2026-05-01');
