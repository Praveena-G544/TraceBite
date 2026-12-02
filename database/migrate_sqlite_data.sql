-- =====================================================================
-- TraceBite - SQLite to PostgreSQL Data Migration Script
-- Generated from database/tracebite.db
-- Run database/schema.sql first, then run this script in pgAdmin/psql.
-- =====================================================================

BEGIN;

TRUNCATE TABLE audit_logs, alerts, payments, dispatches, invoice_items, invoices, quality_checks, material_transactions, batch_materials, production_batches, order_items, customer_orders, raw_materials, suppliers, customers, users, settings RESTART IDENTITY CASCADE;

-- Table: settings (6 rows)
INSERT INTO settings (setting_key, setting_value, description) VALUES
  ('company_name', 'TraceBite Demo Foods', 'Name shown on invoices and reports'),
  ('currency_symbol', 'Rs.', 'Currency symbol shown next to amounts'),
  ('tax_name', 'GST', 'Tax label shown on invoices'),
  ('tax_rate_percent', '5', 'Default tax rate (%) used when generating invoices'),
  ('invoice_due_days', '30', 'Days between invoice date and due date'),
  ('demo_data_loaded', '1', 'Set to 1 when sample data was loaded');

-- Table: users (5 rows)
INSERT INTO users (user_id, username, full_name, password_hash, role, is_active, is_demo, created_at) VALUES
  (1, 'owner@tracebite.com', 'Owner', 'scrypt:32768:8:1$PYWiLx24GofvtEP3$dd8dca979d4fab833d2c3fed439ec78be0b917d5733a1dd23a6d08eb60ca2106c26a05bba7e08aa74a9ccb4a6458ff296e635988c99dee2ecb7e36b647296726', 'owner', 1, 1, '2026-11-26 05:12:19'),
  (2, 'factoryadmin@tracebite.com', 'Factory Admin', 'scrypt:32768:8:1$8ssMrkM9tiKTtEEC$644b97d084b9f20dbe2c7b037749d9d3bf8e211ca01a78574ca5b1d6a4a4c8c9a35a48cf6f621a95dff1f8a6b4e996491f3b7a2cdae53f1a8bf06ecc7bcedaea', 'factory_admin', 1, 1, '2026-11-26 05:12:19'),
  (3, 'productionsupervisor@tracebite.com', 'Production Supervisor', 'scrypt:32768:8:1$jvy9UKEEYHIyBjp2$e7d6507b2526acd42b493f3f56cb7b5c447ecb55baef82ec948041de00b753c261966e18fa19f86d43f8c16a21f82249e26a68caca69e40c6c23df4721eb83d9', 'production_supervisor', 1, 1, '2026-11-26 05:12:19'),
  (4, 'accountant@tracebite.com', 'Accountant / Auditor', 'scrypt:32768:8:1$Z5lK7n7kfZtMco06$2b2af4cfe5563f9cff0910809b55e98ffd85f2ad2462afb5a94787c1e6a55a7bdb8959416dce618ac9fb840f3510b05e1f1af31d586c60fab409e4211434b0c3', 'accountant', 1, 1, '2026-11-26 05:12:19'),
  (5, 'salesman@tracebite.com', 'Salesman', 'scrypt:32768:8:1$7GSg9iS5B6LcLvFr$4d71edce675abbe983bb12c5bc9f1e4f5adba7bd3a07dce12155a1c1552b209d3d142e349dae48de84b3098ff7dd95643042131201871e302e2bfba31c572d53', 'salesman', 1, 1, '2026-11-27 07:43:00');
SELECT setval(pg_get_serial_sequence('users', 'user_id'), COALESCE((SELECT MAX(user_id) FROM users), 1), (SELECT COUNT(*) > 0 FROM users));

-- Table: customers (7 rows)
INSERT INTO customers (customer_id, customer_name, contact_number, email, address, registration_date, is_demo) VALUES
  (1, 'Fresh Mart Supermarkets', '9876500001', 'procurement@freshmart.example', '12 Market Road, Pune, Maharashtra', '2026-08-15', 1),
  (2, 'Sweet Corner Bakery', '9876500002', 'orders@sweetcorner.example', '48 Baker Street, Mumbai, Maharashtra', '2026-08-20', 1),
  (3, 'Hotel Greenleaf', '9876500003', 'kitchen@greenleaf.example', '7 Lake View Avenue, Nashik, Maharashtra', '2026-09-01', 1),
  (4, 'Campus Canteen Services', '9876500004', 'supply@campuscanteen.example', 'University Campus, Pune, Maharashtra', '2026-09-10', 1),
  (5, 'Daily Basket Retail', '9876500005', 'buying@dailybasket.example', '23 High Street, Thane, Maharashtra', '2026-10-05', 1),
  (6, 'Retailer A', '9856234759', 'retailer@gmail.com', '-', '2026-11-27', 0),
  (7, 'Distributor B', '6543874398', 'distributor@gmail.com', NULL, '2026-11-27', 0);
SELECT setval(pg_get_serial_sequence('customers', 'customer_id'), COALESCE((SELECT MAX(customer_id) FROM customers), 1), (SELECT COUNT(*) > 0 FROM customers));

-- Table: suppliers (5 rows)
INSERT INTO suppliers (supplier_id, supplier_name, contact_number, email, address, supplied_material_details, is_demo) VALUES
  (1, 'Sunrise Agro Traders', '9811100001', 'sales@sunriseagro.example', 'APMC Market, Pune', 'Wheat flour, sugar, rolled oats', 1),
  (2, 'Green Valley Dairy', '9811100002', 'supply@greenvalley.example', 'Dairy Estate, Satara', 'Salted butter', 1),
  (3, 'Cocoa Craft Ingredients', '9811100003', 'orders@cocoacraft.example', 'Industrial Area, Mumbai', 'Cocoa powder, vanilla essence, baking powder', 1),
  (4, 'PackWell Packaging', '9811100004', 'info@packwell.example', 'MIDC, Pune', 'Packaging film rolls, cardboard boxes', 1),
  (5, 'Golden Oils & Spices', '9811100005', 'sales@goldenoils.example', 'Spice Market, Pune', 'Sunflower oil, chilli powder, salt', 1);
SELECT setval(pg_get_serial_sequence('suppliers', 'supplier_id'), COALESCE((SELECT MAX(supplier_id) FROM suppliers), 1), (SELECT COUNT(*) > 0 FROM suppliers));

-- Table: raw_materials (16 rows)
INSERT INTO raw_materials (material_id, material_name, category, quantity, unit, min_stock_level, supplier_id, unit_cost, expiry_date, is_demo) VALUES
  (1, 'Wheat Flour', 'Dry Ingredient', 924.0, 'kg', 100.0, 1, 45.0, '2027-03-31', 1),
  (2, 'Sugar', 'Dry Ingredient', 430.0, 'kg', 80.0, 1, 46.0, NULL, 1),
  (3, 'Salted Butter', 'Dairy', 91.0, 'kg', 40.0, 2, 520.0, '2027-01-15', 1),
  (4, 'Cocoa Powder', 'Flavouring', 8.0, 'kg', 15.0, 3, 480.0, '2027-08-31', 1),
  (5, 'Rolled Oats', 'Dry Ingredient', 95.0, 'kg', 30.0, 1, 95.0, '2027-02-28', 1),
  (6, 'Baking Powder', 'Additive', 17.4, 'kg', 5.0, 3, 140.0, '2027-09-30', 1),
  (7, 'Vanilla Essence', 'Flavouring', 9.1, 'litre', 2.0, 3, 1800.0, '2027-06-30', 1),
  (8, 'Packaging Film', 'Packaging', 5.0, 'roll', 10.0, 4, 650.0, NULL, 1),
  (9, 'Cardboard Box', 'Packaging', 2855.0, 'pcs', 500.0, 4, 12.0, NULL, 1),
  (10, 'Rice Flour', 'Dry Ingredient', 315.0, 'kg', 100.0, 1, 52.0, '2027-04-30', 1),
  (11, 'Urad Dal Flour', 'Dry Ingredient', 48.0, 'kg', 30.0, 1, 110.0, '2027-03-15', 1),
  (12, 'Gram Flour (Besan)', 'Dry Ingredient', 260.0, 'kg', 80.0, 1, 78.0, '2027-02-28', 1),
  (13, 'Peanuts', 'Dry Ingredient', 102.0, 'kg', 40.0, 1, 130.0, '2027-01-31', 1),
  (14, 'Sunflower Oil', 'Oil', 374.0, 'litre', 100.0, 5, 135.0, '2027-05-31', 1),
  (15, 'Chilli Powder', 'Spice', 32.6, 'kg', 10.0, 5, 320.0, '2027-06-30', 1),
  (16, 'Salt', 'Additive', 56.5, 'kg', 20.0, 5, 18.0, NULL, 1);
SELECT setval(pg_get_serial_sequence('raw_materials', 'material_id'), COALESCE((SELECT MAX(material_id) FROM raw_materials), 1), (SELECT COUNT(*) > 0 FROM raw_materials));

-- Table: customer_orders (11 rows)
INSERT INTO customer_orders (order_id, order_number, customer_id, order_date, required_delivery_date, status, total_amount, notes, created_by, created_at, updated_at, is_demo) VALUES
  (1, 'ORD-2026-0001', 1, '2026-10-02', '2026-10-20', 'Delivered', 40800.0, 'Demo order - full workflow completed', 5, '2026-11-26 05:12:19', '2026-11-26 05:12:19', 1),
  (2, 'ORD-2026-0002', 2, '2026-10-10', '2026-11-05', 'Dispatched', 44000.0, 'Demo order - split into two dispatches', 5, '2026-11-26 05:12:19', '2026-11-26 05:12:19', 1),
  (3, 'ORD-2026-0003', 3, '2026-11-10', '2026-11-30', 'In Production', 25500.0, 'Demo order - batch currently in progress', 5, '2026-11-26 05:12:19', '2026-11-26 05:12:19', 1),
  (4, 'ORD-2026-0004', 1, '2026-11-15', '2026-12-10', 'Confirmed', 22000.0, 'Demo order - batch planned', 5, '2026-11-26 05:12:19', '2026-11-26 05:12:19', 1),
  (5, 'ORD-2026-0005', 4, '2026-11-05', '2026-11-25', 'In Production', 15000.0, 'Demo order - first batch failed QC, rework needed', 2, '2026-11-26 05:12:19', '2026-11-26 05:12:19', 1),
  (6, 'ORD-2026-0006', 5, '2026-11-18', '2026-12-15', 'Pending', 18750.0, 'Demo order - waiting for confirmation', 5, '2026-11-26 05:12:19', '2026-11-26 05:12:19', 1),
  (7, 'ORD-2026-0007', 2, '2026-10-25', '2026-11-15', 'Cancelled', 6000.0, 'Demo order - cancelled by customer', 2, '2026-11-26 05:12:19', '2026-11-26 05:12:19', 1),
  (8, 'ORD-2026-0008', 2, '2026-11-14', '2026-11-26', 'Dispatched', 20300.0, 'Demo order - murukku batch completed and approved', 5, '2026-11-27 12:11:22', '2026-11-27 18:40:36', 1),
  (9, 'ORD-2026-0009', 1, '2026-11-17', '2026-11-30', 'In Production', 26000.0, 'Demo order - mixture batch in progress', 5, '2026-11-27 12:11:22', '2026-11-27 12:11:22', 1),
  (10, 'ORD-2026-0010', 3, '2026-11-19', '2026-12-12', 'Confirmed', 14000.0, 'Demo order - murukku batch planned', 2, '2026-11-27 12:11:22', '2026-11-27 12:11:22', 1),
  (11, 'ORD-2026-0011', 6, '2026-11-27', '2026-12-12', 'Pending', 7500.0, NULL, 5, '2026-11-27 13:07:04', '2026-11-27 18:37:04', 0);
SELECT setval(pg_get_serial_sequence('customer_orders', 'order_id'), COALESCE((SELECT MAX(order_id) FROM customer_orders), 1), (SELECT COUNT(*) > 0 FROM customer_orders));

-- Table: order_items (12 rows)
INSERT INTO order_items (item_id, order_id, product_name, quantity, unit, unit_price, line_total) VALUES
  (1, 1, 'Butter Cookies 200g', 480.0, 'packs', 85.0, 40800.0),
  (2, 2, 'Choco Oat Cookies 250g', 400.0, 'packs', 110.0, 44000.0),
  (3, 3, 'Butter Cookies 200g', 300.0, 'packs', 85.0, 25500.0),
  (4, 4, 'Choco Oat Cookies 250g', 200.0, 'packs', 110.0, 22000.0),
  (5, 5, 'Oat Crunch Bars 150g', 250.0, 'packs', 60.0, 15000.0),
  (6, 6, 'Butter Cookies 200g', 150.0, 'packs', 85.0, 12750.0),
  (7, 6, 'Oat Crunch Bars 150g', 100.0, 'packs', 60.0, 6000.0),
  (8, 7, 'Oat Crunch Bars 150g', 100.0, 'packs', 60.0, 6000.0),
  (9, 8, 'Murukku 200g', 290.0, 'packs', 70.0, 20300.0),
  (10, 9, 'Mixture 250g', 400.0, 'packs', 65.0, 26000.0),
  (11, 10, 'Murukku 200g', 200.0, 'packs', 70.0, 14000.0),
  (12, 11, 'Murukku 200g', 150.0, 'packs', 50.0, 7500.0);
SELECT setval(pg_get_serial_sequence('order_items', 'item_id'), COALESCE((SELECT MAX(item_id) FROM order_items), 1), (SELECT COUNT(*) > 0 FROM order_items));

-- Table: production_batches (12 rows)
INSERT INTO production_batches (batch_id, batch_code, order_id, order_item_id, product_name, planned_quantity, actual_quantity, start_date, completion_date, status, quality_status, notes, created_by, created_at, is_demo, wastage_quantity) VALUES
  (1, 'BATCH-2026-001', 1, 1, 'Butter Cookies 200g', 500.0, 490.0, '2026-10-05', '2026-10-08', 'Completed', 'Approved', 'Demo batch - extra 10 packs kept as stock', 3, '2026-11-26 05:12:19', 1, 0.0),
  (2, 'BATCH-2026-002', 2, 2, 'Choco Oat Cookies 250g', 400.0, 400.0, '2026-10-12', '2026-10-15', 'Completed', 'Approved', 'Demo batch - seal issue fixed and re-tested', 3, '2026-11-26 05:12:19', 1, 0.0),
  (3, 'BATCH-2026-003', 3, 3, 'Butter Cookies 200g', 300.0, 0.0, '2026-11-12', NULL, 'In Progress', 'Pending', 'Demo batch - production under way', 3, '2026-11-26 05:12:19', 1, 0.0),
  (4, 'BATCH-2026-004', 4, 4, 'Choco Oat Cookies 250g', 200.0, 0.0, NULL, NULL, 'Planned', 'Pending', 'Demo batch - waiting for start date', 3, '2026-11-26 05:12:19', 1, 0.0),
  (5, 'BATCH-2026-005', 5, 5, 'Oat Crunch Bars 150g', 250.0, 240.0, '2026-11-08', '2026-11-09', 'Rejected', 'Rejected', 'Demo batch - moisture too high, rework required', 3, '2026-11-26 05:12:19', 1, 0.0),
  (6, 'BATCH-2026-006', 8, 9, 'Murukku 200g', 300.0, 296.0, '2026-11-16', '2026-11-18', 'Completed', 'Approved', 'Demo batch - rice and urad dal murukku, all checks passed', 3, '2026-11-27 12:11:22', 1, 4.0),
  (7, 'BATCH-2026-007', 9, 10, 'Mixture 250g', 400.0, 0.0, '2026-11-19', NULL, 'In Progress', 'Pending', 'Demo batch - mixture frying in progress', 3, '2026-11-27 12:11:22', 1, 0.0),
  (8, 'BATCH-2026-008', 10, 11, 'Murukku 200g', 200.0, 0.0, NULL, NULL, 'Planned', 'Pending', 'Demo batch - waiting for start date', 3, '2026-11-27 12:11:22', 1, 0.0),
  (9, 'BATCH-2026-009', 8, 9, 'Murukku 200g', 190.0, 0.0, NULL, NULL, 'Planned', 'Pending', NULL, 3, '2026-11-27 12:14:51', 0, 0.0),
  (10, 'BATCH-2026-010', 5, 5, 'Oat Crunch Bars 150g', 90.0, 0.0, '2026-11-27', NULL, 'In Progress', 'Pending', NULL, 3, '2026-11-27 12:15:41', 0, 0.0),
  (11, 'BATCH-2026-011', 8, 9, 'Murukku 200g', 190.0, 0.0, '2026-11-26', NULL, 'In Progress', 'Pending', NULL, 3, '2026-11-27 12:57:59', 0, 0.0),
  (12, 'BATCH-2026-012', 8, 9, 'Murukku 200g', 200.0, 0.0, '2026-11-27', NULL, 'In Progress', 'Pending', NULL, 3, '2026-11-27 13:04:22', 0, 0.0);
SELECT setval(pg_get_serial_sequence('production_batches', 'batch_id'), COALESCE((SELECT MAX(batch_id) FROM production_batches), 1), (SELECT COUNT(*) > 0 FROM production_batches));

-- Table: batch_materials (49 rows)
INSERT INTO batch_materials (batch_material_id, batch_id, material_id, quantity_used, recorded_at) VALUES
  (1, 1, 1, 60.0, '2026-10-05 09:00:00'),
  (2, 1, 2, 25.0, '2026-10-05 09:00:00'),
  (3, 1, 3, 40.0, '2026-10-05 09:00:00'),
  (4, 1, 6, 1.0, '2026-10-05 09:00:00'),
  (5, 1, 7, 0.5, '2026-10-05 09:00:00'),
  (6, 1, 8, 4.0, '2026-10-05 09:00:00'),
  (7, 1, 9, 50.0, '2026-10-05 09:00:00'),
  (8, 2, 1, 40.0, '2026-10-12 09:00:00'),
  (9, 2, 2, 20.0, '2026-10-12 09:00:00'),
  (10, 2, 3, 30.0, '2026-10-12 09:00:00'),
  (11, 2, 4, 12.0, '2026-10-12 09:00:00'),
  (12, 2, 5, 30.0, '2026-10-12 09:00:00'),
  (13, 2, 6, 1.0, '2026-10-12 09:00:00'),
  (14, 2, 7, 0.4, '2026-10-12 09:00:00'),
  (15, 2, 8, 3.0, '2026-10-12 09:00:00'),
  (16, 2, 9, 40.0, '2026-10-12 09:00:00'),
  (17, 5, 1, 20.0, '2026-11-08 09:00:00'),
  (18, 5, 2, 10.0, '2026-11-08 09:00:00'),
  (19, 5, 3, 15.0, '2026-11-08 09:00:00'),
  (20, 5, 5, 25.0, '2026-11-08 09:00:00'),
  (21, 5, 8, 2.0, '2026-11-08 09:00:00'),
  (22, 5, 9, 25.0, '2026-11-08 09:00:00'),
  (23, 3, 1, 36.0, '2026-11-12 09:00:00'),
  (24, 3, 2, 15.0, '2026-11-12 09:00:00'),
  (25, 3, 3, 24.0, '2026-11-12 09:00:00'),
  (26, 3, 6, 0.6, '2026-11-12 09:00:00'),
  (27, 3, 9, 30.0, '2026-11-12 09:00:00'),
  (55, 6, 10, 45.0, '2026-11-16 09:00:00'),
  (56, 6, 11, 12.0, '2026-11-16 09:00:00'),
  (57, 6, 14, 60.0, '2026-11-16 09:00:00'),
  (58, 6, 15, 3.0, '2026-11-16 09:00:00'),
  (59, 6, 16, 2.0, '2026-11-16 09:00:00'),
  (60, 6, 8, 3.0, '2026-11-16 09:00:00'),
  (61, 6, 9, 30.0, '2026-11-16 09:00:00'),
  (62, 7, 12, 40.0, '2026-11-19 09:00:00'),
  (63, 7, 13, 18.0, '2026-11-19 09:00:00'),
  (64, 7, 14, 45.0, '2026-11-19 09:00:00'),
  (65, 7, 15, 2.0, '2026-11-19 09:00:00'),
  (66, 7, 16, 1.5, '2026-11-19 09:00:00'),
  (67, 7, 8, 4.0, '2026-11-19 09:00:00'),
  (68, 7, 9, 40.0, '2026-11-19 09:00:00'),
  (69, 11, 16, 10.0, '2026-11-27 18:29:28'),
  (70, 11, 10, 40.0, '2026-11-27 18:29:28'),
  (71, 11, 14, 10.5, '2026-11-27 18:29:28'),
  (72, 11, 15, 1.2, '2026-11-27 18:29:28'),
  (73, 12, 16, 10.0, '2026-11-27 18:35:29'),
  (74, 12, 1, 40.0, '2026-11-27 18:35:29'),
  (75, 12, 14, 10.5, '2026-11-27 18:35:29'),
  (76, 12, 15, 1.2, '2026-11-27 18:35:29');
SELECT setval(pg_get_serial_sequence('batch_materials', 'batch_material_id'), COALESCE((SELECT MAX(batch_material_id) FROM batch_materials), 1), (SELECT COUNT(*) > 0 FROM batch_materials));

-- Table: material_transactions (104 rows)
INSERT INTO material_transactions (transaction_id, material_id, transaction_type, quantity_change, balance_after, transaction_date, supplier_id, batch_id, reference_note, performed_by) VALUES
  (1, 1, 'RECEIPT', 1000.0, 1000.0, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - wheat flour', 2),
  (2, 2, 'RECEIPT', 500.0, 500.0, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - sugar', 2),
  (3, 3, 'RECEIPT', 200.0, 200.0, '2026-09-20 10:00:00', 2, NULL, 'Demo opening stock - butter', 2),
  (4, 4, 'RECEIPT', 20.0, 20.0, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - cocoa', 2),
  (5, 5, 'RECEIPT', 150.0, 150.0, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - oats', 2),
  (6, 6, 'RECEIPT', 20.0, 20.0, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - baking powder', 2),
  (7, 7, 'RECEIPT', 10.0, 10.0, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - vanilla', 2),
  (8, 8, 'RECEIPT', 14.0, 14.0, '2026-09-20 10:00:00', 4, NULL, 'Demo opening stock - packaging film', 2),
  (9, 9, 'RECEIPT', 3000.0, 3000.0, '2026-09-20 10:00:00', 4, NULL, 'Demo opening stock - cardboard boxes', 2),
  (10, 1, 'CONSUMPTION', -60.0, 940.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (11, 2, 'CONSUMPTION', -25.0, 475.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (12, 3, 'CONSUMPTION', -40.0, 160.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (13, 6, 'CONSUMPTION', -1.0, 19.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (14, 7, 'CONSUMPTION', -0.5, 9.5, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (15, 8, 'CONSUMPTION', -4.0, 10.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (16, 9, 'CONSUMPTION', -50.0, 2950.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (17, 1, 'CONSUMPTION', -40.0, 900.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (18, 2, 'CONSUMPTION', -20.0, 455.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (19, 3, 'CONSUMPTION', -30.0, 130.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (20, 4, 'CONSUMPTION', -12.0, 8.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (21, 5, 'CONSUMPTION', -30.0, 120.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (22, 6, 'CONSUMPTION', -1.0, 18.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (23, 7, 'CONSUMPTION', -0.4, 9.1, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (24, 8, 'CONSUMPTION', -3.0, 7.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (25, 9, 'CONSUMPTION', -40.0, 2910.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (26, 1, 'CONSUMPTION', -20.0, 880.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (27, 2, 'CONSUMPTION', -10.0, 445.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (28, 3, 'CONSUMPTION', -15.0, 115.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (29, 5, 'CONSUMPTION', -25.0, 95.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (30, 8, 'CONSUMPTION', -2.0, 5.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (31, 9, 'CONSUMPTION', -25.0, 2885.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (32, 1, 'CONSUMPTION', -36.0, 844.0, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (33, 2, 'CONSUMPTION', -15.0, 430.0, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (34, 3, 'CONSUMPTION', -24.0, 91.0, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (35, 6, 'CONSUMPTION', -0.6, 17.4, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (36, 9, 'CONSUMPTION', -30.0, 2855.0, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (37, 1, 'RECEIPT', 1000.0, 1000.0, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - wheat flour', 2),
  (38, 2, 'RECEIPT', 500.0, 500.0, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - sugar', 2),
  (39, 3, 'RECEIPT', 200.0, 200.0, '2026-09-20 10:00:00', 2, NULL, 'Demo opening stock - butter', 2),
  (40, 4, 'RECEIPT', 20.0, 20.0, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - cocoa', 2),
  (41, 5, 'RECEIPT', 150.0, 150.0, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - oats', 2),
  (42, 6, 'RECEIPT', 20.0, 20.0, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - baking powder', 2),
  (43, 7, 'RECEIPT', 10.0, 10.0, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - vanilla', 2),
  (44, 8, 'RECEIPT', 14.0, 14.0, '2026-09-20 10:00:00', 4, NULL, 'Demo opening stock - packaging film', 2),
  (45, 9, 'RECEIPT', 3000.0, 3000.0, '2026-09-20 10:00:00', 4, NULL, 'Demo opening stock - cardboard boxes', 2),
  (46, 1, 'CONSUMPTION', -60.0, 940.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (47, 2, 'CONSUMPTION', -25.0, 475.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (48, 3, 'CONSUMPTION', -40.0, 160.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (49, 6, 'CONSUMPTION', -1.0, 19.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (50, 7, 'CONSUMPTION', -0.5, 9.5, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (51, 8, 'CONSUMPTION', -4.0, 10.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (52, 9, 'CONSUMPTION', -50.0, 2950.0, '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
  (53, 1, 'CONSUMPTION', -40.0, 900.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (54, 2, 'CONSUMPTION', -20.0, 455.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (55, 3, 'CONSUMPTION', -30.0, 130.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (56, 4, 'CONSUMPTION', -12.0, 8.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (57, 5, 'CONSUMPTION', -30.0, 120.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (58, 6, 'CONSUMPTION', -1.0, 18.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (59, 7, 'CONSUMPTION', -0.4, 9.1, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (60, 8, 'CONSUMPTION', -3.0, 7.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (61, 9, 'CONSUMPTION', -40.0, 2910.0, '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
  (62, 1, 'CONSUMPTION', -20.0, 880.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (63, 2, 'CONSUMPTION', -10.0, 445.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (64, 3, 'CONSUMPTION', -15.0, 115.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (65, 5, 'CONSUMPTION', -25.0, 95.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (66, 8, 'CONSUMPTION', -2.0, 5.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (67, 9, 'CONSUMPTION', -25.0, 2885.0, '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
  (68, 10, 'RECEIPT', 400.0, 400.0, '2026-11-10 10:00:00', 1, NULL, 'Demo stock - rice flour', 2),
  (69, 11, 'RECEIPT', 60.0, 60.0, '2026-11-10 10:00:00', 1, NULL, 'Demo stock - urad dal flour', 2),
  (70, 12, 'RECEIPT', 300.0, 300.0, '2026-11-10 10:00:00', 1, NULL, 'Demo stock - gram flour (besan)', 2),
  (71, 13, 'RECEIPT', 120.0, 120.0, '2026-11-10 10:00:00', 1, NULL, 'Demo stock - peanuts', 2),
  (72, 14, 'RECEIPT', 500.0, 500.0, '2026-11-10 10:00:00', 5, NULL, 'Demo stock - sunflower oil', 2),
  (73, 15, 'RECEIPT', 40.0, 40.0, '2026-11-10 10:00:00', 5, NULL, 'Demo stock - chilli powder', 2),
  (74, 16, 'RECEIPT', 80.0, 80.0, '2026-11-10 10:00:00', 5, NULL, 'Demo stock - salt', 2),
  (75, 8, 'RECEIPT', 10.0, 15.0, '2026-11-14 10:00:00', 4, NULL, 'Packaging film top-up', 2),
  (76, 1, 'CONSUMPTION', -36.0, 844.0, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (77, 2, 'CONSUMPTION', -15.0, 430.0, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (78, 3, 'CONSUMPTION', -24.0, 91.0, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (79, 6, 'CONSUMPTION', -0.6, 17.4, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (80, 9, 'CONSUMPTION', -30.0, 2855.0, '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
  (81, 10, 'CONSUMPTION', -45.0, 355.0, '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
  (82, 11, 'CONSUMPTION', -12.0, 48.0, '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
  (83, 14, 'CONSUMPTION', -60.0, 440.0, '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
  (84, 15, 'CONSUMPTION', -3.0, 37.0, '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
  (85, 16, 'CONSUMPTION', -2.0, 78.0, '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
  (86, 8, 'CONSUMPTION', -3.0, 12.0, '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
  (87, 9, 'CONSUMPTION', -30.0, 2825.0, '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
  (88, 12, 'CONSUMPTION', -40.0, 260.0, '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
  (89, 13, 'CONSUMPTION', -18.0, 102.0, '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
  (90, 14, 'CONSUMPTION', -45.0, 395.0, '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
  (91, 15, 'CONSUMPTION', -2.0, 35.0, '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
  (92, 16, 'CONSUMPTION', -1.5, 76.5, '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
  (93, 8, 'CONSUMPTION', -4.0, 8.0, '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
  (94, 9, 'CONSUMPTION', -40.0, 2785.0, '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
  (95, 1, 'RECEIPT', 60.0, 904.0, '2026-11-27 18:27:09', 1, NULL, 'po-101', 3),
  (96, 16, 'CONSUMPTION', -10.0, 66.5, '2026-11-27 18:29:28', NULL, 11, 'Used in BATCH-2026-011', 3),
  (97, 10, 'CONSUMPTION', -40.0, 315.0, '2026-11-27 18:29:28', NULL, 11, 'Used in BATCH-2026-011', 3),
  (98, 14, 'CONSUMPTION', -10.5, 384.5, '2026-11-27 18:29:28', NULL, 11, 'Used in BATCH-2026-011', 3),
  (99, 15, 'CONSUMPTION', -1.2, 33.8, '2026-11-27 18:29:28', NULL, 11, 'Used in BATCH-2026-011', 3),
  (100, 1, 'RECEIPT', 60.0, 964.0, '2026-11-27 18:33:44', 1, NULL, 'po-101', 3),
  (101, 16, 'CONSUMPTION', -10.0, 56.5, '2026-11-27 18:35:29', NULL, 12, 'Used in BATCH-2026-012', 3),
  (102, 1, 'CONSUMPTION', -40.0, 924.0, '2026-11-27 18:35:29', NULL, 12, 'Used in BATCH-2026-012', 3),
  (103, 14, 'CONSUMPTION', -10.5, 374.0, '2026-11-27 18:35:29', NULL, 12, 'Used in BATCH-2026-012', 3),
  (104, 15, 'CONSUMPTION', -1.2, 32.6, '2026-11-27 18:35:29', NULL, 12, 'Used in BATCH-2026-012', 3);
SELECT setval(pg_get_serial_sequence('material_transactions', 'transaction_id'), COALESCE((SELECT MAX(transaction_id) FROM material_transactions), 1), (SELECT COUNT(*) > 0 FROM material_transactions));

-- Table: quality_checks (28 rows)
INSERT INTO quality_checks (inspection_id, batch_id, inspection_date, inspector_id, quality_parameter, expected_value, observed_value, result, is_required, remarks, corrective_action) VALUES
  (1, 1, '2026-10-08', 4, 'Moisture content', '<= 5 %', '3.8 %', 'Pass', 1, 'Within limit', NULL),
  (2, 1, '2026-10-08', 4, 'Net weight', '200 g +/- 3 g', '201 g', 'Pass', 1, 'Sample of 10 packs', NULL),
  (3, 1, '2026-10-08', 4, 'Colour and texture', 'Golden brown, crisp', 'Golden brown, crisp', 'Pass', 1, NULL, NULL),
  (4, 1, '2026-10-08', 4, 'Metal detector', 'No metal detected', 'No metal detected', 'Pass', 1, 'Line scan', NULL),
  (5, 2, '2026-10-15', 4, 'Moisture content', '<= 5 %', '4.1 %', 'Pass', 1, NULL, NULL),
  (6, 2, '2026-10-15', 4, 'Net weight', '250 g +/- 3 g', '251 g', 'Pass', 1, NULL, NULL),
  (7, 2, '2026-10-15', 4, 'Pack seal integrity', 'Fully sealed, no leak', 'Leak on 3 of 20 packs', 'Fail', 1, 'Sealing jaw temperature too low', 'Raised sealing temperature and re-sealed affected packs'),
  (8, 2, '2026-10-15', 4, 'Pack seal integrity', 'Fully sealed, no leak', 'All 20 packs sealed', 'Pass', 1, 'Re-test after corrective action', NULL),
  (9, 5, '2026-11-09', 4, 'Moisture content', '<= 5 %', '7.2 %', 'Fail', 1, 'Under-baked', 'Batch rejected; rework by re-baking planned'),
  (10, 5, '2026-11-09', 4, 'Net weight', '150 g +/- 3 g', '149 g', 'Pass', 1, NULL, NULL),
  (11, 3, '2026-11-12', 4, 'Dough temperature', '22 - 26 C', '24 C', 'Pass', 0, 'In-process check (optional)', NULL),
  (12, 1, '2026-10-08', 3, 'Moisture content', '<= 5 %', '3.8 %', 'Pass', 1, 'Within limit', NULL),
  (13, 1, '2026-10-08', 3, 'Net weight', '200 g +/- 3 g', '201 g', 'Pass', 1, 'Sample of 10 packs', NULL),
  (14, 1, '2026-10-08', 3, 'Colour and texture', 'Golden brown, crisp', 'Golden brown, crisp', 'Pass', 1, NULL, NULL),
  (15, 1, '2026-10-08', 3, 'Metal detector', 'No metal detected', 'No metal detected', 'Pass', 1, 'Line scan', NULL),
  (16, 2, '2026-10-15', 3, 'Moisture content', '<= 5 %', '4.1 %', 'Pass', 1, NULL, NULL),
  (17, 2, '2026-10-15', 3, 'Net weight', '250 g +/- 3 g', '251 g', 'Pass', 1, NULL, NULL),
  (18, 2, '2026-10-15', 3, 'Pack seal integrity', 'Fully sealed, no leak', 'Leak on 3 of 20 packs', 'Fail', 1, 'Sealing jaw temperature too low', 'Raised sealing temperature and re-sealed affected packs'),
  (19, 2, '2026-10-15', 3, 'Pack seal integrity', 'Fully sealed, no leak', 'All 20 packs sealed', 'Pass', 1, 'Re-test after corrective action', NULL),
  (20, 5, '2026-11-09', 3, 'Moisture content', '<= 5 %', '7.2 %', 'Fail', 1, 'Under-baked', 'Batch rejected; rework by re-baking planned'),
  (21, 5, '2026-11-09', 3, 'Net weight', '150 g +/- 3 g', '149 g', 'Pass', 1, NULL, NULL),
  (22, 3, '2026-11-12', 3, 'Dough temperature', '22 - 26 C', '24 C', 'Pass', 0, 'In-process check (optional)', NULL),
  (23, 6, '2026-11-18', 3, 'Moisture content', '<= 4 %', '3.2 %', 'Pass', 1, 'Within limit', NULL),
  (24, 6, '2026-11-18', 3, 'Net weight', '200 g +/- 4 g', '199 g', 'Pass', 1, 'Sample of 10 packs', NULL),
  (25, 6, '2026-11-18', 3, 'Crispness (snap test)', 'Snaps cleanly', 'Snaps cleanly', 'Pass', 1, NULL, NULL),
  (26, 6, '2026-11-18', 3, 'Oil content', '<= 22 %', '19.5 %', 'Pass', 1, 'Fried at 175 C', NULL),
  (27, 6, '2026-11-18', 3, 'Metal detector', 'No metal detected', 'No metal detected', 'Pass', 1, 'Line scan', NULL),
  (28, 7, '2026-11-19', 3, 'Frying oil temperature', '170 - 180 C', '175 C', 'Pass', 0, 'In-process check (optional)', NULL);
SELECT setval(pg_get_serial_sequence('quality_checks', 'inspection_id'), COALESCE((SELECT MAX(inspection_id) FROM quality_checks), 1), (SELECT COUNT(*) > 0 FROM quality_checks));

-- Table: invoices (3 rows)
INSERT INTO invoices (invoice_id, invoice_number, order_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, total_amount, status, created_by, created_at) VALUES
  (1, 'INV-2026-0001', 1, '2026-10-09', '2026-11-08', 40800.0, 5.0, 2040.0, 42840.0, 'Paid', 2, '2026-11-26 05:12:19'),
  (2, 'INV-2026-0002', 2, '2026-10-16', '2026-11-15', 44000.0, 5.0, 2200.0, 46200.0, 'Overdue', 2, '2026-11-26 05:12:19'),
  (3, 'INV-2026-0003', 8, '2026-11-27', '2027-01-09', 20300.0, 5.0, 1015.0, 21315.0, 'Unpaid', 2, '2026-11-27 13:08:37');
SELECT setval(pg_get_serial_sequence('invoices', 'invoice_id'), COALESCE((SELECT MAX(invoice_id) FROM invoices), 1), (SELECT COUNT(*) > 0 FROM invoices));

-- Table: invoice_items (5 rows)
INSERT INTO invoice_items (invoice_item_id, invoice_id, description, quantity, unit_price, line_total) VALUES
  (1, 1, 'Butter Cookies 200g', 480.0, 85.0, 40800.0),
  (2, 2, 'Choco Oat Cookies 250g', 400.0, 110.0, 44000.0),
  (3, 1, 'Butter Cookies 200g', 480.0, 85.0, 40800.0),
  (4, 2, 'Choco Oat Cookies 250g', 400.0, 110.0, 44000.0),
  (5, 3, 'Murukku 200g', 290.0, 70.0, 20300.0);
SELECT setval(pg_get_serial_sequence('invoice_items', 'invoice_item_id'), COALESCE((SELECT MAX(invoice_item_id) FROM invoice_items), 1), (SELECT COUNT(*) > 0 FROM invoice_items));

-- Table: dispatches (4 rows)
INSERT INTO dispatches (dispatch_id, dispatch_number, order_id, batch_id, quantity, dispatch_date, transporter, tracking_number, status, delivered_date, notes, created_by, created_at) VALUES
  (1, 'DSP-2026-0001', 1, 1, 480.0, '2026-10-10', 'SafeMove Logistics', 'SML-784512', 'Delivered', '2026-10-12', 'Demo - delivered on time', 3, '2026-11-26 05:12:19'),
  (2, 'DSP-2026-0002', 2, 2, 250.0, '2026-11-17', 'SafeMove Logistics', 'SML-791034', 'In Transit', NULL, 'Demo - first part of order', 3, '2026-11-26 05:12:19'),
  (3, 'DSP-2026-0003', 2, 2, 150.0, '2026-11-22', NULL, NULL, 'Ready', NULL, 'Demo - remaining quantity, awaiting pickup', 3, '2026-11-26 05:12:19'),
  (7, 'DSP-2026-0004', 8, 6, 290.0, '2026-11-27', 'indiantruck', '376h859', 'Dispatched', NULL, 'Demo - murukku ready for pickup', 3, '2026-11-27 12:11:22');
SELECT setval(pg_get_serial_sequence('dispatches', 'dispatch_id'), COALESCE((SELECT MAX(dispatch_id) FROM dispatches), 1), (SELECT COUNT(*) > 0 FROM dispatches));

-- Table: payments (7 rows)
INSERT INTO payments (payment_id, invoice_id, payment_date, amount, payment_method, reference_number, notes, recorded_by, created_at) VALUES
  (1, 1, '2026-10-12', 20000.0, 'Bank Transfer', 'NEFT-5521903', 'Demo - advance payment', 2, '2026-11-26 05:12:19'),
  (2, 1, '2026-10-25', 22840.0, 'UPI', 'UPI-9983120', 'Demo - final payment', 2, '2026-11-26 05:12:19'),
  (3, 2, '2026-10-20', 20000.0, 'Bank Transfer', 'NEFT-5530077', 'Demo - partial payment', 2, '2026-11-26 05:12:19'),
  (4, 1, '2026-10-12', 20000.0, 'Bank Transfer', 'NEFT-5521903', 'Demo - advance payment', 2, '2026-11-27 12:11:22'),
  (5, 1, '2026-10-25', 22840.0, 'UPI', 'UPI-9983120', 'Demo - final payment', 2, '2026-11-27 12:11:22'),
  (6, 2, '2026-10-20', 20000.0, 'Bank Transfer', 'NEFT-5530077', 'Demo - partial payment', 2, '2026-11-27 12:11:22'),
  (7, 2, '2026-11-27', 4000.0, 'UPI', 'upi-1001', NULL, 2, '2026-11-27 13:18:23');
SELECT setval(pg_get_serial_sequence('payments', 'payment_id'), COALESCE((SELECT MAX(payment_id) FROM payments), 1), (SELECT COUNT(*) > 0 FROM payments));

-- Table: alerts (11 rows)
INSERT INTO alerts (alert_id, alert_type, severity, message, related_table, related_id, is_read, created_at) VALUES
  (1, 'LOW_STOCK', 'Warning', 'Cocoa Powder is below minimum stock (8 kg left, minimum 15 kg).', 'raw_materials', 4, 0, '2026-10-12 09:05:00'),
  (2, 'LOW_STOCK', 'Critical', 'Packaging Film is below minimum stock (5 roll left, minimum 10 roll).', 'raw_materials', 8, 0, '2026-11-08 09:05:00'),
  (3, 'QUALITY_FAILURE', 'Critical', 'BATCH-2026-005 failed the moisture content check (7.2 % vs <= 5 %).', 'production_batches', 5, 0, '2026-11-09 16:00:00'),
  (4, 'OVERDUE_INVOICE', 'Warning', 'INV-2026-0002 is overdue. Outstanding balance: 26200.', 'invoices', 2, 0, '2026-11-16 08:00:00'),
  (5, 'DISPATCH', 'Info', 'DSP-2026-0003 (150 packs) is ready for pickup.', 'dispatches', 3, 0, '2026-11-21 08:00:00'),
  (6, 'LOW_STOCK', 'Warning', 'Cocoa Powder is below minimum stock (8 kg left, minimum 15 kg).', 'raw_materials', 4, 0, '2026-10-12 09:05:00'),
  (7, 'LOW_STOCK', 'Critical', 'Packaging Film is below minimum stock (8 roll left, minimum 10 roll).', 'raw_materials', 8, 0, '2026-11-19 09:05:00'),
  (8, 'QUALITY_FAILURE', 'Critical', 'BATCH-2026-005 failed the moisture content check (7.2 % vs <= 5 %).', 'production_batches', 5, 0, '2026-11-09 16:00:00'),
  (9, 'OVERDUE_INVOICE', 'Warning', 'INV-2026-0002 is overdue. Outstanding balance: 26200.', 'invoices', 2, 0, '2026-11-16 08:00:00'),
  (10, 'DISPATCH', 'Info', 'DSP-2026-0003 (150 packs) is ready for pickup.', 'dispatches', 3, 0, '2026-11-21 08:00:00'),
  (11, 'DISPATCH', 'Info', 'DSP-2026-0004 (290 packs of Murukku 200g) is ready for pickup.', 'dispatches', 4, 0, '2026-11-19 10:00:00');
SELECT setval(pg_get_serial_sequence('alerts', 'alert_id'), COALESCE((SELECT MAX(alert_id) FROM alerts), 1), (SELECT COUNT(*) > 0 FROM alerts));

-- Table: audit_logs (69 rows)
INSERT INTO audit_logs (log_id, log_time, user_id, actor, action, table_name, record_id, details) VALUES
  (1, '2026-09-20 10:00:00', 2, 'manager', 'CREATE', 'raw_materials', 1, 'Demo: opening stock loaded'),
  (2, '2026-10-02 11:15:00', 2, 'manager', 'CREATE', 'customer_orders', 1, 'Created ORD-2026-0001 for Fresh Mart Supermarkets'),
  (3, '2026-10-05 09:00:00', 3, 'operator', 'CREATE', 'production_batches', 1, 'Created BATCH-2026-001 for ORD-2026-0001'),
  (4, '2026-10-08 15:30:00', 4, 'inspector', 'CREATE', 'quality_checks', 1, 'Moisture content check passed for BATCH-2026-001'),
  (5, '2026-10-09 10:00:00', 2, 'manager', 'CREATE', 'invoices', 1, 'Generated INV-2026-0001'),
  (6, '2026-10-10 12:00:00', 3, 'operator', 'CREATE', 'dispatches', 1, 'Created DSP-2026-0001'),
  (7, '2026-10-12 14:00:00', 2, 'manager', 'CREATE', 'payments', 1, 'Payment 20000 recorded against INV-2026-0001'),
  (8, '2026-10-15 16:00:00', 4, 'inspector', 'UPDATE', 'quality_checks', 8, 'BATCH-2026-002 seal re-test passed after corrective action'),
  (9, '2026-11-09 16:00:00', 4, 'inspector', 'STATUS_CHANGE', 'production_batches', 5, 'BATCH-2026-005 rejected after failed moisture check'),
  (10, '2026-11-17 09:30:00', 3, 'operator', 'STATUS_CHANGE', 'dispatches', 2, 'DSP-2026-0002 marked In Transit'),
  (11, '2026-11-26 10:43:33', 1, 'admin', 'LOGIN', 'users', 1, 'admin logged in'),
  (12, '2026-11-27 14:20:24', 1, 'owner@tracebite.com', 'LOGIN', 'users', 1, 'owner@tracebite.com logged in'),
  (13, '2026-11-27 14:22:16', 5, 'salesman@tracebite.com', 'LOGIN', 'users', 5, 'salesman@tracebite.com logged in'),
  (14, '2026-11-27 16:26:23', 3, 'productionsupervisor@tracebite.com', 'LOGIN', 'users', 3, 'productionsupervisor@tracebite.com logged in'),
  (15, '2026-11-27 16:53:05', 3, 'productionsupervisor@tracebite.com', 'LOGIN', 'users', 3, 'productionsupervisor@tracebite.com logged in'),
  (16, '2026-11-27 17:00:08', 3, 'productionsupervisor@tracebite.com', 'LOGIN', 'users', 3, 'productionsupervisor@tracebite.com logged in'),
  (17, '2026-09-20 10:00:00', 2, 'factoryadmin@tracebite.com', 'CREATE', 'raw_materials', 1, 'Demo: opening stock loaded'),
  (18, '2026-10-02 11:15:00', 5, 'salesman@tracebite.com', 'CREATE', 'customer_orders', 1, 'Created ORD-2026-0001 for Fresh Mart Supermarkets'),
  (19, '2026-10-05 09:00:00', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'production_batches', 1, 'Created BATCH-2026-001 for ORD-2026-0001'),
  (20, '2026-10-08 15:30:00', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'quality_checks', 1, 'Moisture content check passed for BATCH-2026-001'),
  (21, '2026-10-09 10:00:00', 2, 'factoryadmin@tracebite.com', 'CREATE', 'invoices', 1, 'Generated INV-2026-0001'),
  (22, '2026-10-10 12:00:00', 2, 'factoryadmin@tracebite.com', 'CREATE', 'dispatches', 1, 'Created DSP-2026-0001'),
  (23, '2026-10-12 14:00:00', 2, 'factoryadmin@tracebite.com', 'CREATE', 'payments', 1, 'Payment 20000 recorded against INV-2026-0001'),
  (24, '2026-10-15 16:00:00', 3, 'productionsupervisor@tracebite.com', 'UPDATE', 'quality_checks', 8, 'BATCH-2026-002 seal re-test passed after corrective action'),
  (25, '2026-11-09 16:00:00', 3, 'productionsupervisor@tracebite.com', 'STATUS_CHANGE', 'production_batches', 5, 'BATCH-2026-005 rejected after failed moisture check'),
  (26, '2026-11-14 11:00:00', 5, 'salesman@tracebite.com', 'CREATE', 'customer_orders', 8, 'Created ORD-2026-0008 for Sweet Corner Bakery (Murukku 200g x 290)'),
  (27, '2026-11-16 09:00:00', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'production_batches', 6, 'Created BATCH-2026-006 for ORD-2026-0008 (Murukku 200g)'),
  (28, '2026-11-17 09:30:00', 2, 'factoryadmin@tracebite.com', 'STATUS_CHANGE', 'dispatches', 2, 'DSP-2026-0002 marked In Transit'),
  (29, '2026-11-18 16:00:00', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'quality_checks', 12, 'Moisture content check passed for BATCH-2026-006'),
  (30, '2026-11-18 17:00:00', 3, 'productionsupervisor@tracebite.com', 'STATUS_CHANGE', 'production_batches', 6, 'BATCH-2026-006 completed and quality-approved'),
  (31, '2026-11-19 09:00:00', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'production_batches', 7, 'Created BATCH-2026-007 for ORD-2026-0009 (Mixture 250g)'),
  (32, '2026-11-19 10:00:00', 2, 'factoryadmin@tracebite.com', 'CREATE', 'dispatches', 4, 'Created DSP-2026-0004 (Murukku 200g, 290 packs)'),
  (33, '2026-11-27 17:44:51', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'production_batches', 9, 'Created BATCH-2026-009 for ORD-2026-0008: Murukku 200g x 190'),
  (34, '2026-11-27 17:45:41', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'production_batches', 10, 'Created BATCH-2026-010 for ORD-2026-0005: Oat Crunch Bars 150g x 90'),
  (35, '2026-11-27 17:45:48', 3, 'productionsupervisor@tracebite.com', 'STATUS_CHANGE', 'production_batches', 10, 'BATCH-2026-010 changed from Planned to In Progress'),
  (36, '2026-11-27 17:46:15', 3, 'productionsupervisor@tracebite.com', 'UPDATE', 'production_batches', 10, 'Edited BATCH-2026-010: no field changed'),
  (37, '2026-11-27 17:51:23', 3, 'productionsupervisor@tracebite.com', 'UPDATE', 'production_batches', 10, 'Edited BATCH-2026-010: no field changed'),
  (38, '2026-11-27 17:53:34', 5, 'salesman@tracebite.com', 'LOGIN', 'users', 5, 'salesman@tracebite.com logged in'),
  (39, '2026-11-27 18:01:43', 2, 'factoryadmin@tracebite.com', 'LOGIN', 'users', 2, 'factoryadmin@tracebite.com logged in'),
  (40, '2026-11-27 18:04:05', 5, 'salesman@tracebite.com', 'LOGIN', 'users', 5, 'salesman@tracebite.com logged in'),
  (41, '2026-11-27 18:05:44', 2, 'factoryadmin@tracebite.com', 'LOGIN', 'users', 2, 'factoryadmin@tracebite.com logged in'),
  (42, '2026-11-27 18:07:12', 2, 'factoryadmin@tracebite.com', 'CREATE', 'customers', 6, 'Added customer Retailer A'),
  (43, '2026-11-27 18:10:11', 5, 'salesman@tracebite.com', 'LOGIN', 'users', 5, 'salesman@tracebite.com logged in'),
  (44, '2026-11-27 18:12:36', 2, 'factoryadmin@tracebite.com', 'LOGIN', 'users', 2, 'factoryadmin@tracebite.com logged in'),
  (45, '2026-11-27 18:13:39', 2, 'factoryadmin@tracebite.com', 'CREATE', 'customers', 7, 'Added customer Distributor B'),
  (46, '2026-11-27 18:25:05', 3, 'productionsupervisor@tracebite.com', 'LOGIN', 'users', 3, 'productionsupervisor@tracebite.com logged in'),
  (47, '2026-11-27 18:26:22', 3, 'productionsupervisor@tracebite.com', 'LOGIN', 'users', 3, 'productionsupervisor@tracebite.com logged in'),
  (48, '2026-11-27 18:27:09', 3, 'productionsupervisor@tracebite.com', 'UPDATE', 'raw_materials', 1, 'Received 60 kg of Wheat Flour (stock now 904)'),
  (49, '2026-11-27 18:27:59', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'production_batches', 11, 'Created BATCH-2026-011 for ORD-2026-0008: Murukku 200g x 190'),
  (50, '2026-11-27 18:29:28', 3, 'productionsupervisor@tracebite.com', 'UPDATE', 'batch_materials', 11, 'Materials for BATCH-2026-011 updated (4 change(s)); inventory adjusted by the difference only'),
  (51, '2026-11-27 18:29:36', 3, 'productionsupervisor@tracebite.com', 'STATUS_CHANGE', 'production_batches', 11, 'BATCH-2026-011 changed from Planned to In Progress'),
  (52, '2026-11-27 18:30:38', 5, 'salesman@tracebite.com', 'LOGIN', 'users', 5, 'salesman@tracebite.com logged in'),
  (53, '2026-11-27 18:33:00', 3, 'productionsupervisor@tracebite.com', 'LOGIN', 'users', 3, 'productionsupervisor@tracebite.com logged in'),
  (54, '2026-11-27 18:33:44', 3, 'productionsupervisor@tracebite.com', 'UPDATE', 'raw_materials', 1, 'Received 60 kg of Wheat Flour (stock now 964)'),
  (55, '2026-11-27 18:34:22', 3, 'productionsupervisor@tracebite.com', 'CREATE', 'production_batches', 12, 'Created BATCH-2026-012 for ORD-2026-0008: Murukku 200g x 200'),
  (56, '2026-11-27 18:35:29', 3, 'productionsupervisor@tracebite.com', 'UPDATE', 'batch_materials', 12, 'Materials for BATCH-2026-012 updated (4 change(s)); inventory adjusted by the difference only'),
  (57, '2026-11-27 18:35:35', 3, 'productionsupervisor@tracebite.com', 'STATUS_CHANGE', 'production_batches', 12, 'BATCH-2026-012 changed from Planned to In Progress'),
  (58, '2026-11-27 18:36:02', 5, 'salesman@tracebite.com', 'LOGIN', 'users', 5, 'salesman@tracebite.com logged in'),
  (59, '2026-11-27 18:37:04', 5, 'salesman@tracebite.com', 'CREATE', 'customer_orders', 11, 'Created ORD-2026-0011 with 1 product line(s), total 7,500.00'),
  (60, '2026-11-27 18:37:38', 2, 'factoryadmin@tracebite.com', 'LOGIN', 'users', 2, 'factoryadmin@tracebite.com logged in'),
  (61, '2026-11-27 18:38:37', 2, 'factoryadmin@tracebite.com', 'CREATE', 'invoices', 3, 'Generated INV-2026-0003 for ORD-2026-0008: subtotal 20,300.00 + tax 1,015.00 = 21,315.00'),
  (62, '2026-11-27 18:38:59', 2, 'factoryadmin@tracebite.com', 'UPDATE', 'invoices', 3, 'INV-2026-0003 due date changed from 2026-12-27 to 2027-01-09'),
  (63, '2026-11-27 18:40:36', 2, 'factoryadmin@tracebite.com', 'STATUS_CHANGE', 'customer_orders', 8, 'ORD-2026-0008 changed from Completed to Dispatched (automatic update from production / dispatch)'),
  (64, '2026-11-27 18:40:36', 2, 'factoryadmin@tracebite.com', 'STATUS_CHANGE', 'dispatches', 7, 'DSP-2026-0004 changed from Ready to Dispatched'),
  (65, '2026-11-27 18:42:08', 5, 'salesman@tracebite.com', 'LOGIN', 'users', 5, 'salesman@tracebite.com logged in'),
  (66, '2026-11-27 18:47:15', 2, 'factoryadmin@tracebite.com', 'LOGIN', 'users', 2, 'factoryadmin@tracebite.com logged in'),
  (67, '2026-11-27 18:48:23', 2, 'factoryadmin@tracebite.com', 'CREATE', 'payments', 7, 'Payment 4,000.00 (UPI) recorded against INV-2026-0002; balance 2,200.00, invoice Overdue'),
  (68, '2026-11-27 18:49:11', 1, 'owner@tracebite.com', 'LOGIN', 'users', 1, 'owner@tracebite.com logged in'),
  (69, '2026-11-27 18:50:44', 4, 'accountant@tracebite.com', 'LOGIN', 'users', 4, 'accountant@tracebite.com logged in');
SELECT setval(pg_get_serial_sequence('audit_logs', 'log_id'), COALESCE((SELECT MAX(log_id) FROM audit_logs), 1), (SELECT COUNT(*) > 0 FROM audit_logs));

COMMIT;
