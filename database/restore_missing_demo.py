import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database import db as dbmod  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent
SEED_PATH = BASE_DIR / "seed.sql"

if not SEED_PATH.exists():
    raise FileNotFoundError(f"Seed file not found: {SEED_PATH}")

# Read the existing seed SQL and add ON CONFLICT DO NOTHING to each INSERT
sql = SEED_PATH.read_text(encoding="utf-8")
sql = re.sub(r";(\s*(?:\n--|\nSELECT|\nCOMMIT))", r" ON CONFLICT DO NOTHING;\1", sql)
# Ensure only INSERT statements get ON CONFLICT DO NOTHING (undo on SELECT setval)
sql = re.sub(r"(SELECT\s+setval\([^;]+?)\s+ON CONFLICT DO NOTHING;", r"\1;", sql)

conn = dbmod.get_connection()

try:
    conn.executescript(sql)
    dbmod._hash_demo_passwords(conn)
    print("Restoration script executed against PostgreSQL.")

    rows = conn.execute("""
        SELECT batch_code, product_name, status, quality_status
        FROM production_batches
        ORDER BY batch_id
    """).fetchall()

    print("\nProduction batches:")
    for row in rows:
        print(tuple(row))

except Exception as error:
    print("\nRestoration failed:", error)
    raise

finally:
    conn.close()
