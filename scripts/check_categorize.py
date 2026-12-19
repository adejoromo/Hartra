"""Step 4 live check: the real model labels the sample transactions.

Uses an in-memory database (never data/hartra.db). Sends the simulated sample data to the
Anthropic API using ANTHROPIC_API_KEY from the environment.
Run from the project root:  py scripts/check_categorize.py
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import db  # noqa: E402
from src.categorize import categorizer as cz  # noqa: E402
from src.categorize.model import AnthropicModel, ModelUnavailable  # noqa: E402
from src.intake.tool import intake  # noqa: E402

failures = []


def check(ok, name, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"  {detail}" if detail else ""))
    if not ok:
        failures.append(name)


conn = db.connect(":memory:")
db.init_db(conn)
intake(conn)
total = len(db.list_transactions(conn))
try:
    first = cz.categorize(conn, AnthropicModel())
except ModelUnavailable as err:
    print("FAIL  model call failed:", err)
    sys.exit(1)

rows = db.list_transactions(conn)
print("INFO  counts:", {k: v for k, v in first.items() if k != "asked_ids"})
print("INFO  categories:", dict(Counter(r["category"] for r in rows)))
check(all(r["category"] for r in rows), "every transaction has a label or an ask-the-owner flag",
      f"{total} transactions")
check(all(r["category_reason"] for r in rows), "every label has a reason")
check(first["flagged_invalid"] == 0, "no model reply failed validation", f"model_calls={first['model_calls']}")
labeled = [r for r in rows if r["category"] != cz.ASK_OWNER]
check(all(r["confidence"] is not None and r["confidence"] >= cz.CONFIDENCE_THRESHOLD for r in labeled),
      "every auto-label is at or above the confidence cut-off")
ambiguous = [r for r in rows if r["counterparty"] in ("Aunty Funke O.", "ZX Holdings")]
check(all(r["category"] == cz.ASK_OWNER for r in ambiguous),
      "the 2 planted ambiguous transfers are asked, not guessed",
      str([(r["counterparty"], r["category"]) for r in ambiguous]))

# Repeated counterparty reuses the earlier answer, with no new model call.
asked = [r for r in rows if r["category"] == cz.ASK_OWNER and r["counterparty"]]
target = asked[0]
cz.record_owner_answer(conn, target["id"], "sale" if target["direction"] == "in" else "supplier_payment")
again = {"id": "LIVE-NEW", "date": "2026-12-14", "amount_kobo": 50000,
         "direction": target["direction"], "narration": "", "counterparty": target["counterparty"],
         "source": "bank"}
db.insert_transaction(conn, again)
before_calls = first["model_calls"]
second = cz.categorize(conn, AnthropicModel())
check(second["model_calls"] == 0 and second["reused"] >= 1 and
      db.get_transaction(conn, "LIVE-NEW")["category"] != cz.ASK_OWNER,
      "a repeated counterparty reuses the owner's earlier answer without a model call",
      f"counterparty={target['counterparty']!r} {second['reused']} reused")

print("\nStill to ask the owner:")
for r in db.list_transactions(conn):
    if r["category"] == cz.ASK_OWNER:
        print(f"  {r['id']}  {r['counterparty'] or '(blank)':<22} {r['narration'] or '(no narration)':<20} {r['category_reason']}")
if failures:
    print(f"\ncheck_categorize: {len(failures)} failure(s)")
    sys.exit(1)
print("\ncheck_categorize: all checks passed")
