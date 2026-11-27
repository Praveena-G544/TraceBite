
import sqlite3
from pathlib import Path

# Locate the database and seed file
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tracebite.db"
SEED_PATH = BASE_DIR / "seed.sql"

if not DB_PATH.exists():
    raise FileNotFoundError(f"Database not found: {DB_PATH}")

if not SEED_PATH.exists():
    raise FileNotFoundError(f"Seed file not found: {SEED_PATH}")

# Read the existing seed SQL
sql = SEED_PATH.read_text(encoding="utf-8")

# Make INSERT statements skip existing conflicting records
sql = sql.replace(
    "INSERT INTO",
    "INSERT OR IGNORE INTO"
)

conn = sqlite3.connect(DB_PATH)

try:
    conn.execute("PRAGMA foreign_keys = ON")

    # Execute the seed script
    conn.executescript(sql)

    print("Restoration script executed.")

    # Verify production batches
    rows = conn.execute("""
        SELECT batch_code, product_name, status, quality_status
        FROM production_batches
        ORDER BY batch_id
    """).fetchall()

    print("\nProduction batches:")
    for row in rows:
        print(row)

except Exception as error:
    print("\nRestoration failed:", error)
    raise

finally:
    conn.close()
