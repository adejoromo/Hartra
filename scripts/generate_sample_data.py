"""Generate data/sample_transactions.json from scripts/sample_rows.py.

Run from the project root:  py scripts/generate_sample_data.py
The output is deterministic. The file stands in for both the bank feed and the owner's
weekly cash book. Receipt references are simulated file names, not real images.
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sample_rows as rows  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "sample_transactions.json"


def bank_records():
    items = []
    for d, who, amount, narration in rows.BANK_SALES + rows.BANK_AMBIGUOUS:
        items.append({"date": d, "type": "credit", "amount": amount, "narration": narration,
                      "counterparty": who, "source": "bank", "has_receipt": None})
    for d, who, amount, narration, has_receipt in rows.EXPENSES:
        items.append({"date": d, "type": "debit", "amount": amount, "narration": narration,
                      "counterparty": who, "source": "bank", "has_receipt": has_receipt})
    items.sort(key=lambda r: (r["date"], r["type"], r["amount"]))
    out = []
    for n, item in enumerate(items, 1):
        rec = {"id": "BNK-%03d" % n, "date": item["date"], "amount": item["amount"],
               "type": item["type"], "narration": item["narration"],
               "counterparty": item["counterparty"], "source": "bank"}
        if item["has_receipt"]:
            rec["receipt"] = "receipt_%s.jpg" % rec["id"]
        out.append(rec)
    return out


def cash_records():
    items = [(d, a, n) for d, a, n in rows.CASH_SPECIAL]
    items += [(d, a, None) for d, a, _ in rows.CASH_WEEKLY]
    notes = {d: n for d, _, n in rows.CASH_WEEKLY}
    items.sort()
    out = []
    for n, (d, amount, narration) in enumerate(items, 1):
        if narration is None:
            narration = "Cash sales, week ending %s" % date.fromisoformat(d).strftime("%d %b")
        rec = {"id": "CSH-%03d" % n, "date": d, "amount": amount, "type": "credit",
               "narration": narration, "source": "cash"}
        if notes.get(d):
            rec["note"] = notes[d]
        out.append(rec)
    return out


def main():
    records = bank_records() + cash_records()
    records.sort(key=lambda r: (r["date"], r["id"]))
    d, who, amount = rows.DUPLICATED
    original = next(r for r in records if (r["date"], r.get("counterparty"), r["amount"])
                    == (d, who, amount))
    records.insert(records.index(original) + 1, dict(original))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(records, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote %s: %d records (%d unique ids)" % (OUT, len(records),
                                                    len({r["id"] for r in records})))


if __name__ == "__main__":
    main()
