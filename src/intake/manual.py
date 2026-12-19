"""Step 3 manual entry: the owner records a cash sale by hand.

The cash row is flagged "no third-party record" unless a note or receipt photo is supplied
with it (or attached later through evidence.attach_note / attach_receipt).
"""
import uuid

from src import db
from src.intake import evidence
from src.intake.normalizer import normalize


def add_cash_sale(conn, date, amount, narration=None, counterparty=None, note=None,
                  receipt_name=None, receipt_bytes=None, actor="owner",
                  receipt_dir=evidence.RECEIPT_DIR):
    """Record one cash sale. Returns {'id': ..., 'flags': [...]}.

    amount is in naira (a number or a string such as '12,500.50'). Raises
    NormalizationError for a bad date or amount, EvidenceError for a bad receipt file.
    """
    tx = normalize({
        "id": "cash-" + uuid.uuid4().hex[:10],
        "date": date,
        "amount": amount,
        "direction": "in",
        "source": "cash",
        "narration": narration,
        "counterparty": counterparty,
    })
    db.insert_transaction(conn, {k: tx[k] for k in db.ledger.TX_FIELDS if k in tx}, actor=actor)
    attached = False
    if note and note.strip():
        evidence.attach_note(conn, tx["id"], note, actor=actor)
        attached = True
    if receipt_bytes:
        evidence.attach_receipt(conn, tx["id"], receipt_name, receipt_bytes, actor=actor,
                                receipt_dir=receipt_dir)
        attached = True
    if not attached:
        evidence.mark_missing(conn, tx["id"], actor=actor)
    return {"id": tx["id"], "flags": evidence.flags_for(conn, tx["id"])}
