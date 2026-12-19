"""Hartra Step 2: the rule library.

Loads data/rules_seed.json into the rules table. Gaps (rules not found in source texts)
are never loaded: they have no quote and no source, so they cannot be cited. They are
listed by list_gaps(). JSON extraction summaries remain marked as partial and unverified.

Nothing here sets a rule to 'verified'. Only the owner does that, after checking the PDF.
The targeted Nigeria Tax Act No. 7 extraction now supplies rules 1, 8, 9 and 12.
Rule 13 remains a gap because the extraction found no cash-payment deduction rule.
"""
import json
import re
from pathlib import Path

from src.db import ledger as db

SEED = Path(__file__).resolve().parent.parent.parent / "data" / "rules_seed.json"
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REQUIRED_FOR_LOAD = ("quote", "source_file", "section", "effective_date", "version")


def read_seed(path=SEED):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def seed_entries(seed):
    return list(seed["entries"]) + list(seed.get("supplemental_entries", []))


def list_gaps(seed=None):
    """Rules on the scope list that the source texts do not contain."""
    seed = seed or read_seed()
    return [
        {"id": e["id"], "rule_no": e["rule_no"], "title": e["title"],
         "reason": e.get("gap_reason")}
        for e in seed["entries"] if e["status"] == "gap"
    ]


def _full_text(entry):
    """Plain-language text, with partial coverage and scope limits stated, not hidden."""
    text = entry["text"]
    if entry.get("coverage") == "partial" and entry.get("missing"):
        text += " Partial coverage: " + entry["missing"]
    if entry.get("scope_note"):
        text += " Scope: " + entry["scope_note"]
    return text


def rule_row(entry):
    """Map one seed entry to a rules-table row. Raises ValueError if it cannot be cited."""
    if entry["status"] == "gap":
        raise ValueError(f"{entry['id']} is a gap and has no source; it is not loaded.")
    if entry["status"] != "needs confirmation":
        raise ValueError(f"{entry['id']} has status {entry['status']!r}; only 'needs confirmation' loads.")
    missing = [f for f in REQUIRED_FOR_LOAD if not entry.get(f)]
    if missing:
        raise ValueError(f"{entry['id']} is missing {missing}")
    if not ISO_DATE.match(entry["effective_date"]):
        raise ValueError(f"{entry['id']} effective_date is not an ISO date: {entry['effective_date']!r}")
    version = entry["version"]
    if entry.get("effective_date_basis"):
        version += " | Date basis: " + entry["effective_date_basis"]
    return {
        "id": entry["id"],
        "rule_no": entry.get("rule_no"),
        "title": entry["title"],
        "text": _full_text(entry),
        "quote": entry["quote"],
        "source_file": entry["source_file"],
        "section": entry["section"],
        "source_url": entry.get("source_url"),
        "effective_date": entry["effective_date"],
        "version": version,
        "status": "needs confirmation",
        "conflict_flag": int(entry.get("conflict_flag") or 0),
        "confirm_with": entry.get("confirm_with"),
    }


def load_rules(conn, seed_path=SEED, actor="agent"):
    """Load every citable seed entry. Safe to run twice: existing ids are skipped."""
    seed = read_seed(seed_path)
    loaded, skipped = [], []
    for entry in seed_entries(seed):
        if entry["status"] == "gap":
            continue
        row = rule_row(entry)
        existing = db.get_rule(conn, row["id"])
        if existing:
            if existing["conflict_flag"] != row["conflict_flag"]:
                db.set_rule_conflict_flag(conn, row["id"], row["conflict_flag"], actor=actor)
            skipped.append(row["id"])
            continue
        db.insert_rule(conn, row, actor=actor)
        loaded.append(row["id"])
    gaps = [g["id"] for g in list_gaps(seed)]
    db.append_audit(conn, actor, "tool.load_rules", None,
                    {"loaded": loaded, "already_present": skipped, "gaps_not_loaded": gaps})
    return {"loaded": loaded, "already_present": skipped, "gaps_not_loaded": gaps}


def list_rules(conn):
    rows = conn.execute(
        "SELECT * FROM rules ORDER BY COALESCE(rule_no, 999), id"
    ).fetchall()
    return [dict(r) for r in rows]
