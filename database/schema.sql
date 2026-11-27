-- =====================================================================
-- TraceBite - Food Manufacturing Order-to-Audit Management System
-- File: database/schema.sql
-- Purpose: creates every table, constraint and index.
-- Safe to re-run: every statement uses IF NOT EXISTS, so existing
-- data is never dropped or overwritten.
-- Dates are stored as ISO text: 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS'.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- 0. SETTINGS (configurable tax rate, company name, etc.)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS settings (
    setting_key   TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL,
    description   TEXT
);

-- ---------------------------------------------------------------------
-- 1. USERS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    full_name     TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,               -- never plain text
    role          TEXT    NOT NULL DEFAULT 'salesman'
                  CHECK (role IN ('salesman','factory_admin','production_supervisor','accountant','owner')),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    is_demo       INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------
-- 2. CUSTOMERS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS customers (
    customer_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_name     TEXT NOT NULL UNIQUE,
    contact_number    TEXT NOT NULL,
    email             TEXT UNIQUE,
    address           TEXT,
    registration_date TEXT NOT NULL DEFAULT (date('now')),
    is_demo           INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1))
);

-- ---------------------------------------------------------------------
-- 3. SUPPLIERS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id               INTEGER PRIMARY KEY AUTOINCREMENT,
    supplier_name             TEXT NOT NULL UNIQUE,
    contact_number            TEXT NOT NULL,
    email                     TEXT UNIQUE,
    address                   TEXT,
    supplied_material_details TEXT,
    is_demo                   INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1))
);

-- ---------------------------------------------------------------------
-- 4. RAW MATERIALS
-- quantity is the CURRENT stock. It is only changed together with a
-- row in material_transactions (done by Flask inside one transaction).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw_materials (
    material_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    material_name       TEXT NOT NULL UNIQUE,
    category            TEXT NOT NULL,
    quantity            REAL NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    unit                TEXT NOT NULL,
    min_stock_level     REAL NOT NULL DEFAULT 0 CHECK (min_stock_level >= 0),
    supplier_id         INTEGER,
    unit_cost           REAL NOT NULL DEFAULT 0 CHECK (unit_cost >= 0),
    expiry_date         TEXT,                     -- optional
    is_demo             INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
    FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- 5. CUSTOMER ORDERS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS customer_orders (
    order_id               INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number           TEXT NOT NULL UNIQUE,          -- e.g. ORD-2026-0001
    customer_id            INTEGER NOT NULL,
    order_date             TEXT NOT NULL,
    required_delivery_date TEXT NOT NULL,
    status                 TEXT NOT NULL DEFAULT 'Pending'
                           CHECK (status IN ('Pending','Confirmed','In Production',
                                             'Completed','Dispatched','Delivered','Cancelled')),
    total_amount           REAL NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    notes                  TEXT,
    created_by             INTEGER,
    created_at             TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at             TEXT NOT NULL DEFAULT (datetime('now')),
    is_demo                INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
    CHECK (required_delivery_date >= order_date),
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (created_by)  REFERENCES users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 6. ORDER ITEMS (one order -> many products)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS order_items (
    item_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id     INTEGER NOT NULL,
    product_name TEXT NOT NULL,
    quantity     REAL NOT NULL CHECK (quantity > 0),
    unit         TEXT NOT NULL DEFAULT 'packs',
    unit_price   REAL NOT NULL CHECK (unit_price >= 0),
    line_total   REAL NOT NULL CHECK (line_total = ROUND(quantity * unit_price, 2)),
    FOREIGN KEY (order_id) REFERENCES customer_orders(order_id)
        ON UPDATE CASCADE ON DELETE CASCADE
);

-- ---------------------------------------------------------------------
-- 7. PRODUCTION BATCHES
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS production_batches (
    batch_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_code       TEXT NOT NULL UNIQUE,                -- e.g. BATCH-2026-001
    order_id         INTEGER NOT NULL,
    order_item_id    INTEGER,
    product_name     TEXT NOT NULL,
    planned_quantity REAL NOT NULL CHECK (planned_quantity > 0),
    actual_quantity  REAL NOT NULL DEFAULT 0 CHECK (actual_quantity >= 0),
    wastage_quantity REAL NOT NULL DEFAULT 0 CHECK (wastage_quantity >= 0),
    start_date       TEXT,
    completion_date  TEXT,
    status           TEXT NOT NULL DEFAULT 'Planned'
                     CHECK (status IN ('Planned','In Progress','Completed','On Hold','Rejected')),
    quality_status   TEXT NOT NULL DEFAULT 'Pending'
                     CHECK (quality_status IN ('Pending','Approved','Rejected')),
    notes            TEXT,
    created_by       INTEGER,
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    is_demo          INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
    CHECK (completion_date IS NULL OR start_date IS NULL OR completion_date >= start_date),
    FOREIGN KEY (order_id)      REFERENCES customer_orders(order_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (order_item_id) REFERENCES order_items(item_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    FOREIGN KEY (created_by)    REFERENCES users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 8. BATCH MATERIALS (raw materials used by a batch)
-- UNIQUE(batch_id, material_id): one row per material per batch.
-- Editing a batch UPDATES this row and posts only the DIFFERENCE to
-- inventory, so materials are never deducted twice.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS batch_materials (
    batch_material_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id          INTEGER NOT NULL,
    material_id       INTEGER NOT NULL,
    quantity_used     REAL NOT NULL CHECK (quantity_used > 0),
    recorded_at       TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (batch_id, material_id),
    FOREIGN KEY (batch_id)    REFERENCES production_batches(batch_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (material_id) REFERENCES raw_materials(material_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- 9. MATERIAL TRANSACTIONS (full stock history)
-- quantity_change is SIGNED: + for stock in, - for stock out.
-- balance_after is the stock level right after the movement.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS material_transactions (
    transaction_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    material_id      INTEGER NOT NULL,
    transaction_type TEXT NOT NULL
                     CHECK (transaction_type IN ('RECEIPT','CONSUMPTION','ADJUSTMENT','RETURN')),
    quantity_change  REAL NOT NULL CHECK (quantity_change <> 0),
    balance_after    REAL NOT NULL CHECK (balance_after >= 0),
    transaction_date TEXT NOT NULL DEFAULT (datetime('now')),
    supplier_id      INTEGER,                      -- set for RECEIPT
    batch_id         INTEGER,                      -- set for CONSUMPTION
    reference_note   TEXT,
    performed_by     INTEGER,
    FOREIGN KEY (material_id)  REFERENCES raw_materials(material_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (supplier_id)  REFERENCES suppliers(supplier_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    FOREIGN KEY (batch_id)     REFERENCES production_batches(batch_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    FOREIGN KEY (performed_by) REFERENCES users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 10. QUALITY CHECKS
-- An internal record-keeping tool, not a legally certified food
-- safety system.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS quality_checks (
    inspection_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id          INTEGER NOT NULL,
    inspection_date   TEXT NOT NULL,
    inspector_id      INTEGER,
    quality_parameter TEXT NOT NULL,
    expected_value    TEXT NOT NULL,
    observed_value    TEXT NOT NULL,
    result            TEXT NOT NULL CHECK (result IN ('Pass','Fail')),
    is_required       INTEGER NOT NULL DEFAULT 1 CHECK (is_required IN (0,1)),
    remarks           TEXT,
    corrective_action TEXT,
    FOREIGN KEY (batch_id)     REFERENCES production_batches(batch_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (inspector_id) REFERENCES users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 11. INVOICES (one invoice per order - enforced by UNIQUE(order_id))
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS invoices (
    invoice_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_number TEXT NOT NULL UNIQUE,            -- e.g. INV-2026-0001
    order_id       INTEGER NOT NULL UNIQUE,
    invoice_date   TEXT NOT NULL,
    due_date       TEXT NOT NULL,
    subtotal       REAL NOT NULL CHECK (subtotal >= 0),
    tax_rate       REAL NOT NULL DEFAULT 0 CHECK (tax_rate >= 0 AND tax_rate <= 100),
    tax_amount     REAL NOT NULL CHECK (tax_amount >= 0),
    total_amount   REAL NOT NULL CHECK (total_amount = ROUND(subtotal + tax_amount, 2)),
    status         TEXT NOT NULL DEFAULT 'Unpaid'
                   CHECK (status IN ('Unpaid','Partially Paid','Paid','Overdue')),
    created_by     INTEGER,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (due_date >= invoice_date),
    FOREIGN KEY (order_id)   REFERENCES customer_orders(order_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 12. INVOICE ITEMS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS invoice_items (
    invoice_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id      INTEGER NOT NULL,
    description     TEXT NOT NULL,
    quantity        REAL NOT NULL CHECK (quantity > 0),
    unit_price      REAL NOT NULL CHECK (unit_price >= 0),
    line_total      REAL NOT NULL CHECK (line_total = ROUND(quantity * unit_price, 2)),
    FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id)
        ON UPDATE CASCADE ON DELETE CASCADE
);

-- ---------------------------------------------------------------------
-- 13. DISPATCHES
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dispatches (
    dispatch_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    dispatch_number TEXT NOT NULL UNIQUE,           -- e.g. DSP-2026-0001
    order_id        INTEGER NOT NULL,
    batch_id        INTEGER NOT NULL,
    quantity        REAL NOT NULL CHECK (quantity > 0),
    dispatch_date   TEXT NOT NULL,
    transporter     TEXT,
    tracking_number TEXT,
    status          TEXT NOT NULL DEFAULT 'Ready'
                    CHECK (status IN ('Ready','Dispatched','In Transit','Delivered','Returned')),
    delivered_date  TEXT,
    notes           TEXT,
    created_by      INTEGER,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (order_id)   REFERENCES customer_orders(order_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (batch_id)   REFERENCES production_batches(batch_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 14. PAYMENTS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payments (
    payment_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id       INTEGER NOT NULL,
    payment_date     TEXT NOT NULL,
    amount           REAL NOT NULL CHECK (amount > 0),
    payment_method   TEXT NOT NULL
                     CHECK (payment_method IN ('Cash','Bank Transfer','UPI','Other')),
    reference_number TEXT,
    notes            TEXT,
    recorded_by      INTEGER,
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (invoice_id)  REFERENCES invoices(invoice_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (recorded_by) REFERENCES users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 15. ALERTS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alerts (
    alert_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_type    TEXT NOT NULL
                  CHECK (alert_type IN ('LOW_STOCK','EXPIRY','QUALITY_FAILURE',
                                        'OVERDUE_INVOICE','DISPATCH','SYSTEM')),
    severity      TEXT NOT NULL DEFAULT 'Info'
                  CHECK (severity IN ('Info','Warning','Critical')),
    message       TEXT NOT NULL,
    related_table TEXT,
    related_id    INTEGER,
    is_read       INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0,1)),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------
-- 16. AUDIT LOGS (who did what, when)
-- actor is stored as text too, so history survives user deletion.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
    log_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    log_time    TEXT NOT NULL DEFAULT (datetime('now')),
    user_id     INTEGER,
    actor       TEXT NOT NULL DEFAULT 'system',
    action      TEXT NOT NULL
                CHECK (action IN ('CREATE','UPDATE','DELETE','STATUS_CHANGE','LOGIN','OTHER')),
    table_name  TEXT NOT NULL,
    record_id   INTEGER,
    details     TEXT,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- =====================================================================
-- INDEXES (speed up joins, filters and searches)
-- =====================================================================
CREATE INDEX IF NOT EXISTS idx_materials_supplier   ON raw_materials(supplier_id);
CREATE INDEX IF NOT EXISTS idx_materials_category   ON raw_materials(category);
CREATE INDEX IF NOT EXISTS idx_mtx_material         ON material_transactions(material_id);
CREATE INDEX IF NOT EXISTS idx_mtx_batch            ON material_transactions(batch_id);
CREATE INDEX IF NOT EXISTS idx_mtx_date             ON material_transactions(transaction_date);
CREATE INDEX IF NOT EXISTS idx_orders_customer      ON customer_orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_status        ON customer_orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_date          ON customer_orders(order_date);
CREATE INDEX IF NOT EXISTS idx_items_order          ON order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_batches_order        ON production_batches(order_id);
CREATE INDEX IF NOT EXISTS idx_batches_status       ON production_batches(status);
CREATE INDEX IF NOT EXISTS idx_batchmat_batch       ON batch_materials(batch_id);
CREATE INDEX IF NOT EXISTS idx_batchmat_material    ON batch_materials(material_id);
CREATE INDEX IF NOT EXISTS idx_quality_batch        ON quality_checks(batch_id);
CREATE INDEX IF NOT EXISTS idx_quality_result       ON quality_checks(result);
CREATE INDEX IF NOT EXISTS idx_invoices_status      ON invoices(status);
CREATE INDEX IF NOT EXISTS idx_invitems_invoice     ON invoice_items(invoice_id);
CREATE INDEX IF NOT EXISTS idx_dispatch_order       ON dispatches(order_id);
CREATE INDEX IF NOT EXISTS idx_dispatch_batch       ON dispatches(batch_id);
CREATE INDEX IF NOT EXISTS idx_dispatch_status      ON dispatches(status);
CREATE INDEX IF NOT EXISTS idx_payments_invoice     ON payments(invoice_id);
CREATE INDEX IF NOT EXISTS idx_alerts_unread        ON alerts(is_read, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_time           ON audit_logs(log_time);
CREATE INDEX IF NOT EXISTS idx_audit_table          ON audit_logs(table_name, record_id);
