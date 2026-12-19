"""Step 3 deduplicator: skip transactions whose id is already in the ledger.

An id repeated inside one batch is also skipped after its first appearance, so a duplicate
in the bank feed never reaches the ledger twice.
"""
from src.db import transaction_ids


def split_new(conn, transactions):
    """Return (new, skipped) where `new` keeps the first occurrence of each unseen id."""
    seen = transaction_ids(conn)
    new, skipped = [], []
    for tx in transactions:
        if tx["id"] in seen:
            skipped.append(tx)
        else:
            seen.add(tx["id"])
            new.append(tx)
    return new, skipped
