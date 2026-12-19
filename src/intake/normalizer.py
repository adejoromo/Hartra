"""Step 3 normalizer: turn one raw record into the single standard transaction shape.

Standard shape (keys always present):
  id, date (YYYY-MM-DD), amount_kobo (int), direction ('in'/'out'), narration (str or None),
  counterparty (str or None), source ('bank'/'cash'/'receipt_photo'),
  note (str or None), receipt (str or None).
note and receipt are not ledger columns; they become evidence rows (see evidence.py).

Raw input accepted: id, date, amount in naira, direction ('in'/'out') or type
('credit'/'debit'), narration, counterparty, source (default 'bank'), note, receipt.
Amounts go through Decimal, never float math, and must be exact to the kobo.
"""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

SOURCES = ("bank", "cash", "receipt_photo")
DIRECTIONS = {"credit": "in", "in": "in", "debit": "out", "out": "out"}
MAX_ID_LENGTH = 64
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ].*)?$")


class NormalizationError(ValueError):
    """A raw record cannot be turned into a valid transaction."""


def parse_date(value):
    """Return YYYY-MM-DD for an ISO date or datetime string (or a date object)."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = value.strip() if isinstance(value, str) else None
    if not text or not _ISO_DATE.match(text):
        raise NormalizationError("date must look like YYYY-MM-DD, got %r" % (value,))
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        raise NormalizationError("not a real calendar date: %r" % (value,))


def to_kobo(value):
    """Convert a naira amount to integer kobo. Rejects zero, negatives and sub-kobo values."""
    if value is None or isinstance(value, bool):
        raise NormalizationError("amount is missing or not a number: %r" % (value,))
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("\u20a6", "")
    else:
        text = str(value)
    try:
        naira = Decimal(text)
    except InvalidOperation:
        raise NormalizationError("amount is not a number: %r" % (value,))
    if not naira.is_finite():
        raise NormalizationError("amount is not finite: %r" % (value,))
    if naira <= 0:
        raise NormalizationError("amount must be greater than zero: %r" % (value,))
    kobo = naira * 100
    if kobo != kobo.to_integral_value():
        raise NormalizationError("amount has more than 2 decimal places: %r" % (value,))
    return int(kobo)


def _clean(value):
    """Strip text; blank or missing becomes None."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize(raw):
    """Return the standard shape for one raw record, or raise NormalizationError."""
    if not isinstance(raw, dict):
        raise NormalizationError("record is not an object: %r" % (raw,))
    tx_id = _clean(raw.get("id"))
    if not tx_id:
        raise NormalizationError("record has no id")
    if len(tx_id) > MAX_ID_LENGTH:
        raise NormalizationError("id is longer than %d characters" % MAX_ID_LENGTH)
    label = str(raw.get("direction", raw.get("type", ""))).strip().lower()
    if label not in DIRECTIONS:
        raise NormalizationError("%s: direction must be in/out or credit/debit, got %r"
                                 % (tx_id, label))
    source = (_clean(raw.get("source")) or "bank").lower()
    if source not in SOURCES:
        raise NormalizationError("%s: unknown source %r" % (tx_id, source))
    try:
        when = parse_date(raw.get("date"))
        kobo = to_kobo(raw.get("amount"))
    except NormalizationError as err:
        raise NormalizationError("%s: %s" % (tx_id, err))
    return {
        "id": tx_id,
        "date": when,
        "amount_kobo": kobo,
        "direction": DIRECTIONS[label],
        "narration": _clean(raw.get("narration")),
        "counterparty": _clean(raw.get("counterparty")),
        "source": source,
        "note": _clean(raw.get("note")),
        "receipt": _clean(raw.get("receipt")),
    }
