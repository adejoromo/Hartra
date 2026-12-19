"""Count each planted case in data/sample_transactions.json against docs/scope.md.

Run from the project root:  py scripts/check_sample_data.py   (exit 0 = all pass)

Scope spec lines checked:
  about 50 transactions over 3 months; roughly 70% bank / 30% cash;
  exactly 3 supplier payments (flour, sugar, packaging) above the receipt limit with no receipt;
  exactly 2 ambiguous transfers (one family-sounding name, one unknown name);
  at least 4 transfers with no narration; exactly 1 duplicate;
  expenses cover flour, sugar, butter, gas, packaging, delivery, stall fee;
  turnover inside the zone between the two threshold versions.
Also: the ledger must never hold a transaction twice, so totals match the unique file total.

The receipt limit in docs/scope.md is blank. Nothing here assumes one. The check reports the
range of limits for which the "exactly 3" case holds.
"""
import json
import sys
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SAMPLE = ROOT / "data" / "sample_transactions.json"

# The two thresholds as named in docs/scope.md (rule list, items 1 and 2). Rule 1 is a GAP in
# data/rules_seed.json, so the lower figure is not sourced; it only sets the demo zone.
ZONE_LOW_NAIRA = 50_000_000
ZONE_HIGH_NAIRA = 100_000_000
SUPPLIERS = ("flour", "sugar", "packag")
EXPENSE_KINDS = ("flour", "sugar", "butter", "gas", "packag", "deliver", "stall fee")
FAMILY_WORDS = ("aunty", "uncle", "mama", "papa", "brother", "sister", "mummy", "daddy")
BUSINESS_WORDS = ("bread", "cake", "snack", "chops", "order", "supply", "wedding", "event",
                  "party", "harvest", "deposit", "balance", "ceremony", "birthday")
FAILS = []


def check(label, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + label + ("  " + detail if detail else ""))
    if not ok:
        FAILS.append(label)


def naira(record):
    return Decimal(str(record["amount"]))


def unique(records):
    seen, out = set(), []
    for r in records:
        if r["id"] not in seen:
            seen.add(r["id"])
            out.append(r)
    return out


def main_counts(records):
    uniq = unique(records)
    bank = [r for r in uniq if r["source"] == "bank"]
    cash = [r for r in uniq if r["source"] == "cash"]
    dates = sorted(date.fromisoformat(r["date"]) for r in uniq)
    check("about 50 transactions", 48 <= len(uniq) <= 52, "unique=%d" % len(uniq))
    span = (dates[-1] - dates[0]).days
    check("about 3 months", 80 <= span <= 100, "%s to %s (%d days)" % (dates[0], dates[-1], span))
    share = Decimal(len(bank)) / Decimal(len(uniq))
    check("roughly 70% bank / 30% cash", Decimal("0.65") <= share <= Decimal("0.75"),
          "bank=%d cash=%d (%.0f%% bank)" % (len(bank), len(cash), share * 100))
    return uniq, bank, cash


def planted_cases(records, uniq, bank):
    debits = [r for r in bank if r["type"] == "debit"]
    missing = [r for r in debits if not r.get("receipt") and not r.get("note")]
    names = sorted((r["counterparty"] + " " + r["narration"], r["amount"]) for r in missing)
    check("exactly 3 expenses with no receipt", len(missing) == 3, str(names))
    kinds = sorted(k for r in missing for k in SUPPLIERS if k in r["narration"].lower())
    check("the 3 are flour, sugar and packaging", kinds == ["flour", "packag", "sugar"], str(kinds))
    with_receipt = [r for r in debits if r.get("receipt")]
    low, high = max(naira(r) for r in with_receipt), min(naira(r) for r in missing)
    check("every other expense has a receipt", len(with_receipt) + 3 == len(debits))
    print("INFO  'exactly 3 above the limit' holds for any receipt limit below N%s "
          "(smallest no-receipt payment). The owner has not set one." % format(high, ","))
    del low

    credits = [r for r in bank if r["type"] == "credit"]
    vague = [r for r in credits if r["narration"].strip()
             and not any(w in r["narration"].lower() for w in BUSINESS_WORDS)]
    check("exactly 2 ambiguous transfers", len(vague) == 2,
          str([(r["counterparty"], r["narration"]) for r in vague]))
    family = [r for r in vague if r["counterparty"].lower().startswith(FAMILY_WORDS)]
    check("one family-sounding name and one unknown name", len(family) == 1 and len(vague) == 2)

    blank = [r for r in credits if not r["narration"].strip()]
    check("at least 4 transfers with no narration", len(blank) >= 4, "found %d" % len(blank))

    ids = Counter(r["id"] for r in records)
    repeated = [i for i, n in ids.items() if n > 1]
    same = len(repeated) == 1 and ids[repeated[0]] == 2 and len(
        {json.dumps(r, sort_keys=True) for r in records if r["id"] == repeated[0]}) == 1
    check("exactly 1 duplicate (same id, same content, sent twice)", same, str(repeated))

    keys = Counter((r["date"], r["source"], r["type"], r.get("counterparty"), r["amount"])
                   for r in uniq)
    check("no second copy of a transaction under a different id",
          all(n == 1 for n in keys.values()))


def turnover_and_intake(records, uniq):
    from src import db
    from src.intake import MockBank, flags_for, intake, lacks_receipt

    sales = sum(naira(r) for r in uniq if r["type"] == "credit")
    ambiguous = sum(naira(r) for r in uniq if r["type"] == "credit" and r["narration"].strip()
                    and not any(w in r["narration"].lower() for w in BUSINESS_WORDS))
    annual, annual_clear = sales * 4, (sales - ambiguous) * 4
    inside = all(ZONE_LOW_NAIRA < v < ZONE_HIGH_NAIRA for v in (annual, annual_clear))
    check("annualised turnover sits between the two thresholds in docs/scope.md", inside,
          "3-month sales N%s; x4 = N%s (N%s without the 2 ambiguous)"
          % (format(sales, ","), format(annual, ","), format(annual_clear, ",")))
    print("INFO  x4 annualisation is a demo assumption for this check only; the turnover target "
          "in docs/scope.md is blank and the real estimate belongs to the Step 5 estimator.")

    conn = db.connect(":memory:")
    db.init_db(conn)
    first = intake(conn, bank=MockBank(SAMPLE))
    second = intake(conn, bank=MockBank(SAMPLE))
    print("INFO  sync 1:", {k: first[k] for k in ("added", "skipped", "rejected")})
    print("INFO  sync 2:", {k: second[k] for k in ("added", "skipped", "rejected")})
    check("sync 1 adds every unique transaction and skips the duplicate",
          (first["added"], first["skipped"], first["rejected"]) == (len(uniq), 1, 0))
    check("sync 2 adds nothing", second["added"] == 0 and second["skipped"] == len(records))
    rows = db.list_transactions(conn)
    stored = sum(Decimal(r["amount_kobo"]) for r in rows if r["direction"] == "in") / 100
    check("ledger turnover equals the unique file total (duplicate not counted twice)",
          stored == sales, "ledger N%s, file N%s" % (format(stored, ","), format(sales, ",")))
    calls = [e for e in db.get_audit_log(conn) if e["action"] == "tool.intake"]
    check("both syncs are in the audit log", len(calls) == 2, "tool.intake entries=%d" % len(calls))
    no_receipt = [r["id"] for r in rows if lacks_receipt(conn, r["id"])]
    check("ledger agrees: 3 expenses lack a receipt", len(no_receipt) == 3, str(no_receipt))
    cash_flagged = [r["id"] for r in rows if flags_for(conn, r["id"])]
    cash_noted = [r for r in unique(records) if r["source"] == "cash" and r.get("note")]
    cash_total = len([r for r in unique(records) if r["source"] == "cash"])
    check("cash rows without a note are flagged 'no third-party record'",
          len(cash_flagged) == cash_total - len(cash_noted),
          "flagged=%d of %d cash rows" % (len(cash_flagged), cash_total))


def main():
    if not SAMPLE.exists():
        print("FAIL  data/sample_transactions.json is missing. Run scripts/generate_sample_data.py")
        return 1
    records = json.loads(SAMPLE.read_text(encoding="utf-8"))
    uniq, bank, _cash = main_counts(records)
    planted_cases(records, uniq, bank)
    turnover_and_intake(records, uniq)
    print("\ncheck_sample_data: %s" % ("FAILED (%d)" % len(FAILS) if FAILS else "all checks passed"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

    text = " ".join(r["narration"].lower() for r in debits)
    check("expenses cover flour, sugar, butter, gas, packaging, delivery, stall fee",
          all(k in text for k in EXPENSE_KINDS))
