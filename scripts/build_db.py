"""Create data/hartra.db: the five stores plus the rule library.

Transactions are not loaded here. Syncing them is a demo action (intake tool, Step 3).
Safe to run more than once: tables use IF NOT EXISTS and loaded rules are skipped.
It never deletes or overwrites anything.

Run from the project root:  py scripts/build_db.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.db import ledger as db  # noqa: E402
from src.rules import library as lib  # noqa: E402

existed = db.DEFAULT_DB.exists()
conn = db.connect()
db.init_db(conn)
result = lib.load_rules(conn, actor="owner")

print(("Updated" if existed else "Created"), db.DEFAULT_DB)
print("rules loaded now:", len(result["loaded"]), "| already present:", len(result["already_present"]))
print("gaps not loaded:", ", ".join(result["gaps_not_loaded"]))
for table in ("transactions", "evidence", "rules", "assessments", "audit_log"):
    count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    print(f"  {table:<13}{count}")
conn.close()
