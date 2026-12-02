-- =====================================================================
-- TraceBite - DEMONSTRATION DATA
-- File: database/seed.sql
-- All rows below are SAMPLE / DEMO data (is_demo = 1 where the table
-- has that column). Names, phone numbers and emails are fictional.
-- Loaded ONLY when the database is seeded for the first time.
--
-- Demo story (all records are linked, so traceability works):
--   ORD-0001 -> BATCH-001 -> materials -> QC pass -> INV-0001 -> DSP-0001 -> 2 payments  (Delivered, Paid)
--   ORD-0002 -> BATCH-002 -> materials -> QC fail+retest -> INV-0002 -> 2 dispatches -> 1 payment (Overdue)
--   ORD-0003 -> BATCH-003 (In Progress)
--   ORD-0004 -> BATCH-004 (Planned)
--   ORD-0005 -> BATCH-005 (Rejected: failed moisture check)
--   ORD-0006 Pending, ORD-0007 Cancelled
--   ORD-0008 -> BATCH-006 MURUKKU 200g  (Completed + quality approved, dispatch DSP-0004 ready)
--   ORD-0009 -> BATCH-007 MIXTURE 250g  (In Progress, materials issued)
--   ORD-0010 -> BATCH-008 MURUKKU 200g  (Planned)
--
-- Users: passwords are NOT stored here. The placeholder
-- '__SET_BY_APP__' is replaced by a hashed password by database/db.py.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- SETTINGS
-- ---------------------------------------------------------------------
INSERT INTO settings (setting_key, setting_value, description) VALUES
 ('company_name',     'TraceBite Demo Foods',  'Name shown on invoices and reports'),
 ('currency_symbol',  'Rs.',                   'Currency symbol shown next to amounts'),
 ('tax_name',         'GST',                   'Tax label shown on invoices'),
 ('tax_rate_percent', '5',                     'Default tax rate (%) used when generating invoices'),
 ('invoice_due_days', '30',                    'Days between invoice date and due date'),
 ('demo_data_loaded', '1',                     'Set to 1 when sample data was loaded');

-- ---------------------------------------------------------------------
-- USERS (passwords are hashed by db.py)
-- ---------------------------------------------------------------------
INSERT INTO users (user_id, username, full_name, password_hash, role, is_demo) VALUES
 (1, 'owner@tracebite.com',                'Owner',                 '__SET_BY_APP__', 'owner',                 1),
 (2, 'factoryadmin@tracebite.com',         'Factory Admin',         '__SET_BY_APP__', 'factory_admin',         1),
 (3, 'productionsupervisor@tracebite.com', 'Production Supervisor', '__SET_BY_APP__', 'production_supervisor', 1),
 (4, 'accountant@tracebite.com',           'Accountant / Auditor',  '__SET_BY_APP__', 'accountant',            1),
 (5, 'salesman@tracebite.com',             'Salesman',              '__SET_BY_APP__', 'salesman',              1);

-- ---------------------------------------------------------------------
-- CUSTOMERS
-- ---------------------------------------------------------------------
INSERT INTO customers (customer_id, customer_name, contact_number, email, address, registration_date, is_demo) VALUES
 (1, 'Fresh Mart Supermarkets',  '9876500001', 'procurement@freshmart.example', '12 Market Road, Pune, Maharashtra',      '2026-08-15', 1),
 (2, 'Sweet Corner Bakery',      '9876500002', 'orders@sweetcorner.example',    '48 Baker Street, Mumbai, Maharashtra',   '2026-08-20', 1),
 (3, 'Hotel Greenleaf',          '9876500003', 'kitchen@greenleaf.example',     '7 Lake View Avenue, Nashik, Maharashtra','2026-09-01', 1),
 (4, 'Campus Canteen Services',  '9876500004', 'supply@campuscanteen.example',  'University Campus, Pune, Maharashtra',   '2026-09-10', 1),
 (5, 'Daily Basket Retail',      '9876500005', 'buying@dailybasket.example',    '23 High Street, Thane, Maharashtra',     '2026-10-05', 1);

-- ---------------------------------------------------------------------
-- SUPPLIERS (supplier 5 supplies the oil and spices for Murukku / Mixture)
-- ---------------------------------------------------------------------
INSERT INTO suppliers (supplier_id, supplier_name, contact_number, email, address, supplied_material_details, is_demo) VALUES
 (1, 'Sunrise Agro Traders',      '9811100001', 'sales@sunriseagro.example',   'APMC Market, Pune',        'Wheat flour, sugar, rolled oats, rice flour, urad dal flour, gram flour, peanuts', 1),
 (2, 'Green Valley Dairy',        '9811100002', 'supply@greenvalley.example',  'Dairy Estate, Satara',     'Salted butter',                   1),
 (3, 'Cocoa Craft Ingredients',   '9811100003', 'orders@cocoacraft.example',   'Industrial Area, Mumbai',  'Cocoa powder, vanilla essence, baking powder', 1),
 (4, 'PackWell Packaging',        '9811100004', 'info@packwell.example',       'MIDC, Pune',               'Packaging film rolls, cardboard boxes',        1),
 (5, 'Golden Oils & Spices',      '9811100005', 'sales@goldenoils.example',    'Spice Market, Pune',       'Sunflower oil, chilli powder, salt',           1);

-- ---------------------------------------------------------------------
-- RAW MATERIALS (current stock = sum of the transactions below)
-- Cocoa Powder (8 < 15) and Packaging Film (8 < 10) are LOW STOCK on purpose.
-- Materials 10-16 are used for Murukku and Mixture.
-- ---------------------------------------------------------------------
INSERT INTO raw_materials (material_id, material_name, category, quantity, unit, min_stock_level, supplier_id, unit_cost, expiry_date, is_demo) VALUES
 (1, 'Wheat Flour',         'Dry Ingredient', 844,  'kg',    100, 1,   38, '2027-03-31', 1),
 (2, 'Sugar',               'Dry Ingredient', 430,  'kg',    80,  1,   46, NULL,         1),
 (3, 'Salted Butter',       'Dairy',          91,   'kg',    40,  2,  520, '2027-01-15', 1),
 (4, 'Cocoa Powder',        'Flavouring',     8,    'kg',    15,  3,  480, '2027-08-31', 1),
 (5, 'Rolled Oats',         'Dry Ingredient', 95,   'kg',    30,  1,   95, '2027-02-28', 1),
 (6, 'Baking Powder',       'Additive',       17.4, 'kg',    5,   3,  140, '2027-09-30', 1),
 (7, 'Vanilla Essence',     'Flavouring',     9.1,  'litre', 2,   3, 1800, '2027-06-30', 1),
 (8, 'Packaging Film',      'Packaging',      8,    'roll',  10,  4,  650, NULL,         1),
 (9, 'Cardboard Box',       'Packaging',      2785, 'pcs',   500, 4,   12, NULL,         1),
 (10, 'Rice Flour',         'Dry Ingredient', 355,  'kg',    100, 1,   52, '2027-04-30', 1),
 (11, 'Urad Dal Flour',     'Dry Ingredient', 48,   'kg',    30,  1,  110, '2027-03-15', 1),
 (12, 'Gram Flour (Besan)', 'Dry Ingredient', 260,  'kg',    80,  1,   78, '2027-02-28', 1),
 (13, 'Peanuts',            'Dry Ingredient', 102,  'kg',    40,  1,  130, '2027-01-31', 1),
 (14, 'Sunflower Oil',      'Oil',            395,  'litre', 100, 5,  135, '2027-05-31', 1),
 (15, 'Chilli Powder',      'Spice',          35,   'kg',    10,  5,  320, '2027-06-30', 1),
 (16, 'Salt',               'Additive',       76.5, 'kg',    20,  5,   18, NULL,         1);

-- ---------------------------------------------------------------------
-- CUSTOMER ORDERS (total_amount = sum of its order_items)
-- ---------------------------------------------------------------------
INSERT INTO customer_orders (order_id, order_number, customer_id, order_date, required_delivery_date, status, total_amount, notes, created_by, is_demo) VALUES
 (1, 'ORD-2026-0001', 1, '2026-10-02', '2026-10-20', 'Delivered',     40800, 'Demo order - full workflow completed',        5, 1),
 (2, 'ORD-2026-0002', 2, '2026-10-10', '2026-11-05', 'Dispatched',    44000, 'Demo order - split into two dispatches',      5, 1),
 (3, 'ORD-2026-0003', 3, '2026-11-10', '2026-11-30', 'In Production', 25500, 'Demo order - batch currently in progress',   5, 1),
 (4, 'ORD-2026-0004', 1, '2026-11-15', '2026-12-10', 'Confirmed',     22000, 'Demo order - batch planned',                  5, 1),
 (5, 'ORD-2026-0005', 4, '2026-11-05', '2026-11-25', 'In Production', 15000, 'Demo order - first batch failed QC, rework needed', 2, 1),
 (6, 'ORD-2026-0006', 5, '2026-11-18', '2026-12-15', 'Pending',       18750, 'Demo order - waiting for confirmation',       5, 1),
 (7, 'ORD-2026-0007', 2, '2026-10-25', '2026-11-15', 'Cancelled',      6000, 'Demo order - cancelled by customer',          2, 1),
 (8, 'ORD-2026-0008', 2, '2026-11-14', '2026-11-26', 'Completed',     20300, 'Demo order - murukku batch completed and approved', 5, 1),
 (9, 'ORD-2026-0009', 1, '2026-11-17', '2026-11-30', 'In Production', 26000, 'Demo order - mixture batch in progress',      5, 1),
 (10,'ORD-2026-0010', 3, '2026-11-19', '2026-12-12', 'Confirmed',     14000, 'Demo order - murukku batch planned',          2, 1);

INSERT INTO order_items (item_id, order_id, product_name, quantity, unit, unit_price, line_total) VALUES
 (1, 1, 'Butter Cookies 200g',    480, 'packs',  85, 40800),
 (2, 2, 'Choco Oat Cookies 250g', 400, 'packs', 110, 44000),
 (3, 3, 'Butter Cookies 200g',    300, 'packs',  85, 25500),
 (4, 4, 'Choco Oat Cookies 250g', 200, 'packs', 110, 22000),
 (5, 5, 'Oat Crunch Bars 150g',   250, 'packs',  60, 15000),
 (6, 6, 'Butter Cookies 200g',    150, 'packs',  85, 12750),
 (7, 6, 'Oat Crunch Bars 150g',   100, 'packs',  60,  6000),
 (8, 7, 'Oat Crunch Bars 150g',   100, 'packs',  60,  6000),
 (9, 8, 'Murukku 200g',           290, 'packs',  70, 20300),
 (10, 9, 'Mixture 250g',          400, 'packs',  65, 26000),
 (11, 10, 'Murukku 200g',         200, 'packs',  70, 14000);

-- ---------------------------------------------------------------------
-- PRODUCTION BATCHES
-- ---------------------------------------------------------------------
INSERT INTO production_batches (batch_id, batch_code, order_id, order_item_id, product_name, planned_quantity, actual_quantity, wastage_quantity, start_date, completion_date, status, quality_status, notes, created_by, is_demo) VALUES
 (1, 'BATCH-2026-001', 1, 1, 'Butter Cookies 200g',    500, 490, 10, '2026-10-05', '2026-10-08', 'Completed',   'Approved', 'Demo batch - extra 10 packs kept as stock', 3, 1),
 (2, 'BATCH-2026-002', 2, 2, 'Choco Oat Cookies 250g', 400, 400,  0, '2026-10-12', '2026-10-15', 'Completed',   'Approved', 'Demo batch - seal issue fixed and re-tested', 3, 1),
 (3, 'BATCH-2026-003', 3, 3, 'Butter Cookies 200g',    300,   0,  0, '2026-11-12', NULL,         'In Progress', 'Pending',  'Demo batch - production under way',           3, 1),
 (4, 'BATCH-2026-004', 4, 4, 'Choco Oat Cookies 250g', 200,   0,  0, NULL,         NULL,         'Planned',     'Pending',  'Demo batch - waiting for start date',         3, 1),
 (5, 'BATCH-2026-005', 5, 5, 'Oat Crunch Bars 150g',   250, 240, 10, '2026-11-08', '2026-11-09', 'Rejected',    'Rejected', 'Demo batch - moisture too high, rework required', 3, 1),
 (6, 'BATCH-2026-006', 8, 9, 'Murukku 200g',           300, 296,  4, '2026-11-16', '2026-11-18', 'Completed',   'Approved', 'Demo batch - rice and urad dal murukku, all checks passed', 3, 1),
 (7, 'BATCH-2026-007', 9, 10, 'Mixture 250g',          400,   0,  0, '2026-11-19', NULL,         'In Progress', 'Pending',  'Demo batch - mixture frying in progress',     3, 1),
 (8, 'BATCH-2026-008', 10, 11, 'Murukku 200g',         200,   0,  0, NULL,         NULL,         'Planned',     'Pending',  'Demo batch - waiting for start date',         3, 1);

-- ---------------------------------------------------------------------
-- BATCH MATERIALS (raw materials consumed per batch)
-- ---------------------------------------------------------------------
INSERT INTO batch_materials (batch_id, material_id, quantity_used, recorded_at) VALUES
 -- BATCH-001
 (1, 1, 60,  '2026-10-05 09:00:00'),
 (1, 2, 25,  '2026-10-05 09:00:00'),
 (1, 3, 40,  '2026-10-05 09:00:00'),
 (1, 6, 1,   '2026-10-05 09:00:00'),
 (1, 7, 0.5, '2026-10-05 09:00:00'),
 (1, 8, 4,   '2026-10-05 09:00:00'),
 (1, 9, 50,  '2026-10-05 09:00:00'),
 -- BATCH-002
 (2, 1, 40,  '2026-10-12 09:00:00'),
 (2, 2, 20,  '2026-10-12 09:00:00'),
 (2, 3, 30,  '2026-10-12 09:00:00'),
 (2, 4, 12,  '2026-10-12 09:00:00'),
 (2, 5, 30,  '2026-10-12 09:00:00'),
 (2, 6, 1,   '2026-10-12 09:00:00'),
 (2, 7, 0.4, '2026-10-12 09:00:00'),
 (2, 8, 3,   '2026-10-12 09:00:00'),
 (2, 9, 40,  '2026-10-12 09:00:00'),
 -- BATCH-005
 (5, 1, 20,  '2026-11-08 09:00:00'),
 (5, 2, 10,  '2026-11-08 09:00:00'),
 (5, 3, 15,  '2026-11-08 09:00:00'),
 (5, 5, 25,  '2026-11-08 09:00:00'),
 (5, 8, 2,   '2026-11-08 09:00:00'),
 (5, 9, 25,  '2026-11-08 09:00:00'),
 -- BATCH-003
 (3, 1, 36,  '2026-11-12 09:00:00'),
 (3, 2, 15,  '2026-11-12 09:00:00'),
 (3, 3, 24,  '2026-11-12 09:00:00'),
 (3, 6, 0.6, '2026-11-12 09:00:00'),
 (3, 9, 30,  '2026-11-12 09:00:00'),
 -- BATCH-006 MURUKKU 200g (rice flour, urad dal flour, oil for frying, chilli, salt, packing)
 (6, 10, 45, '2026-11-16 09:00:00'),
 (6, 11, 12, '2026-11-16 09:00:00'),
 (6, 14, 60, '2026-11-16 09:00:00'),
 (6, 15, 3,  '2026-11-16 09:00:00'),
 (6, 16, 2,  '2026-11-16 09:00:00'),
 (6, 8,  3,  '2026-11-16 09:00:00'),
 (6, 9,  30, '2026-11-16 09:00:00'),
 -- BATCH-007 MIXTURE 250g (besan sev, peanuts, oil for frying, chilli, salt, packing)
 (7, 12, 40, '2026-11-19 09:00:00'),
 (7, 13, 18, '2026-11-19 09:00:00'),
 (7, 14, 45, '2026-11-19 09:00:00'),
 (7, 15, 2,  '2026-11-19 09:00:00'),
 (7, 16, 1.5,'2026-11-19 09:00:00'),
 (7, 8,  4,  '2026-11-19 09:00:00'),
 (7, 9,  40, '2026-11-19 09:00:00');

-- ---------------------------------------------------------------------
-- MATERIAL TRANSACTIONS (stock history, oldest first)
-- Receipts: +  |  Consumption: -  |  balance_after = running stock
-- ---------------------------------------------------------------------
INSERT INTO material_transactions (material_id, transaction_type, quantity_change, balance_after, transaction_date, supplier_id, batch_id, reference_note, performed_by) VALUES
 -- Opening receipts
 (1, 'RECEIPT', 1000, 1000, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - wheat flour',     2),
 (2, 'RECEIPT',  500,  500, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - sugar',           2),
 (3, 'RECEIPT',  200,  200, '2026-09-20 10:00:00', 2, NULL, 'Demo opening stock - butter',          2),
 (4, 'RECEIPT',   20,   20, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - cocoa',           2),
 (5, 'RECEIPT',  150,  150, '2026-09-20 10:00:00', 1, NULL, 'Demo opening stock - oats',            2),
 (6, 'RECEIPT',   20,   20, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - baking powder',   2),
 (7, 'RECEIPT',   10,   10, '2026-09-20 10:00:00', 3, NULL, 'Demo opening stock - vanilla',         2),
 (8, 'RECEIPT',   14,   14, '2026-09-20 10:00:00', 4, NULL, 'Demo opening stock - packaging film',  2),
 (9, 'RECEIPT', 3000, 3000, '2026-09-20 10:00:00', 4, NULL, 'Demo opening stock - cardboard boxes', 2),
 -- BATCH-001 consumption
 (1, 'CONSUMPTION',  -60,  940,  '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
 (2, 'CONSUMPTION',  -25,  475,  '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
 (3, 'CONSUMPTION',  -40,  160,  '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
 (6, 'CONSUMPTION',   -1,   19,  '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
 (7, 'CONSUMPTION', -0.5,  9.5,  '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
 (8, 'CONSUMPTION',   -4,   10,  '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
 (9, 'CONSUMPTION',  -50, 2950,  '2026-10-05 09:00:00', NULL, 1, 'Used in BATCH-2026-001', 3),
 -- BATCH-002 consumption
 (1, 'CONSUMPTION',  -40,  900,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 (2, 'CONSUMPTION',  -20,  455,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 (3, 'CONSUMPTION',  -30,  130,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 (4, 'CONSUMPTION',  -12,    8,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 (5, 'CONSUMPTION',  -30,  120,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 (6, 'CONSUMPTION',   -1,   18,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 (7, 'CONSUMPTION', -0.4,  9.1,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 (8, 'CONSUMPTION',   -3,    7,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 (9, 'CONSUMPTION',  -40, 2910,  '2026-10-12 09:00:00', NULL, 2, 'Used in BATCH-2026-002', 3),
 -- BATCH-005 consumption
 (1, 'CONSUMPTION',  -20,  880,  '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
 (2, 'CONSUMPTION',  -10,  445,  '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
 (3, 'CONSUMPTION',  -15,  115,  '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
 (5, 'CONSUMPTION',  -25,   95,  '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
 (8, 'CONSUMPTION',   -2,    5,  '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
 (9, 'CONSUMPTION',  -25, 2885,  '2026-11-08 09:00:00', NULL, 5, 'Used in BATCH-2026-005', 3),
 -- Stock for Murukku and Mixture received on 10 Nov (and a packaging film top-up on 14 Nov)
 (10, 'RECEIPT',  400,  400, '2026-11-10 10:00:00', 1, NULL, 'Demo stock - rice flour',        2),
 (11, 'RECEIPT',   60,   60, '2026-11-10 10:00:00', 1, NULL, 'Demo stock - urad dal flour',    2),
 (12, 'RECEIPT',  300,  300, '2026-11-10 10:00:00', 1, NULL, 'Demo stock - gram flour (besan)',2),
 (13, 'RECEIPT',  120,  120, '2026-11-10 10:00:00', 1, NULL, 'Demo stock - peanuts',           2),
 (14, 'RECEIPT',  500,  500, '2026-11-10 10:00:00', 5, NULL, 'Demo stock - sunflower oil',     2),
 (15, 'RECEIPT',   40,   40, '2026-11-10 10:00:00', 5, NULL, 'Demo stock - chilli powder',     2),
 (16, 'RECEIPT',   80,   80, '2026-11-10 10:00:00', 5, NULL, 'Demo stock - salt',              2),
 (8,  'RECEIPT',   10,   15, '2026-11-14 10:00:00', 4, NULL, 'Packaging film top-up',          2),
 -- BATCH-003 consumption
 (1, 'CONSUMPTION',  -36,  844,  '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
 (2, 'CONSUMPTION',  -15,  430,  '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
 (3, 'CONSUMPTION',  -24,   91,  '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
 (6, 'CONSUMPTION', -0.6, 17.4,  '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
 (9, 'CONSUMPTION',  -30, 2855,  '2026-11-12 09:00:00', NULL, 3, 'Used in BATCH-2026-003', 3),
 -- BATCH-006 (Murukku) consumption
 (10, 'CONSUMPTION', -45,  355,  '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
 (11, 'CONSUMPTION', -12,   48,  '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
 (14, 'CONSUMPTION', -60,  440,  '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
 (15, 'CONSUMPTION',  -3,   37,  '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
 (16, 'CONSUMPTION',  -2,   78,  '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
 (8,  'CONSUMPTION',  -3,   12,  '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
 (9,  'CONSUMPTION', -30, 2825,  '2026-11-16 09:00:00', NULL, 6, 'Used in BATCH-2026-006', 3),
 -- BATCH-007 (Mixture) consumption
 (12, 'CONSUMPTION', -40,  260,  '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
 (13, 'CONSUMPTION', -18,  102,  '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
 (14, 'CONSUMPTION', -45,  395,  '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
 (15, 'CONSUMPTION',  -2,   35,  '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
 (16, 'CONSUMPTION',-1.5, 76.5,  '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
 (8,  'CONSUMPTION',  -4,    8,  '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3),
 (9,  'CONSUMPTION', -40, 2785,  '2026-11-19 09:00:00', NULL, 7, 'Used in BATCH-2026-007', 3);

-- ---------------------------------------------------------------------
-- QUALITY CHECKS (demo inspections - recorded by the production supervisor, user 3)
-- ---------------------------------------------------------------------
INSERT INTO quality_checks (batch_id, inspection_date, inspector_id, quality_parameter, expected_value, observed_value, result, is_required, remarks, corrective_action) VALUES
 -- BATCH-001: all pass
 (1, '2026-10-08', 3, 'Moisture content',  '<= 5 %',                 '3.8 %',         'Pass', 1, 'Within limit', NULL),
 (1, '2026-10-08', 3, 'Net weight',        '200 g +/- 3 g',          '201 g',         'Pass', 1, 'Sample of 10 packs', NULL),
 (1, '2026-10-08', 3, 'Colour and texture','Golden brown, crisp',    'Golden brown, crisp', 'Pass', 1, NULL, NULL),
 (1, '2026-10-08', 3, 'Metal detector',    'No metal detected',      'No metal detected',   'Pass', 1, 'Line scan', NULL),
 -- BATCH-002: seal failed once, corrected, re-tested
 (2, '2026-10-15', 3, 'Moisture content',  '<= 5 %',                 '4.1 %',         'Pass', 1, NULL, NULL),
 (2, '2026-10-15', 3, 'Net weight',        '250 g +/- 3 g',          '251 g',         'Pass', 1, NULL, NULL),
 (2, '2026-10-15', 3, 'Pack seal integrity','Fully sealed, no leak', 'Leak on 3 of 20 packs', 'Fail', 1, 'Sealing jaw temperature too low', 'Raised sealing temperature and re-sealed affected packs'),
 (2, '2026-10-15', 3, 'Pack seal integrity','Fully sealed, no leak', 'All 20 packs sealed',   'Pass', 1, 'Re-test after corrective action', NULL),
 -- BATCH-005: failed moisture
 (5, '2026-11-09', 3, 'Moisture content',  '<= 5 %',                 '7.2 %',         'Fail', 1, 'Under-baked', 'Batch rejected; rework by re-baking planned'),
 (5, '2026-11-09', 3, 'Net weight',        '150 g +/- 3 g',          '149 g',         'Pass', 1, NULL, NULL),
 -- BATCH-003: in-process check only
 (3, '2026-11-12', 3, 'Dough temperature', '22 - 26 C',              '24 C',          'Pass', 0, 'In-process check (optional)', NULL),
 -- BATCH-006 (Murukku): all required checks pass
 (6, '2026-11-18', 3, 'Moisture content',  '<= 4 %',                 '3.2 %',         'Pass', 1, 'Within limit', NULL),
 (6, '2026-11-18', 3, 'Net weight',        '200 g +/- 4 g',          '199 g',         'Pass', 1, 'Sample of 10 packs', NULL),
 (6, '2026-11-18', 3, 'Crispness (snap test)', 'Snaps cleanly',      'Snaps cleanly', 'Pass', 1, NULL, NULL),
 (6, '2026-11-18', 3, 'Oil content',       '<= 22 %',                '19.5 %',        'Pass', 1, 'Fried at 175 C', NULL),
 (6, '2026-11-18', 3, 'Metal detector',    'No metal detected',      'No metal detected',   'Pass', 1, 'Line scan', NULL),
 -- BATCH-007 (Mixture): in-process check only
 (7, '2026-11-19', 3, 'Frying oil temperature', '170 - 180 C',       '175 C',         'Pass', 0, 'In-process check (optional)', NULL);

-- ---------------------------------------------------------------------
-- INVOICES (5 % demo tax) - one per order, only for ORD-0001 and ORD-0002
-- ---------------------------------------------------------------------
INSERT INTO invoices (invoice_id, invoice_number, order_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, total_amount, status, created_by) VALUES
 (1, 'INV-2026-0001', 1, '2026-10-09', '2026-11-08', 40800, 5, 2040, 42840, 'Paid',    2),
 (2, 'INV-2026-0002', 2, '2026-10-16', '2026-11-15', 44000, 5, 2200, 46200, 'Overdue', 2);

INSERT INTO invoice_items (invoice_id, description, quantity, unit_price, line_total) VALUES
 (1, 'Butter Cookies 200g',    480,  85, 40800),
 (2, 'Choco Oat Cookies 250g', 400, 110, 44000);

-- ---------------------------------------------------------------------
-- DISPATCHES (quantity per batch never exceeds actual_quantity)
-- ---------------------------------------------------------------------
INSERT INTO dispatches (dispatch_number, order_id, batch_id, quantity, dispatch_date, transporter, tracking_number, status, delivered_date, notes, created_by) VALUES
 ('DSP-2026-0001', 1, 1, 480, '2026-10-10', 'SafeMove Logistics', 'SML-784512', 'Delivered',  '2026-10-12', 'Demo - delivered on time', 3),
 ('DSP-2026-0002', 2, 2, 250, '2026-11-17', 'SafeMove Logistics', 'SML-791034', 'In Transit', NULL,         'Demo - first part of order', 3),
 ('DSP-2026-0003', 2, 2, 150, '2026-11-22', NULL,                 NULL,         'Ready',      NULL,         'Demo - remaining quantity, awaiting pickup', 3),
 ('DSP-2026-0004', 8, 6, 290, '2026-11-25', NULL,                 NULL,         'Ready',      NULL,         'Demo - murukku ready for pickup', 3);

-- ---------------------------------------------------------------------
-- PAYMENTS
-- INV-0001: 20000 + 22840 = 42840 (Paid)
-- INV-0002: 20000 of 46200 -> 26200 outstanding (Overdue)
-- ---------------------------------------------------------------------
INSERT INTO payments (invoice_id, payment_date, amount, payment_method, reference_number, notes, recorded_by) VALUES
 (1, '2026-10-12', 20000, 'Bank Transfer', 'NEFT-5521903', 'Demo - advance payment',  2),
 (1, '2026-10-25', 22840, 'UPI',           'UPI-9983120',  'Demo - final payment',    2),
 (2, '2026-10-20', 20000, 'Bank Transfer', 'NEFT-5530077', 'Demo - partial payment',  2);

-- ---------------------------------------------------------------------
-- ALERTS
-- ---------------------------------------------------------------------
INSERT INTO alerts (alert_type, severity, message, related_table, related_id, is_read, created_at) VALUES
 ('LOW_STOCK',       'Warning',  'Cocoa Powder is below minimum stock (8 kg left, minimum 15 kg).',        'raw_materials',      4, 0, '2026-10-12 09:05:00'),
 ('LOW_STOCK',       'Critical', 'Packaging Film is below minimum stock (8 roll left, minimum 10 roll).',  'raw_materials',      8, 0, '2026-11-19 09:05:00'),
 ('QUALITY_FAILURE', 'Critical', 'BATCH-2026-005 failed the moisture content check (7.2 % vs <= 5 %).',    'production_batches', 5, 0, '2026-11-09 16:00:00'),
 ('OVERDUE_INVOICE', 'Warning',  'INV-2026-0002 is overdue. Outstanding balance: 26200.',                   'invoices',           2, 0, '2026-11-16 08:00:00'),
 ('DISPATCH',        'Info',     'DSP-2026-0003 (150 packs) is ready for pickup.',                          'dispatches',         3, 0, '2026-11-21 08:00:00'),
 ('DISPATCH',        'Info',     'DSP-2026-0004 (290 packs of Murukku 200g) is ready for pickup.',          'dispatches',         4, 0, '2026-11-19 10:00:00');

-- ---------------------------------------------------------------------
-- AUDIT LOGS (sample history)
-- ---------------------------------------------------------------------
INSERT INTO audit_logs (log_time, user_id, actor, action, table_name, record_id, details) VALUES
 ('2026-09-20 10:00:00', 2, 'factoryadmin@tracebite.com',         'CREATE',        'raw_materials',      1, 'Demo: opening stock loaded'),
 ('2026-10-02 11:15:00', 5, 'salesman@tracebite.com',             'CREATE',        'customer_orders',    1, 'Created ORD-2026-0001 for Fresh Mart Supermarkets'),
 ('2026-10-05 09:00:00', 3, 'productionsupervisor@tracebite.com', 'CREATE',        'production_batches', 1, 'Created BATCH-2026-001 for ORD-2026-0001'),
 ('2026-10-08 15:30:00', 3, 'productionsupervisor@tracebite.com', 'CREATE',        'quality_checks',     1, 'Moisture content check passed for BATCH-2026-001'),
 ('2026-10-09 10:00:00', 2, 'factoryadmin@tracebite.com',         'CREATE',        'invoices',           1, 'Generated INV-2026-0001'),
 ('2026-10-10 12:00:00', 2, 'factoryadmin@tracebite.com',         'CREATE',        'dispatches',         1, 'Created DSP-2026-0001'),
 ('2026-10-12 14:00:00', 2, 'factoryadmin@tracebite.com',         'CREATE',        'payments',           1, 'Payment 20000 recorded against INV-2026-0001'),
 ('2026-10-15 16:00:00', 3, 'productionsupervisor@tracebite.com', 'UPDATE',        'quality_checks',     8, 'BATCH-2026-002 seal re-test passed after corrective action'),
 ('2026-11-09 16:00:00', 3, 'productionsupervisor@tracebite.com', 'STATUS_CHANGE', 'production_batches', 5, 'BATCH-2026-005 rejected after failed moisture check'),
 ('2026-11-14 11:00:00', 5, 'salesman@tracebite.com',             'CREATE',        'customer_orders',    8, 'Created ORD-2026-0008 for Sweet Corner Bakery (Murukku 200g x 290)'),
 ('2026-11-16 09:00:00', 3, 'productionsupervisor@tracebite.com', 'CREATE',        'production_batches', 6, 'Created BATCH-2026-006 for ORD-2026-0008 (Murukku 200g)'),
 ('2026-11-17 09:30:00', 2, 'factoryadmin@tracebite.com',         'STATUS_CHANGE', 'dispatches',         2, 'DSP-2026-0002 marked In Transit'),
 ('2026-11-18 16:00:00', 3, 'productionsupervisor@tracebite.com', 'CREATE',        'quality_checks',    12, 'Moisture content check passed for BATCH-2026-006'),
 ('2026-11-18 17:00:00', 3, 'productionsupervisor@tracebite.com', 'STATUS_CHANGE', 'production_batches', 6, 'BATCH-2026-006 completed and quality-approved'),
 ('2026-11-19 09:00:00', 3, 'productionsupervisor@tracebite.com', 'CREATE',        'production_batches', 7, 'Created BATCH-2026-007 for ORD-2026-0009 (Mixture 250g)'),
 ('2026-11-19 10:00:00', 2, 'factoryadmin@tracebite.com',         'CREATE',        'dispatches',         4, 'Created DSP-2026-0004 (Murukku 200g, 290 packs)');

-- ---------------------------------------------------------------------
-- Sync PostgreSQL identity sequences after inserting explicit IDs
-- ---------------------------------------------------------------------
SELECT setval(pg_get_serial_sequence('users', 'user_id'), COALESCE((SELECT MAX(user_id) FROM users), 1), (SELECT COUNT(*) > 0 FROM users));
SELECT setval(pg_get_serial_sequence('customers', 'customer_id'), COALESCE((SELECT MAX(customer_id) FROM customers), 1), (SELECT COUNT(*) > 0 FROM customers));
SELECT setval(pg_get_serial_sequence('suppliers', 'supplier_id'), COALESCE((SELECT MAX(supplier_id) FROM suppliers), 1), (SELECT COUNT(*) > 0 FROM suppliers));
SELECT setval(pg_get_serial_sequence('raw_materials', 'material_id'), COALESCE((SELECT MAX(material_id) FROM raw_materials), 1), (SELECT COUNT(*) > 0 FROM raw_materials));
SELECT setval(pg_get_serial_sequence('customer_orders', 'order_id'), COALESCE((SELECT MAX(order_id) FROM customer_orders), 1), (SELECT COUNT(*) > 0 FROM customer_orders));
SELECT setval(pg_get_serial_sequence('order_items', 'item_id'), COALESCE((SELECT MAX(item_id) FROM order_items), 1), (SELECT COUNT(*) > 0 FROM order_items));
SELECT setval(pg_get_serial_sequence('production_batches', 'batch_id'), COALESCE((SELECT MAX(batch_id) FROM production_batches), 1), (SELECT COUNT(*) > 0 FROM production_batches));
SELECT setval(pg_get_serial_sequence('batch_materials', 'batch_material_id'), COALESCE((SELECT MAX(batch_material_id) FROM batch_materials), 1), (SELECT COUNT(*) > 0 FROM batch_materials));
SELECT setval(pg_get_serial_sequence('material_transactions', 'transaction_id'), COALESCE((SELECT MAX(transaction_id) FROM material_transactions), 1), (SELECT COUNT(*) > 0 FROM material_transactions));
SELECT setval(pg_get_serial_sequence('quality_checks', 'inspection_id'), COALESCE((SELECT MAX(inspection_id) FROM quality_checks), 1), (SELECT COUNT(*) > 0 FROM quality_checks));
SELECT setval(pg_get_serial_sequence('invoices', 'invoice_id'), COALESCE((SELECT MAX(invoice_id) FROM invoices), 1), (SELECT COUNT(*) > 0 FROM invoices));
SELECT setval(pg_get_serial_sequence('invoice_items', 'invoice_item_id'), COALESCE((SELECT MAX(invoice_item_id) FROM invoice_items), 1), (SELECT COUNT(*) > 0 FROM invoice_items));
SELECT setval(pg_get_serial_sequence('dispatches', 'dispatch_id'), COALESCE((SELECT MAX(dispatch_id) FROM dispatches), 1), (SELECT COUNT(*) > 0 FROM dispatches));
SELECT setval(pg_get_serial_sequence('payments', 'payment_id'), COALESCE((SELECT MAX(payment_id) FROM payments), 1), (SELECT COUNT(*) > 0 FROM payments));
SELECT setval(pg_get_serial_sequence('alerts', 'alert_id'), COALESCE((SELECT MAX(alert_id) FROM alerts), 1), (SELECT COUNT(*) > 0 FROM alerts));
SELECT setval(pg_get_serial_sequence('audit_logs', 'log_id'), COALESCE((SELECT MAX(log_id) FROM audit_logs), 1), (SELECT COUNT(*) > 0 FROM audit_logs));

COMMIT;