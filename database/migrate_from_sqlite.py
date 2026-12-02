"""
database/migrate_from_sqlite.py
-------------------------------
Generates database/migrate_sqlite_data.sql from the original SQLite database
(database/tracebite.db) and imports the schema and all existing records into
the configured PostgreSQL database.

Run from the project root:
    python database/migrate_from_sqlite.py
"""

import os
import sqlite3
import sys
from pathlib import Path

import dotenv

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
dotenv.load_dotenv(PROJECT_DIR / ".env")


def _configure_libpq():
    pg_bin_env = os.environ.get("PG_BIN_DIR")
    candidates = [Path(pg_bin_env)] if pg_bin_env else sorted(
        Path(r"C:\Program Files\PostgreSQL").glob("*/bin"), reverse=True
    )
    for cand in candidates:
        if (cand / "libpq.dll").exists():
            os.add_dll_directory(str(cand))
            os.environ["PATH"] = str(cand) + os.pathsep + os.environ.get("PATH", "")
            break
    os.environ.setdefault("PSYCOPG_IMPL", "python")


_configure_libpq()
import psycopg  # noqa: E402

SQLITE_PATH = BASE_DIR / "tracebite.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"
MIGRATION_SQL_PATH = BASE_DIR / "migrate_sqlite_data.sql"

TABLE_ORDER = [
    ("settings", None),
    ("users", "user_id"),
    ("customers", "customer_id"),
    ("suppliers", "supplier_id"),
    ("raw_materials", "material_id"),
    ("customer_orders", "order_id"),
    ("order_items", "item_id"),
    ("production_batches", "batch_id"),
    ("batch_materials", "batch_material_id"),
    ("material_transactions", "transaction_id"),
    ("quality_checks", "inspection_id"),
    ("invoices", "invoice_id"),
    ("invoice_items", "invoice_item_id"),
    ("dispatches", "dispatch_id"),
    ("payments", "payment_id"),
    ("alerts", "alert_id"),
    ("audit_logs", "log_id"),
]


def sql_literal(val):
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (int, float)):
        return repr(val)
    text = str(val).replace("'", "''")
    return f"'{text}'"


def generate_migration_sql(sqlite_conn):
    lines = [
        "-- =====================================================================",
        "-- TraceBite - SQLite to PostgreSQL Data Migration Script",
        "-- Generated from database/tracebite.db",
        "-- Run database/schema.sql first, then run this script in pgAdmin/psql.",
        "-- =====================================================================",
        "",
        "BEGIN;",
        "",
        "TRUNCATE TABLE "
        + ", ".join(t for t, _ in reversed(TABLE_ORDER))
        + " RESTART IDENTITY CASCADE;",
        "",
    ]
    sqlite_counts = {}
    for table, pk in TABLE_ORDER:
        cur = sqlite_conn.execute(f"SELECT * FROM {table}" + (f" ORDER BY {pk}" if pk else ""))
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        sqlite_counts[table] = len(rows)
        lines.append(f"-- Table: {table} ({len(rows)} rows)")
        if rows:
            col_list = ", ".join(cols)
            lines.append(f"INSERT INTO {table} ({col_list}) VALUES")
            value_lines = []
            for r in rows:
                vals = ", ".join(sql_literal(v) for v in r)
                value_lines.append(f"  ({vals})")
            lines.append(",\n".join(value_lines) + ";")
        if pk:
            lines.append(
                f"SELECT setval(pg_get_serial_sequence('{table}', '{pk}'), "
                f"COALESCE((SELECT MAX({pk}) FROM {table}), 1), (SELECT COUNT(*) > 0 FROM {table}));"
            )
        lines.append("")
    lines.append("COMMIT;")
    MIGRATION_SQL_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sqlite_counts


def main():
    if not SQLITE_PATH.exists():
        print(f"SQLite file not found: {SQLITE_PATH}")
        return 1

    sconn = sqlite3.connect(SQLITE_PATH)
    try:
        sqlite_counts = generate_migration_sql(sconn)
    finally:
        sconn.close()

    host = os.environ.get("PGHOST", "localhost")
    port = int(os.environ.get("PGPORT", "5432"))
    user = os.environ.get("PGUSER", "postgres")
    password = os.environ.get("PGPASSWORD", "")
    dbname = os.environ.get("PGDATABASE", "tracebite")

    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    migration_sql = MIGRATION_SQL_PATH.read_text(encoding="utf-8")

    with psycopg.connect(host=host, port=port, user=user, password=password, dbname=dbname) as pconn:
        with pconn.cursor() as cur:
            cur.execute(schema_sql)
            cur.execute(migration_sql)
        pconn.commit()

        print(f"Migrated into PostgreSQL database '{dbname}' ({host}:{port}):")
        mismatches = []
        for table, _ in TABLE_ORDER:
            pg_count = pconn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            sq_count = sqlite_counts[table]
            status = "OK" if pg_count == sq_count else "MISMATCH"
            print(f"  {table:24} SQLite={sq_count:4d}  PostgreSQL={pg_count:4d}  [{status}]")
            if pg_count != sq_count:
                mismatches.append(table)

    if mismatches:
        print("Migration count mismatch in:", mismatches)
        return 1
    print(f"SQL script saved: {MIGRATION_SQL_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
