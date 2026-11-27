"""
database/db.py
--------------
Everything the app needs to talk to SQLite:

  * get_connection()  -> opens tracebite.db with foreign keys ON
  * get_db()          -> one shared connection per web request (Flask)
  * query_all/query_one/execute -> small helpers with parameterized SQL
  * transaction()     -> "all or nothing" block for multi-table changes
  * init_db()         -> creates the database + tables (+ demo data on first run)
  * backup_db()       -> copies tracebite.db into database/backups/
  * reset_db()        -> deletes and rebuilds the database (asks first!)

Run it directly from the project folder:

    python database/db.py            # create database if it does not exist
    python database/db.py --reset    # DELETE everything and reload demo data
    python database/db.py --backup   # save a timestamped copy

Normal startup NEVER overwrites existing data.
"""

import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from flask import g
from werkzeug.security import generate_password_hash

# ---------------------------------------------------------------------
# Paths (always relative to this file, so it works from any folder)
# ---------------------------------------------------------------------
DATABASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = DATABASE_DIR / "tracebite.db"
SCHEMA_PATH = DATABASE_DIR / "schema.sql"
SEED_PATH = DATABASE_DIR / "seed.sql"
BACKUP_DIR = DATABASE_DIR / "backups"

# Role login passwords (hashed before saving).
DEMO_PASSWORDS = {
    "salesman@tracebite.com": "salesman123",
    "factoryadmin@tracebite.com": "factoryadmin123",
    "productionsupervisor@tracebite.com": "productionsupervisor123",
    "accountant@tracebite.com": "accountant123",
    "owner@tracebite.com": "owner123",
}
PASSWORD_PLACEHOLDER = "__SET_BY_APP__"


# ---------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------
def get_connection():
    """Open a NEW connection to tracebite.db.

    * foreign_keys = ON   : SQLite ignores foreign keys unless this is set
      on EVERY connection.
    * row_factory = Row   : read columns by name, e.g. row["customer_name"].
    * isolation_level None: we decide when a transaction starts/ends
      (see transaction() below). Single statements save immediately.
    * timeout             : wait a few seconds if VS Code has the file locked.
    """
    conn = sqlite3.connect(DATABASE_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def get_db():
    """Return the connection for the current web request (opened once)."""
    if "db" not in g:
        g.db = get_connection()
    return g.db


def close_db(error=None):
    """Close the request's connection (registered as a Flask teardown)."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


# ---------------------------------------------------------------------
# Small query helpers. ALWAYS pass user input through `params`
# (the ? placeholders) - never build SQL with f-strings.
# ---------------------------------------------------------------------
def query_all(sql, params=(), db=None):
    """Run a SELECT and return a list of rows."""
    return (db or get_db()).execute(sql, params).fetchall()


def query_one(sql, params=(), db=None):
    """Run a SELECT and return the first row (or None)."""
    return (db or get_db()).execute(sql, params).fetchone()


def execute(sql, params=(), db=None):
    """Run an INSERT/UPDATE/DELETE. Returns the cursor (cursor.lastrowid = new id)."""
    return (db or get_db()).execute(sql, params)


@contextmanager
def transaction():
    """All-or-nothing block for changes that touch several tables.

        with transaction() as db:
            db.execute("INSERT INTO customer_orders ...")
            db.execute("INSERT INTO order_items ...")
        # saved together here; if any line raises an error, NOTHING is saved.

    Do not nest one transaction() inside another.
    """
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    else:
        db.execute("COMMIT")


# ---------------------------------------------------------------------
# Creating / backing up the database
# ---------------------------------------------------------------------
def _read_sql(path):
    return path.read_text(encoding="utf-8")


def _hash_demo_passwords(conn):
    """Replace the seed placeholder with real password hashes."""
    rows = conn.execute(
        "SELECT user_id, username FROM users WHERE password_hash = ?",
        (PASSWORD_PLACEHOLDER,),
    ).fetchall()
    for row in rows:
        password = DEMO_PASSWORDS.get(row["username"].lower(), "ChangeMe123")
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE user_id = ?",
            (generate_password_hash(password), row["user_id"]),
        )


def _migrate_db(conn):
    """Safely upgrade an existing database to the latest schema and role accounts."""
    batch_cols = {r[1] for r in conn.execute("PRAGMA table_info(production_batches)").fetchall()}
    if "wastage_quantity" not in batch_cols:
        conn.execute("ALTER TABLE production_batches ADD COLUMN wastage_quantity REAL NOT NULL DEFAULT 0 CHECK (wastage_quantity >= 0)")

    users_sql_row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
    ).fetchone()
    users_sql = users_sql_row[0] if users_sql_row else ""
    if "'salesman'" not in users_sql or "'factory_admin'" not in users_sql:
        old_users = conn.execute("SELECT * FROM users").fetchall()
        role_map = {
            "admin": "owner",
            "manager": "factory_admin",
            "operator": "production_supervisor",
            "inspector": "accountant",
        }
        demo_upgrade = {
            "admin": ("owner@tracebite.com", "Owner", "owner"),
            "manager": ("factoryadmin@tracebite.com", "Factory Admin", "factory_admin"),
            "operator": ("productionsupervisor@tracebite.com", "Production Supervisor", "production_supervisor"),
            "inspector": ("accountant@tracebite.com", "Accountant / Auditor", "accountant"),
        }
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("""
                CREATE TABLE users_new (
                    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                    username      TEXT    NOT NULL UNIQUE,
                    full_name     TEXT    NOT NULL,
                    password_hash TEXT    NOT NULL,
                    role          TEXT    NOT NULL DEFAULT 'salesman'
                                  CHECK (role IN ('salesman','factory_admin','production_supervisor','accountant','owner')),
                    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
                    is_demo       INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1)),
                    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
                )
            """)
            for u in old_users:
                uname = u["username"].lower()
                if uname in demo_upgrade:
                    new_uname, new_name, new_role = demo_upgrade[uname]
                    pw_hash = generate_password_hash(DEMO_PASSWORDS[new_uname])
                else:
                    new_uname = u["username"]
                    new_name = u["full_name"]
                    new_role = role_map.get(u["role"], "salesman")
                    pw_hash = u["password_hash"]
                conn.execute(
                    """INSERT INTO users_new (user_id, username, full_name, password_hash, role, is_active, is_demo, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (u["user_id"], new_uname, new_name, pw_hash, new_role, u["is_active"], u["is_demo"], u["created_at"]),
                )
            conn.execute("DROP TABLE users")
            conn.execute("ALTER TABLE users_new RENAME TO users")

            # Ensure all 5 requested accounts exist
            required_accounts = [
                ("owner@tracebite.com", "Owner", "owner"),
                ("factoryadmin@tracebite.com", "Factory Admin", "factory_admin"),
                ("productionsupervisor@tracebite.com", "Production Supervisor", "production_supervisor"),
                ("accountant@tracebite.com", "Accountant / Auditor", "accountant"),
                ("salesman@tracebite.com", "Salesman", "salesman"),
            ]
            for email, full_name, role in required_accounts:
                exists = conn.execute("SELECT user_id FROM users WHERE LOWER(username) = ?", (email,)).fetchone()
                if not exists:
                    conn.execute(
                        "INSERT INTO users (username, full_name, password_hash, role, is_active, is_demo) VALUES (?, ?, ?, ?, 1, 1)",
                        (email, full_name, generate_password_hash(DEMO_PASSWORDS[email]), role),
                    )
            salesman_row = conn.execute("SELECT user_id FROM users WHERE LOWER(username) = 'salesman@tracebite.com'").fetchone()
            if salesman_row:
                conn.execute(
                    "UPDATE customer_orders SET created_by = ? WHERE is_demo = 1 AND order_id IN (1, 2, 3, 4, 6)",
                    (salesman_row[0],),
                )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON;")


def init_db():
    """Create the database if needed. Returns a short status message.

    * Database file missing -> create it, run schema.sql, run seed.sql.
    * Database file exists  -> run schema.sql and safe migrations.
    """
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    is_new = not DATABASE_PATH.exists()

    conn = get_connection()
    try:
        conn.executescript(_read_sql(SCHEMA_PATH))
        if is_new:
            conn.executescript(_read_sql(SEED_PATH))
            _hash_demo_passwords(conn)
        else:
            _migrate_db(conn)
    except Exception:
        conn.close()
        if is_new and DATABASE_PATH.exists():
            DATABASE_PATH.unlink()  # do not leave a half-built database
        raise
    else:
        conn.close()

    return ("Created tracebite.db with demo data." if is_new
            else "tracebite.db already exists - data left untouched.")


def backup_db():
    """Copy tracebite.db to database/backups/tracebite_YYYYMMDD_HHMMSS.db."""
    if not DATABASE_PATH.exists():
        raise FileNotFoundError("tracebite.db does not exist yet.")
    backup_dir = DATABASE_PATH.parent / "backups"
    backup_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"tracebite_{stamp}.db"
    # sqlite3's backup API gives a safe copy even if the file is open.
    src = sqlite3.connect(DATABASE_PATH)
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    return target


def reset_db():
    """Backup, delete and rebuild the database with fresh demo data."""
    if DATABASE_PATH.exists():
        backup = backup_db()
        print(f"Backup saved: {backup}")
        DATABASE_PATH.unlink()
    return init_db()


if __name__ == "__main__":
    args = sys.argv[1:]
    try:
        if "--reset" in args:
            answer = input("This DELETES all current data and reloads demo data. Type YES to continue: ")
            if answer.strip() == "YES":
                print(reset_db())
            else:
                print("Cancelled.")
        elif "--backup" in args:
            print(f"Backup saved: {backup_db()}")
        else:
            print(init_db())
        print(f"Database file: {DATABASE_PATH}")
    except PermissionError:
        print("Could not change tracebite.db - close it in VS Code / stop Flask first, then retry.")
        sys.exit(1)
