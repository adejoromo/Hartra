"""Step 2 check: the rule library loads into the database and every rule can be cited.

Uses an in-memory database, so it never touches data/hartra.db.
Run from the project root:  py scripts/check_rules_loaded.py
Exit code 0 = all checks passed, 1 = at least one failure.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.db import ledger as db  # noqa: E402
from src.rules import library as lib  # noqa: E402

failures = []


def check(ok, name, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"  {detail}" if detail else ""))
    if not ok:
        failures.append(name)


conn = db.connect(":memory:")
db.init_db(conn)
first = lib.load_rules(conn)
second = lib.load_rules(conn)
rows = lib.list_rules(conn)
gaps = lib.list_gaps()

check(len(first["loaded"]) == 24, "load 1 inserts 24 citable rules", f"loaded={len(first['loaded'])}")
check(second["loaded"] == [], "load 2 inserts nothing", f"already_present={len(second['already_present'])}")
check(sorted(g["rule_no"] for g in gaps) == [13], "rule 13 remains the only gap",
      str([g["rule_no"] for g in gaps]))
stored = {r["rule_no"] for r in rows if r["rule_no"]}
check(not stored & {13}, "rule 13 is not stored as a rule")
check(all(r["status"] == "needs confirmation" for r in rows), "every stored rule is 'needs confirmation'")
check(not any(r["status"] == "verified" for r in rows), "no rule is 'verified'")
check(all(r["quote"] and r["source_file"] and r["section"] for r in rows),
      "every rule has a quote, a source file and a section")
check(all(re.match(r"^\d{4}-\d{2}-\d{2}$", r["effective_date"] or "") for r in rows),
      "every rule has an ISO effective date")
check(all(r["version"] for r in rows), "every rule has a version")
check(all(r["confirm_with"] for r in rows), "every rule names who to confirm with")
actions = [a["action"] for a in db.get_audit_log(conn)]
check(actions.count("rule.insert") == 24 and actions.count("tool.load_rules") == 2,
      "audit log has 24 rule.insert and 2 tool.load_rules entries",
      f"rule.insert={actions.count('rule.insert')} tool.load_rules={actions.count('tool.load_rules')}")
check({r["id"] for r in rows if r["conflict_flag"]} == {"R1", "R2"},
      "both threshold versions retain their conflict flags")

print()
print("Stored rules:")
for r in rows:
    print(f"  {r['id']:>3}  no={str(r['rule_no'] or '-'):>2}  {r['effective_date']}  {r['section'][:60]}")
print("Gaps not loaded (source not found):")
for g in gaps:
    print(f"  {g['id']:>3}  no={g['rule_no']:>2}  {g['title']}")
print()
print("Rule 13 remains a gap because the Act No. 7 extraction reports no cash-payment deduction rule.")

if failures:
    print(f"\ncheck_rules_loaded: {len(failures)} failure(s)")
    sys.exit(1)
print("\ncheck_rules_loaded: all checks passed")
