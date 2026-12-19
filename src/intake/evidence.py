"""Step 3 evidence: the "no third-party record" flag and receipt photo upload.

A cash row is flagged NO_THIRD_PARTY_RECORD until a note or a receipt photo is attached.
The flag is derived, not stored: a cash transaction with no 'present' evidence row is
flagged. Every attachment writes an evidence row and an audit entry.
"""
import re
import uuid
from pathlib import Path

from src import db

NO_THIRD_PARTY_RECORD = "no third-party record"
RECEIPT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "receipts"
ALLOWED_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf")
MAX_RECEIPT_BYTES = 10 * 1024 * 1024  # an upload size cap, not a tax figure


class EvidenceError(ValueError):
    """An attachment was refused (unknown transaction, bad file type, empty, too big)."""


def _require_transaction(conn, tx_id):
    tx = db.get_transaction(conn, tx_id)
    if tx is None:
        raise EvidenceError("unknown transaction: %r" % (tx_id,))
    return tx


def has_third_party_record(conn, tx_id):
    """True when a note or receipt photo is attached to the transaction."""
    return any(e["status"] == "present" for e in db.get_evidence(conn, tx_id))


def flags_for(conn, tx_id):
    """Flags for one transaction. Only cash rows can carry NO_THIRD_PARTY_RECORD."""
    tx = _require_transaction(conn, tx_id)
    if tx["source"] == "cash" and not has_third_party_record(conn, tx_id):
        return [NO_THIRD_PARTY_RECORD]
    return []


NO_RECEIPT = "no receipt"


def mark_missing(conn, tx_id, actor="agent", label=NO_THIRD_PARTY_RECORD):
    """Record that a row has no note, photo or receipt yet (evidence status 'missing')."""
    return db.insert_evidence(
        conn, {"transaction_id": tx_id, "file_or_note": label, "status": "missing"},
        actor=actor)


def record_receipt_reference(conn, tx_id, name, actor="agent"):
    """Attach a receipt that the feed names (a simulated photo file name in the prototype)."""
    return db.insert_evidence(
        conn, {"transaction_id": tx_id, "file_or_note": "receipt: " + name,
               "status": "present"}, actor=actor)


def record_feed_evidence(conn, tx, actor="agent"):
    """Create the evidence rows for one newly inserted, normalized transaction.

    A receipt reference or a note counts as present evidence. With neither, a cash row is
    marked 'no third-party record' and an expense is marked 'no receipt'. Sales from the
    bank need no receipt, so they get no evidence row.
    """
    attached = False
    if tx.get("receipt"):
        record_receipt_reference(conn, tx["id"], tx["receipt"], actor)
        attached = True
    if tx.get("note"):
        attach_note(conn, tx["id"], tx["note"], actor)
        attached = True
    if attached:
        return
    if tx["source"] == "cash":
        mark_missing(conn, tx["id"], actor)
    elif tx["direction"] == "out":
        mark_missing(conn, tx["id"], actor, label=NO_RECEIPT)


def lacks_receipt(conn, tx_id):
    """True for an expense (money out) that has no note or receipt attached."""
    tx = _require_transaction(conn, tx_id)
    return tx["direction"] == "out" and not has_third_party_record(conn, tx_id)


def attach_note(conn, tx_id, note, actor="owner"):
    _require_transaction(conn, tx_id)
    text = (note or "").strip()
    if not text:
        raise EvidenceError("a note cannot be blank")
    return db.insert_evidence(
        conn, {"transaction_id": tx_id, "file_or_note": "note: " + text,
               "status": "present"}, actor=actor)


def _safe_stem(name):
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(name).stem).strip("_")
    return stem[:40] or "receipt"


def attach_receipt(conn, tx_id, filename, data, actor="owner", receipt_dir=RECEIPT_DIR):
    """Save an uploaded receipt photo under receipt_dir and attach it as evidence.

    The stored name is generated (transaction id + random suffix), never the uploaded
    path, so an upload cannot write outside receipt_dir. Returns the stored path.
    """
    _require_transaction(conn, tx_id)
    extension = Path(filename or "").suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise EvidenceError("unsupported file type %r; allowed: %s"
                            % (extension, ", ".join(ALLOWED_EXTENSIONS)))
    if not data:
        raise EvidenceError("the uploaded file is empty")
    if len(data) > MAX_RECEIPT_BYTES:
        raise EvidenceError("the uploaded file is larger than %d bytes" % MAX_RECEIPT_BYTES)
    folder = Path(receipt_dir)
    folder.mkdir(parents=True, exist_ok=True)
    stored = "%s_%s_%s%s" % (_safe_stem(tx_id), _safe_stem(filename), uuid.uuid4().hex[:8],
                             extension)
    path = folder / stored
    path.write_bytes(data)
    db.insert_evidence(
        conn, {"transaction_id": tx_id, "file_or_note": "receipt: " + stored,
               "status": "present"}, actor=actor)
    return str(path)
