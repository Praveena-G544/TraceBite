# TraceBite – Food Manufacturing Order-to-Audit Management System

TraceBite is a web application for a small food manufacturer. It follows the whole journey of an order:

**customer order → production batch → raw materials → supplier → quality inspection → invoice → dispatch → payment**

and keeps every step connected in one PostgreSQL database, so you can trace any order (or any raw material) from end to end and see who changed what in an audit log.

* **Back end:** Python + Flask, using `psycopg` (`psycopg` 3) with raw parameterized SQL (no ORM) and `python-dotenv`
* **Front end:** HTML, CSS, JavaScript (own design system, light + dark theme), Chart.js for charts
* **Database:** PostgreSQL (`tracebite`), manageable via **pgAdmin 4**
* The browser never touches PostgreSQL directly: JavaScript only calls Flask routes, and Flask reads/writes the database.

> TraceBite is an internal record-keeping and traceability tool. It is **not** a legally certified food-safety system.

---

* **Live Demo:** [TraceBite – Visit Website](https://tracebite.onrender.com)

TraceBite is deployed on Render and can be accessed through the live demo link above.

## 1. What you need

| Item | Notes |
|---|---|
| Windows 10 / 11 | commands below are for Windows (PowerShell) |
| Python **3.10 or newer** | from https://www.python.org/downloads/ |
| PostgreSQL **14 or newer** + pgAdmin 4 | local PostgreSQL server running (tested on PostgreSQL 18) |
| Visual Studio Code | from https://code.visualstudio.com/ |
| A web browser | Chrome, Edge or Firefox |
| Internet (optional) | only for the charts (see "Charts offline" below). Everything else works offline. |

## 2. Install Python (once)

1. Download Python from https://www.python.org/downloads/ and start the installer.
2. **Tick “Add python.exe to PATH”** on the first screen, then click *Install Now*.
3. Open a new PowerShell window and check:

```powershell
python --version
```

It should print `Python 3.10` or higher. (If it says “not recognized”, close and reopen PowerShell, or re-run the installer and tick the PATH box.)

## 3. Open the project in VS Code

1. Unzip `TraceBite_final.zip` somewhere easy, for example `C:\Projects\TraceBite`.
2. Start VS Code → **File → Open Folder…** → choose the `TraceBite` folder (the one that contains `app.py`).
3. Open the terminal inside VS Code: **Terminal → New Terminal** (or press ``Ctrl + ` ``). It opens in the project folder.

## 4. Create a virtual environment and install the requirements (once)

A virtual environment keeps this project's packages separate from the rest of your computer.

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

* If PowerShell says *“running scripts is disabled”*, run this once and try again:
  `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
* In the classic Command Prompt use `venv\Scripts\activate.bat` instead.
* When the environment is active, the prompt starts with `(venv)`. Activate it again (second line) every time you open a new terminal.
* VS Code may ask *“We noticed a new environment… select it for the workspace?”* – click **Yes**.

### Configure PostgreSQL environment variables (`.env`)

Copy `.env.example` to `.env` in the project root (never commit `.env` to Git; it is listed in `.gitignore`):

```powershell
Copy-Item .env.example .env
```

Edit `.env` and fill in your local PostgreSQL connection settings:

```env
PGHOST=localhost
PGPORT=5432
PGUSER=postgres
PGPASSWORD=your_postgres_password
PGDATABASE=tracebite
PGTESTDATABASE=tracebite_test
TRACEBITE_SECRET_KEY=
```

## 5. Start the application

```powershell
python app.py
```

You will see something like `Initialized PostgreSQL database 'tracebite' with demo data.` (or `PostgreSQL database 'tracebite' already exists - data left untouched.`) followed by `Running on http://127.0.0.1:5000`.

Open **http://127.0.0.1:5000** in your browser. Stop the server with `Ctrl + C` in the terminal.

### Accounts (demonstration data)

| Email ID | Password | Role |
|---|---|---|
| `salesman@tracebite.com` | `salesman123` | mobile-friendly order entry, own orders, status & customer-wise sales |
| `factoryadmin@tracebite.com` | `factoryadmin123` | receive & verify orders/stock, GST invoices, dispatch, payments |
| `productionsupervisor@tracebite.com` | `productionsupervisor123` | raw-material receipts & issues, production runs, output, wastage & QC |
| `accountant@tracebite.com` | `accountant123` | read-only monthly sales, GST, stock, purchase, collection, outstanding & exports |
| `owner@tracebite.com` | `owner123` | full summary (today's orders, stock, variance alerts, cost/packet, dues) & settings |

**Change these passwords** (Settings → Users, as owner) before using TraceBite with real data. Passwords are stored only as hashes.

## 6. How the database is created

* On the **first run**, `app.py` ensures the PostgreSQL database (`PGDATABASE`, default `tracebite`) exists, runs `database/schema.sql` (tables, constraints, indexes) and `database/seed.sql` (demonstration data), and hashes the demo passwords.
* On every later start the tables already contain data, so **nothing is overwritten**. Your data stays.
* All demonstration rows are marked `is_demo = 1` and have names like “Fresh Mart Supermarkets”, `BATCH-2026-001`, … They are linked correctly so the trace works from the first minute.

Useful commands (run in the terminal, with the environment active):

```powershell
python database\db.py            # create the database/tables if missing (never overwrites)
python database\db.py --backup   # dump a timestamped .sql backup into database\backups\ (via pg_dump)
python database\db.py --reset    # DELETE everything and reload the demo data (asks you to type YES, makes a backup first)
python database\verify_database.py   # read-only health check of the data
python database\migrate_from_sqlite.py  # import existing records from legacy database/tracebite.db into PostgreSQL
```

To start with an **empty** system for real use, delete the demo rows from the website/SQL, or edit `database/seed.sql` before the first run.

## 7. Using the website

| Page | What it does |
|---|---|
| Dashboard | role-tailored views (Salesman, Factory Admin, Production Supervisor, Accountant / Auditor, Owner), live KPIs, charts, low-stock alerts, recent activity |
| Customers / Suppliers | add, edit, delete (only when safe), search, order history / supplied materials (role-scoped) |
| Inventory | materials, receive stock, record use, set counted stock, full stock history, low-stock and expiry warnings |
| Orders | orders with several products (with mobile offline draft saving), stock/price verification, status flow |
| Production | batches linked to orders, raw-material consumption (inventory updated automatically), output & wastage, status, quality approval |
| Quality Control | inspections, failures, corrective actions |
| Invoices | generate GST invoices from confirmed orders, tax from Settings, print |
| Dispatch | ship only approved batches, track Ready → Dispatched → In Transit → Delivered / Returned |
| Payments | partial payments, balances, invoice status updates itself |
| Reports & Audit | order trace, material trace (recall check), 12 reports (monthly sales, GST, stock, purchase, collection, outstanding & operational) with date filters, CSV export and print layouts, audit log |
| Settings | company, tax, users (owner), database backup (owner) |

Light/dark theme: the moon/sun button in the top bar (your choice is remembered).

### Charts offline

The charts load Chart.js from the internet (jsDelivr). To work offline, save
https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js as `static/js/vendor/chart.umd.min.js` – TraceBite uses that copy automatically when the internet copy cannot be loaded.

## 8. Managing the database in pgAdmin

You can browse and query the same PostgreSQL database (`tracebite`) in **pgAdmin 4**, run SQL, and see the result on the website.

### 8.1 Connect to your local PostgreSQL server

1. Open **pgAdmin 4**.
2. In the left **Browser** panel, expand **Servers → PostgreSQL 18** (enter your PostgreSQL password if prompted).
3. Expand **Databases → `tracebite` → Schemas → `public` → Tables**.

### 8.2 Browse tables

1. Right-click any table (e.g. `customer_orders`, `raw_materials`, `audit_logs`) → **View/Edit Data → All Rows**.

### 8.3 Run SQL

1. Click **`tracebite`** in the Browser panel, then open **Tools → Query Tool**.
2. Type or paste a statement (or open `database/sql_examples.sql` for ready-made examples) and click **Execute / Refresh (F5)**.
3. `SELECT` shows a result table. `INSERT` / `UPDATE` / `DELETE` / `CREATE` / `ALTER` modify the PostgreSQL database directly.

### 8.4 See the change on the website

The website reads the PostgreSQL database on every page load. After a manual change just **refresh the browser page (F5)**. No restart is needed.

### 8.5 Safety tips

* **Foreign keys are always enforced** by PostgreSQL on every connection. Deletes or inserts that break relationships (e.g. deleting a customer who has orders) are refused automatically.
* Change **stock, production, invoices and payments from the website**, not by hand. The website also writes the stock history and the audit log. If you must change `raw_materials.quantity` by hand, add the matching row to `material_transactions` (see example B4 in `database/sql_examples.sql`).
* After manual edits run `python database\verify_database.py`. It lists inconsistent records and how to fix them.
* Make a backup first: `python database\db.py --backup`.

### 8.6 Back up and restore

* **Backup:** Settings → *Back up now* (owner), or `python database\db.py --backup`. SQL dumps go to `database\backups\tracebite_YYYYMMDD_HHMMSS.sql`.
* **Restore:** stop the server (`Ctrl + C`), run the backup `.sql` file in pgAdmin Query Tool or via `psql -h localhost -U postgres -d tracebite -f database\backups\tracebite_YYYYMMDD_HHMMSS.sql`, then start `python app.py` again.

## 9. Automated tests

```powershell
python -m unittest discover -s tests -t .
```

The test suite runs against a dedicated PostgreSQL test database (`PGTESTDATABASE`, default `tracebite_test`), so your live `tracebite` database is never touched. It covers the 16-step workflow from the project brief, manual-SQL round trips, every example in `database/sql_examples.sql`, a crawl of every link on every page, role-based access matrix checks across all 5 roles, and a final integrity check. A manual checklist is in `docs/TESTING_CHECKLIST.md`.

## 10. Project structure

```
TraceBite/
├── database/                 # everything about the PostgreSQL database & migration
│   ├── __init__.py
│   ├── db.py                     # connection, transactions, create / backup / reset
│   ├── migrate_from_sqlite.py    # exports SQLite data & imports into PostgreSQL
│   ├── migrate_sqlite_data.sql   # SQL script to import existing records into PostgreSQL
│   ├── schema.sql                # all tables, constraints, indexes (PostgreSQL)
│   ├── seed.sql                  # demonstration data (loaded on the first run only)
│   ├── sql_examples.sql          # SQL to run in pgAdmin (SELECT / INSERT / UPDATE / DELETE / CREATE / ALTER)
│   └── verify_database.py        # read-only health check of the data
├── routes/                   # one file per module (the Flask 'back end')
│   ├── __init__.py
│   ├── auth.py                   # login, roles
│   ├── customers.py
│   ├── dashboard.py
│   ├── dispatch.py
│   ├── inventory.py              # the ONE place where stock changes
│   ├── invoices.py
│   ├── orders.py                 # order status rules
│   ├── payments.py
│   ├── production.py
│   ├── quality.py                # quality approval rule
│   ├── reports.py
│   ├── settings.py
│   ├── suppliers.py
│   └── system.py
├── static/                   # CSS, JavaScript, images
│   ├── css/
│   │   └── style.css                 # design system, light + dark themes
│   ├── images/
│   │   └── favicon.svg
│   └── js/
│       ├── vendor/                   # optional offline copy of Chart.js
│       ├── crud.js                   # reusable add / edit / delete / search behaviour
│       ├── dashboard.js
│       ├── dispatch.js
│       ├── invoices.js
│       ├── main.js                   # theme toggle, helpers, fetch wrapper
│       ├── orders.js
│       ├── payments.js
│       ├── production.js
│       └── reports.js
├── templates/                # HTML pages (Jinja)
│   ├── errors/                   # error page
│   │   └── error.html
│   ├── _batch_edit_modal.html
│   ├── _batch_modal.html
│   ├── _icons.html
│   ├── _inventory_modals.html
│   ├── _macros.html
│   ├── _order_modal.html
│   ├── _payment_modal.html
│   ├── _quality_modal.html
│   ├── _report_macros.html
│   ├── audit.html
│   ├── base.html                 # layout: sidebar, top bar, themes
│   ├── customer_detail.html
│   ├── customers.html
│   ├── dashboard.html
│   ├── dispatch.html
│   ├── inventory.html
│   ├── inventory_detail.html
│   ├── invoice_detail.html
│   ├── invoices.html
│   ├── login.html
│   ├── order_detail.html
│   ├── orders.html
│   ├── payments.html
│   ├── production.html
│   ├── production_detail.html
│   ├── quality.html
│   ├── report.html
│   ├── reports.html
│   ├── settings.html
│   ├── status.html
│   ├── supplier_detail.html
│   ├── suppliers.html
│   ├── trace.html
│   └── trace_material.html
├── tests/                    # automated tests (125)
│   ├── __init__.py
│   ├── _common.py
│   ├── test_phase2.py
│   ├── test_phase3.py
│   ├── test_phase4a.py
│   ├── test_phase4b.py
│   ├── test_phase4c.py
│   ├── test_phase5.py
│   └── test_workflow.py          # the 16-step workflow + manual SQL + crawl
├── utils/                    # shared helpers and business rules
│   ├── __init__.py
│   ├── audit.py                  # writes the audit log
│   ├── auth.py                   # login, roles
│   ├── billing.py                # invoice status from payments
│   ├── helpers.py                # formatting, numbering, settings, JSON replies
│   ├── inventory.py              # the ONE place where stock changes
│   ├── orders.py                 # order status rules
│   ├── quality.py                # quality approval rule
│   ├── report_builders.py        # the 12 reports
│   ├── traceability.py           # builds the order-to-audit trace
│   └── validators.py             # input validation
├── app.py                    # starts Flask, initializes tables on first run
├── config.py                 # settings + shared lists (statuses, menu)
├── .env.example              # template for PostgreSQL & Flask environment variables
└── requirements.txt          # Python packages (Flask, psycopg, python-dotenv)
```

How a request flows: **browser → Flask route (`routes/…`) → validation (`utils/validators.py`) → parameterized PostgreSQL queries (`%s` placeholders via `database/db.py`) → JSON or HTML back → page refreshes.** Multi-table changes run inside one `transaction()` so they are saved together or not at all.

Settings you can change with environment variables (`.env` or PowerShell): `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`, `PGTESTDATABASE`, `TRACEBITE_PORT`, `TRACEBITE_SECRET_KEY`, `TRACEBITE_DEBUG`.

## 11. Database schema

Dates are stored as ISO text (`YYYY-MM-DD`, or `YYYY-MM-DD HH:MM:SS`). Every table has an identity primary key (`GENERATED BY DEFAULT AS IDENTITY`, or `TEXT` for `settings`), `NOT NULL` where a value is required, `CHECK` rules (no negative quantities or amounts, valid statuses), `UNIQUE` where duplicates make no sense, foreign keys and indexes. PostgreSQL enforces foreign keys automatically on every connection.

| # | Table | Purpose |
|---|---|---|
| 1 | `users` | logins (email IDs); `password_hash` only; role = salesman / factory_admin / production_supervisor / accountant / owner |
| 2 | `customers` | who orders |
| 3 | `suppliers` | who supplies materials |
| 4 | `raw_materials` | current stock, unit, minimum level, supplier, cost, expiry |
| 5 | `material_transactions` | every stock movement (RECEIPT, CONSUMPTION, RETURN, ADJUSTMENT) with the balance after it |
| 6 | `customer_orders` | order header: customer, dates, status, total |
| 7 | `order_items` | product lines of an order |
| 8 | `production_batches` | batches linked to an order line: planned / produced / wastage quantity, dates, status, quality status |
| 9 | `batch_materials` | raw materials used by a batch (one row per batch + material) |
| 10 | `quality_checks` | inspections: parameter, expected, observed, Pass/Fail, corrective action |
| 11 | `invoices` | one per order: subtotal, tax, total, status |
| 12 | `invoice_items` | copy of the order lines at invoice time |
| 13 | `dispatches` | shipments of a batch: quantity, transporter, tracking, status |
| 14 | `payments` | money received against an invoice |
| 15 | `alerts` | low stock, quality failure, overdue invoice, dispatch ready |
| 16 | `audit_logs` | who did what and when |
| 17 | `settings` | company name, currency, tax name and rate, invoice due days |

### Relationships

```
customers 1 ──< customer_orders 1 ──< order_items
                     │ 1                    ▲ 0..1
                     │                      │ (a batch is made for one order line)
                     ├──< production_batches 1 ──< batch_materials >── 1 raw_materials >── 0..1 suppliers
                     │          │ 1                                         │ 1
                     │          ├──< quality_checks >── 0..1 users          └──< material_transactions
                     │          │                                                 (batch_id, supplier_id optional)
                     │          └──< dispatches >── 1 customer_orders
                     │ 1
                     └── 1 invoices 1 ──< invoice_items
                                   │ 1
                                   └──< payments
audit_logs, alerts: refer to any record by table name + id (no foreign key, so history survives deletions)
```

* Deleting is restricted where it would break the story: a customer with orders, a supplier with materials, an order with batches, a batch with dispatches cannot be deleted (`ON DELETE RESTRICT`). Children that only make sense with their parent are deleted together (order lines, invoice lines, batch materials).
* `UNIQUE(batch_id, material_id)` on `batch_materials` and one invoice per order (`UNIQUE(order_id)`) are enforced by the database itself.

## 12. Business rules built in

* **Stock never goes below zero.** Every stock change goes through one function that also writes the history row and raises/clears the low-stock alert.
* **Materials are never deducted twice.** Saving a batch's materials compares with what is already recorded and moves only the difference.
* **Quality gate:** a batch can be approved only when the latest result of every *required* parameter is Pass. A later failing check withdraws the approval. A batch must be completed **and** approved to be dispatched.
* **Dispatch limits:** not more than produced, not more than ordered; returned goods become available again.
* **Order status follows the work:** Confirmed → In Production (batch started) → Completed (all lines produced and approved) → Dispatched → Delivered.
* **Payments** cannot exceed the invoice balance; the invoice status (Unpaid / Partially Paid / Paid / Overdue) is recalculated automatically, including when a due date passes.
* **Audit log:** every create, update, delete and status change is recorded with the user and time.

## 13. Roles

| Role | Device | What they can do |
|---|---|---|
| **Salesman** | Mobile phone, weak network | Pick a customer, add products & quantities (with offline draft), submit orders; see own orders, status & customer-wise sales |
| **Factory Admin** | Desktop | Receive orders, verify price/quantity/stock, confirm/cancel orders, raise GST invoices, record dispatch & payments |
| **Production Supervisor** | Desktop or tablet | Record raw-material receipts & issues, log production runs, enter actual output & wastage, record & approve QC |
| **Accountant / Auditor** | Desktop, read-only | Pull monthly sales, GST, stock, purchase, collection & outstanding reports, traces & audit log; export CSV |
| **Owner** | Any | Executive summary (today's orders, stock levels, variance alerts, cost per packet, outstanding dues) plus full access & settings |

## 14. Troubleshooting

| Problem | Fix |
|---|---|
| `python` is not recognized | Reinstall Python and tick *Add python.exe to PATH*, then open a new terminal |
| `...Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or use `venv\Scripts\activate.bat` in Command Prompt |
| `ModuleNotFoundError: No module named 'flask'` | Activate the environment (`venv\Scripts\Activate.ps1`) and run `pip install -r requirements.txt` |
| Port 5000 already in use | `$env:TRACEBITE_PORT = "5001"` then `python app.py`, and open http://127.0.0.1:5001 |
| PostgreSQL connection / auth error | Ensure the PostgreSQL Windows service is running and verify `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, and `PGDATABASE` in `.env` |
| `libpq` / `psycopg` import error | Ensure PostgreSQL is installed (so `libpq.dll` is present in `C:\Program Files\PostgreSQL\<ver>\bin`) or set `PG_BIN_DIR` in `.env` |
| Charts are empty | No internet: save Chart.js to `static/js/vendor/` (see “Charts offline”) |
| Page shows old data | Press F5 – the page reads the database on each load |
| Forgot the owner password | Stop the app and run `python database\db.py --reset` (deletes data; makes a backup), or update the user in pgAdmin |
| Want a clean start | `python database\db.py --reset` and type `YES` |

## 15. Known limitations

* Demonstration passwords are public – change them. There is no e-mail password reset and no login lockout.
* The Flask development server (`python app.py`) is intended for local/small-team testing. For production internet use, run behind a production WSGI server with HTTPS and a strong `TRACEBITE_SECRET_KEY`.
* Debug mode is on by default for learning (`TRACEBITE_DEBUG=0` turns it off). It listens only on 127.0.0.1.
* One currency, one tax rate per invoice, one invoice per order, no partial invoicing.
* Lists show all rows (only the audit log is paged). New rows created from SQL without a timestamp get the database default time in UTC.
* Bootstrap is not used; the interface uses its own CSS (`static/css/style.css`).
