"""Step 5 check: the demo data lands on 'confirm with the tax office', and changing one
amount changes the estimate.

Uses an in-memory database and a deterministic stand-in for the labeler, so the numbers do
not depend on the live model. Run from the project root:  py scripts/check_estimate.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import db  # noqa: E402
from src.categorize import categorizer as cz  # noqa: E402
from src.categorize.model import StubModel  # noqa: E402
from src.estimator import estimator as est  # noqa: E402
from src.intake.tool import intake  # noqa: E402
from src.rules import library as lib  # noqa: E402
from src.rules.lookup import lookup_rules  # noqa: E402

failures = []


def check(ok, name, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"  {detail}" if detail else ""))
    if not ok:
        failures.append(name)


EXPENSE_WORDS = {"flour": "flour", "sugar": "sugar", "butter": "butter", "gas": "gas",
                 "packag": "packaging", "deliver": "delivery", "stall": "stall_fee"}


def label(_system, user):
    rows = json.loads(user.split("\n", 1)[1])
    out = []
    for r in rows:
        text = (r["narration"] + " " + r["counterparty"]).lower()
        if r["direction"] == "out":
            cat = next((c for w, c in EXPENSE_WORDS.items() if w in text), "other_expense")
            out.append({"id": r["id"], "category": cat, "reason": "keyword", "confidence": 0.9})
        elif not r["narration"].strip() or r["narration"].strip().upper() == "TRF" \
                or r["counterparty"] in ("Aunty Funke O.", "ZX Holdings"):
            out.append({"id": r["id"], "category": "unclear", "reason": "unclear", "confidence": 0.2})
        else:
            out.append({"id": r["id"], "category": "sale", "reason": "customer payment",
                        "confidence": 0.9})
    return json.dumps(out)


conn = db.connect(":memory:")
db.init_db(conn)
lib.load_rules(conn)
intake(conn)
cz.categorize(conn, StubModel([label, label]))
out = est.estimate(conn, fixed_assets_kobo=None)
naira = lambda k: "N{:,.2f}".format(k / 100)  # noqa: E731

print("INFO  period:", out["period"])
print("INFO  turnover:", naira(out["turnover_kobo"]), "| pending owner answers:",
      naira(out["turnover_pending_owner_answers_kobo"]))
print("INFO  annualised:", naira(out["annualised_turnover_kobo"]), "to",
      naira(out["annualised_turnover_if_pending_are_sales_kobo"]))
print("INFO  expenses:", naira(out["expenses_kobo"]), "| net position:", naira(out["net_position_kobo"]))
print("INFO  completeness:", out["completeness"]["score"], "/ 100;",
      out["completeness"]["items_needing_attention"], "of", out["completeness"]["items_total"],
      "items need attention")
print("INFO  reasons:")
for r in out["threshold"]["reasons"]:
    print("        -", r)

check(out["threshold"]["state"] == est.CONFIRM, "demo data gives 'confirm with the tax office'",
      out["threshold"]["state"])
check(out["estimated_tax_kobo"] is None,
      "no company income-tax amount is calculated from the VAT rule")
check(out["turnover_kobo"] == sum(t["amount_kobo"] for t in db.list_transactions(conn)
                                  if t["direction"] == "in" and t["category"] == "sale"),
      "turnover equals the sum of the ledger's labeled sales")

target = next(t for t in db.list_transactions(conn) if t["direction"] == "out"
              and t["category"] in est.EXPENSE_SET)
conn.execute("UPDATE transactions SET amount_kobo = amount_kobo + 100000 WHERE id = ?",
             (target["id"],))
after = est.estimate(conn, fixed_assets_kobo=None, save=False)
check(after["expenses_kobo"] == out["expenses_kobo"] + 100000
      and after["net_position_kobo"] == out["net_position_kobo"] - 100000,
      "adding N1,000 to one expense moves expenses up and net position down by exactly N1,000",
      f"{target['id']}")

tool = lookup_rules(conn, topic="small_business")
check(all(r["quote"] and r["source_file"] and r["section"] and r["effective_date"]
          for r in tool["rules"]), "lookup_rules returns citations on every rule")
check([g["rule_no"] for g in tool["gaps"]] == [], "small-business lookup has no unsourced gaps")
check({r["rule_no"] for r in tool["rules"]} & {1, 2} == {1, 2},
      "lookup_rules includes both sourced threshold versions")
check("tool.estimate" in [a["action"] for a in db.get_audit_log(conn)], "estimate is in the audit log")

if failures:
    print(f"\ncheck_estimate: {len(failures)} failure(s)")
    sys.exit(1)
print("\ncheck_estimate: all checks passed")
