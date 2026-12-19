"""Step 3 bank adapter: one interface, one method, plus the mock bank for the prototype.

Bank data is simulated in the prototype. A real bank adapter would implement the same
get_transactions(since) and the rest of the app would not change.
"""
import json
from abc import ABC, abstractmethod
from pathlib import Path

from src.intake.normalizer import NormalizationError, parse_date

DEFAULT_SAMPLE = Path(__file__).resolve().parent.parent.parent / "data" / "sample_transactions.json"


class BankAdapter(ABC):
    @abstractmethod
    def get_transactions(self, since=None):
        """Return raw transaction records dated on or after `since` (YYYY-MM-DD), or all."""


class MockBank(BankAdapter):
    """Reads simulated transactions from a JSON file (a list of raw records)."""

    def __init__(self, path=DEFAULT_SAMPLE):
        self.path = Path(path)

    def get_transactions(self, since=None):
        if not self.path.exists():
            raise FileNotFoundError("mock bank data not found: %s" % self.path)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("mock bank file must hold a JSON list of records")
        if since is None:
            return list(data)
        cutoff = parse_date(since)
        kept = []
        for raw in data:
            try:
                keep = parse_date(raw["date"]) >= cutoff
            except (NormalizationError, KeyError, TypeError):
                keep = True  # unreadable date: let the normalizer reject and count it
            if keep:
                kept.append(raw)
        return kept


class MultiFileBank(BankAdapter):
    """Several simulated feeds seen as one bank (the sample feed plus released new batches)."""

    def __init__(self, paths):
        self.banks = [MockBank(p) for p in paths]

    def get_transactions(self, since=None):
        records = []
        for bank in self.banks:
            records.extend(bank.get_transactions(since))
        return records
