"""
database/db.py
--------------
Everything the app needs to talk to PostgreSQL:

  * get_connection()  -> opens a PostgreSQL connection
  * get_db()          -> one shared connection per web request (Flask)
  * query_all/query_one/execute -> small helpers with parameterized SQL
  * transaction()     -> "all or nothing" block for multi-table changes
  * init_db()         -> creates the tables (+ demo data on first run)
  * backup_db()       -> dumps the PostgreSQL database into database/backups/
  * reset_db()        -> backs up and rebuilds the database with fresh demo data

Run it directly from the project folder:

    python database/db.py            # create tables if they do not exist
    python database/db.py --reset    # DELETE everything and reload demo data
    python database/db.py --backup   # save a timestamped SQL backup

Normal startup NEVER overwrites existing data.
"""

import os
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import dotenv
from flask import g
from werkzeug.security import generate_password_hash

# ---------------------------------------------------------------------
# Paths & Environment (.env loaded without overriding existing env vars)
# ---------------------------------------------------------------------
DATABASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = DATABASE_DIR.parent
DATABASE_PATH = DATABASE_DIR / "tracebite.db"  # legacy reference path
SCHEMA_PATH = DATABASE_DIR / "schema.sql"
SEED_PATH = DATABASE_DIR / "seed.sql"
BACKUP_DIR = DATABASE_DIR / "backups"

dotenv.load_dotenv(PROJECT_DIR / ".env", override=False)


def _find_pg_bin():
    pg_bin_env = os.environ.get("PG_BIN_DIR")
    if pg_bin_env:
        cand = Path(pg_bin_env)
        if (cand / "libpq.dll").exists() or (cand / "pg_dump.exe").exists():
            return cand
    for cand in sorted(Path(r"C:\Program Files\PostgreSQL").glob("*/bin"), reverse=True):
        if (cand / "libpq.dll").exists():
            return cand
    return None


def _configure_libpq():
    pg_bin = _find_pg_bin()
    if pg_bin is not None:
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(str(pg_bin))
        os.environ["PATH"] = str(pg_bin) + os.pathsep + os.environ.get("PATH", "")
    # Use pure-Python psycopg + system libpq.dll if binary wheel is blocked by policy
    os.environ.setdefault("PSYCOPG_IMPL", "python")


try:
    import psycopg  # noqa: E402
except ImportError:
    _configure_libpq()
    import psycopg  # noqa: E402

# Overrideable by tests (tests/_common.py sets PGDATABASE to PGTESTDATABASE)
PGHOST = os.environ.get("PGHOST", "localhost")
PGPORT = int(os.environ.get("PGPORT", "5432"))
PGUSER = os.environ.get("PGUSER", "postgres")
PGDATABASE = os.environ.get("PGDATABASE", "tracebite")
PGTESTDATABASE = os.environ.get("PGTESTDATABASE", "tracebite_test")

# Table -> primary key column for cursor.lastrowid compatibility on INSERT
TABLE_PKS = {
    "users": "user_id",
    "customers": "customer_id",
    "suppliers": "supplier_id",
    "raw_materials": "material_id",
    "customer_orders": "order_id",
    "order_items": "item_id",
    "production_batches": "batch_id",
    "batch_materials": "batch_material_id",
    "material_transactions": "transaction_id",
    "quality_checks": "inspection_id",
    "invoices": "invoice_id",
    "invoice_items": "invoice_item_id",
    "dispatches": "dispatch_id",
    "payments": "payment_id",
    "alerts": "alert_id",
    "audit_logs": "log_id",
}

# Role login passwords (hashed before saving).
DEMO_PASSWORDS = {
    "salesman@tracebite.com": "salesman123",
    "factoryadmin@tracebite.com": "factoryadmin123",
    "productionsupervisor@tracebite.com": "productionsupervisor123",
    "accountant@tracebite.com": "accountant123",
    "owner@tracebite.com": "owner123",
}
PASSWORD_PLACEHOLDER = "__SET_BY_APP__"


def get_database_url():
    """Return normalized DATABASE_URL, or an empty string if unset."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if url[:11].lower() == "postgres://":
        url = "postgresql://" + url[11:]
    return url


def get_db_name():
    db_url = get_database_url()
    if db_url:
        name = urlparse(db_url).path.lstrip("/")
        if name:
            return name
    return PGDATABASE


def get_db_display():
    db_url = get_database_url()
    if db_url:
        parsed = urlparse(db_url)
        user = parsed.username or "postgres"
        host = parsed.hostname or "localhost"
        port = parsed.port or 5432
        name = parsed.path.lstrip("/") or get_db_name()
        return f"postgresql://{user}@{host}:{port}/{name}"
    return f"postgresql://{PGUSER}@{PGHOST}:{PGPORT}/{get_db_name()}"


def get_pg_kwargs(dbname=None):
    return {
        "host": PGHOST,
        "port": int(PGPORT),
        "user": PGUSER,
        "password": os.environ.get("PGPASSWORD", ""),
        "dbname": dbname or get_db_name(),
    }


# ---------------------------------------------------------------------
# Row & Cursor Compatibility (index + column-name + dict() + lastrowid)
# ---------------------------------------------------------------------
class PGRow(tuple):
    """Behaves like sqlite3.Row: supports row[0], row['col'], dict(row), and unpacking."""

    def __new__(cls, values, cols):
        obj = super().__new__(cls, values)
        obj._cols = tuple(cols)
        obj._map = dict(zip(cols, values))
        return obj

    def keys(self):
        return self._cols

    def get(self, key, default=None):
        return self._map.get(key, default)

    def __getitem__(self, key):
        if isinstance(key, str):
            return self._map[key]
        return super().__getitem__(key)


def _row_factory(cursor):
    cols = [desc.name for desc in cursor.description] if cursor.description else []

    def make_row(values):
        return PGRow(values, cols)

    return make_row


_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)\b", re.IGNORECASE)
_RETURNING_RE = re.compile(r"\bRETURNING\b", re.IGNORECASE)
_SELECT_VALUES_RE = re.compile(r"\bVALUES\s*\(", re.IGNORECASE)


def _translate_sql(sql, params):
    """Convert sqlite ? / :name placeholders (outside quotes) to psycopg %s / %(name)s."""
    has_q = "?" in sql
    has_named = isinstance(params, dict) and ":" in sql
    if not has_q and not has_named:
        return sql

    out = []
    i = 0
    n = len(sql)
    in_single = False
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
            i += 1
            continue
        if not in_single:
            if ch == "?" and not isinstance(params, dict):
                out.append("%s")
                i += 1
                continue
            if ch == ":" and isinstance(params, dict):
                # Skip PostgreSQL ::type casts
                if i + 1 < n and sql[i + 1] == ":":
                    out.append("::")
                    i += 2
                    continue
                if i > 0 and sql[i - 1] == ":":
                    out.append(":")
                    i += 1
                    continue
                m = re.match(r"([a-zA-Z_][a-zA-Z0-9_]*)", sql[i + 1:])
                if m:
                    name = m.group(1)
                    out.append(f"%({name})s")
                    i += 1 + len(name)
                    continue
        out.append(ch)
        i += 1
    return "".join(out)


class PGCursor:
    """Thin wrapper over a psycopg cursor adding sqlite-style lastrowid support."""

    def __init__(self, cur, lastrowid=None):
        self._cur = cur
        self.lastrowid = lastrowid

    @property
    def rowcount(self):
        return self._cur.rowcount

    @property
    def description(self):
        return self._cur.description

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    def fetchmany(self, size=None):
        return self._cur.fetchmany(size)

    def __iter__(self):
        return iter(self._cur)

    def close(self):
        self._cur.close()


class PGConnection:
    """Thin wrapper over psycopg.Connection matching the app's db.execute() API."""

    def __init__(self, raw_conn):
        self._conn = raw_conn

    def execute(self, sql, params=()):
        sql = _translate_sql(sql, params)
        auto_pk = None
        m = _INSERT_RE.match(sql)
        if m and not _RETURNING_RE.search(sql) and _SELECT_VALUES_RE.search(sql):
            table = m.group(1).lower()
            pk = TABLE_PKS.get(table)
            if pk:
                auto_pk = pk
                sql = sql.rstrip().rstrip(";") + f" RETURNING {pk}"

        cur = self._conn.cursor(row_factory=_row_factory)
        if not params:
            cur.execute(sql)
        else:
            cur.execute(sql, params)

        lastrowid = None
        if auto_pk is not None and cur.description is not None:
            row = cur.fetchone()
            if row is not None:
                lastrowid = row[0]
        return PGCursor(cur, lastrowid=lastrowid)

    def executemany(self, sql, seq_of_params):
        sql = _translate_sql(sql, seq_of_params[0] if seq_of_params else ())
        cur = self._conn.cursor(row_factory=_row_factory)
        cur.executemany(sql, seq_of_params)
        return PGCursor(cur)

    def executescript(self, sql_script):
        with self._conn.cursor() as cur:
            cur.execute(sql_script)

    def transaction(self):
        return self._conn.transaction()

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()


# ---------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------
def get_connection(dbname=None):
    """Open a NEW connection to PostgreSQL with autocommit=True.

    If DATABASE_URL is configured (e.g. on Render), connects using that URL
    (supporting both postgres:// and postgresql://). Otherwise connects to the
    local PostgreSQL server via get_pg_kwargs().

    Single statements outside transaction() save immediately (matching SQLite's
    isolation_level=None). Multi-statement atomic blocks use transaction().
    """
    db_url = get_database_url()
    if db_url and (dbname is None or dbname == get_db_name()):
        raw = psycopg.connect(db_url, autocommit=True)
    else:
        kwargs = get_pg_kwargs(dbname)
        raw = psycopg.connect(**kwargs, autocommit=True)
    return PGConnection(raw)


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
# (%s placeholders) - never build SQL with f-strings.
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
    with db.transaction():
        yield db


# ---------------------------------------------------------------------
# Creating / backing up the database
# ---------------------------------------------------------------------
def _read_sql(path):
    return path.read_text(encoding="utf-8")


def _ensure_database_exists(dbname):
    """Create the target PostgreSQL database if it does not exist yet."""
    kwargs = get_pg_kwargs("postgres")
    with psycopg.connect(**kwargs, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{dbname}"')


def _hash_demo_passwords(conn):
    """Replace the seed placeholder with real password hashes."""
    rows = conn.execute(
        "SELECT user_id, username FROM users WHERE password_hash = %s",
        (PASSWORD_PLACEHOLDER,),
    ).fetchall()
    for row in rows:
        password = DEMO_PASSWORDS.get(row["username"].lower(), "ChangeMe123")
        conn.execute(
            "UPDATE users SET password_hash = %s WHERE user_id = %s",
            (generate_password_hash(password), row["user_id"]),
        )


def _migrate_db(conn):
    """Safely upgrade an existing PostgreSQL database if needed."""
    batch_cols = {
        r[0]
        for r in conn.execute(
            """SELECT column_name FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = 'production_batches'"""
        ).fetchall()
    }
    if "wastage_quantity" not in batch_cols:
        conn.execute(
            "ALTER TABLE production_batches ADD COLUMN wastage_quantity DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (wastage_quantity >= 0)"
        )
    _hash_demo_passwords(conn)


def init_db():
    """Create tables if needed. Returns a short status message.

    * Database has no tables yet -> run schema.sql, run seed.sql, hash passwords.
    * Database already populated -> run schema.sql (IF NOT EXISTS) and safe migrations.
    """
    db_url = get_database_url()
    dbname = get_db_name()
    if not db_url:
        _ensure_database_exists(dbname)

    conn = get_connection(None if db_url else dbname)
    try:
        has_users = conn.execute(
            """SELECT EXISTS (
                   SELECT 1 FROM information_schema.tables
                   WHERE table_schema = 'public' AND table_name = 'users'
               )"""
        ).fetchone()[0]
        is_empty = True
        if has_users:
            is_empty = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0

        conn.executescript(_read_sql(SCHEMA_PATH))
        if not has_users or is_empty:
            conn.executescript(_read_sql(SEED_PATH))
            _hash_demo_passwords(conn)
            is_new = True
        else:
            _migrate_db(conn)
            is_new = False
    finally:
        conn.close()

    return (
        f"Initialized PostgreSQL database '{dbname}' with demo data."
        if is_new
        else f"PostgreSQL database '{dbname}' already exists - data left untouched."
    )


def backup_db():
    """Dump the PostgreSQL database to database/backups/tracebite_YYYYMMDD_HHMMSS.sql."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BACKUP_DIR / f"tracebite_{stamp}.sql"

    pg_bin = _find_pg_bin()
    pg_dump = str(pg_bin / "pg_dump.exe") if pg_bin and (pg_bin / "pg_dump.exe").exists() else "pg_dump"
    env = os.environ.copy()
    db_url = get_database_url()
    if db_url:
        cmd = [pg_dump, "--dbname", db_url, "--clean", "--if-exists", "-f", str(target)]
    else:
        env["PGPASSWORD"] = os.environ.get("PGPASSWORD", "")
        cmd = [
            pg_dump,
            "-h", PGHOST,
            "-p", str(PGPORT),
            "-U", PGUSER,
            "-d", get_db_name(),
            "--clean",
            "--if-exists",
            "-f", str(target),
        ]
    res = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"pg_dump failed: {res.stderr.strip()}")
    return target


def reset_db():
    """Backup, clear public schema, and rebuild the database with fresh demo data."""
    db_url = get_database_url()
    dbname = get_db_name()
    if not db_url:
        _ensure_database_exists(dbname)
    conn = get_connection(None if db_url else dbname)
    try:
        has_tables = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public')"
        ).fetchone()[0]
        if has_tables:
            try:
                backup = backup_db()
                print(f"Backup saved: {backup}")
            except Exception as exc:
                print(f"Backup skipped: {exc}")
        conn.executescript("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    finally:
        conn.close()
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
        print(f"Database: {get_db_display()}")
    except Exception as exc:
        print(f"Database operation failed: {exc}")
        sys.exit(1)
