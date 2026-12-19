"""Step 3 agent tool: intake(since).

Pulls raw records from the bank adapter, normalizes them, skips ids already in the ledger,
inserts the rest, and writes one audit entry for the call. Every inserted row also writes
its own audit entry (see src.db.insert_transaction).

Returns {'added': n, 'skipped': n, 'rejected': n, 'rejected_detail': [...]}.
A record the normalizer cannot read is rejected and reported, never guessed at.
"""
from src import db
from src.intake import evidence
from src.intake.adapter import MockBank
from src.intake.dedupe import split_new
from src.intake.normalizer import NormalizationError, normalize

INTAKE_TOOL = {
    "name": "intake",
    "description": (
        "Sync new transactions from the bank feed into the ledger. Skips transactions "
        "already stored. Returns how many were added, skipped as already present, and "
        "rejected as unreadable. Call this first, before categorizing anything."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "since": {
                "type": "string",
                "description": "Only pull transactions dated on or after this date "
                               "(YYYY-MM-DD). Omit to pull everything.",
            }
        },
        "required": [],
    },
}


def intake(conn, since=None, bank=None, actor="agent"):
    bank = bank if bank is not None else MockBank()
    raw_records = bank.get_transactions(since)

    normalized, rejected = [], []
    for raw in raw_records:
        try:
            normalized.append(normalize(raw))
        except NormalizationError as err:
            rejected.append(str(err))

    new, skipped = split_new(conn, normalized)
    for tx in new:
        db.insert_transaction(conn, tx, actor=actor)
        evidence.record_feed_evidence(conn, tx, actor=actor)

    result = {
        "added": len(new),
        "skipped": len(skipped),
        "rejected": len(rejected),
        "rejected_detail": rejected,
    }
    db.append_audit(
        conn, actor, "tool.intake",
        before={"since": since},
        after={k: result[k] for k in ("added", "skipped", "rejected")},
    )
    return result
