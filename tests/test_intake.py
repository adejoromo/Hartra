"""Step 3 tests (use a small fixture file, not the sample data).

Run from the project root:  py -m unittest tests.test_intake -v
"""
import json
import tempfile
import unittest
from pathlib import Path

from src import db
from src.intake import (
    MockBank, NO_THIRD_PARTY_RECORD, NormalizationError, add_cash_sale, attach_note,
    attach_receipt, flags_for, intake, normalize, split_new,
)
from src.intake.evidence import EvidenceError

RAW = [
    {"id": "B1", "date": "2026-01-05", "amount": "15000.00", "type": "credit",
     "narration": "bread order", "counterparty": "Adaeze Stores"},
    {"id": "B2", "date": "2026-02-10", "amount": 2500.5, "type": "debit",
     "narration": "", "counterparty": "Gas Plant"},
    {"id": "C1", "date": "2026-02-11", "amount": 8000, "direction": "in", "source": "cash"},
    {"id": "B1", "date": "2026-01-05", "amount": "15000.00", "type": "credit",
     "narration": "bread order", "counterparty": "Adaeze Stores"},
]


def make_bank(records):
    path = Path(tempfile.mkdtemp()) / "bank.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    return MockBank(path)


def make_conn():
    conn = db.connect(":memory:")
    db.init_db(conn)
    return conn


class NormalizerTests(unittest.TestCase):
    def test_standard_shape_and_kobo(self):
        tx = normalize(RAW[1])
        self.assertEqual(tx["amount_kobo"], 250050)
        self.assertEqual((tx["direction"], tx["source"]), ("out", "bank"))
        self.assertIsNone(tx["narration"])
        self.assertEqual(sorted(tx), sorted([
            "id", "date", "amount_kobo", "direction", "narration", "counterparty",
            "source", "note", "receipt"]))

    def test_amounts_use_decimal_not_float(self):
        self.assertEqual(normalize(dict(RAW[0], amount="0.10"))["amount_kobo"], 10)
        self.assertEqual(normalize(dict(RAW[0], amount=19.99))["amount_kobo"], 1999)
        self.assertEqual(normalize(dict(RAW[0], amount="1,250,000"))["amount_kobo"], 125000000)

    def test_bad_records_rejected(self):
        bad = [dict(RAW[0], amount=-5), dict(RAW[0], amount=0), dict(RAW[0], amount="abc"),
               dict(RAW[0], amount="1.005"), dict(RAW[0], date="05/01/2026"),
               dict(RAW[0], date="2026-02-30"), dict(RAW[0], type="sideways"),
               dict(RAW[0], id=""), dict(RAW[0], source="crypto"), "not a dict"]
        for record in bad:
            with self.assertRaises(NormalizationError, msg=repr(record)):
                normalize(record)


class MockBankTests(unittest.TestCase):
    def test_since_filters_by_date(self):
        bank = make_bank(RAW)
        self.assertEqual(len(bank.get_transactions()), 4)
        self.assertEqual(len(bank.get_transactions("2026-02-01")), 2)
        self.assertEqual(bank.get_transactions("2027-01-01"), [])

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            MockBank(Path(tempfile.mkdtemp()) / "nope.json").get_transactions()


class IntakeToolTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_conn()
        self.bank = make_bank(RAW)

    def test_first_sync_adds_and_second_adds_nothing(self):
        first = intake(self.conn, bank=self.bank)
        self.assertEqual((first["added"], first["skipped"], first["rejected"]), (3, 1, 0))
        second = intake(self.conn, bank=self.bank)
        self.assertEqual((second["added"], second["skipped"], second["rejected"]), (0, 4, 0))
        self.assertEqual(len(db.list_transactions(self.conn)), 3)

    def test_both_syncs_are_in_the_audit_log(self):
        intake(self.conn, bank=self.bank)
        intake(self.conn, bank=self.bank)
        log = db.get_audit_log(self.conn)
        calls = [e for e in log if e["action"] == "tool.intake"]
        self.assertEqual(len(calls), 2)
        self.assertEqual(json.loads(calls[0]["after"]), {"added": 3, "skipped": 1, "rejected": 0})
        self.assertEqual(json.loads(calls[1]["after"]), {"added": 0, "skipped": 4, "rejected": 0})
        self.assertEqual(len([e for e in log if e["action"] == "transaction.insert"]), 3)

    def test_bad_record_is_rejected_not_stored(self):
        bank = make_bank(RAW[:1] + [dict(RAW[0], id="X9", amount=-1)])
        result = intake(self.conn, bank=bank)
        self.assertEqual((result["added"], result["rejected"]), (1, 1))
        self.assertIn("X9", result["rejected_detail"][0])
        self.assertIsNone(db.get_transaction(self.conn, "X9"))

    def test_since_limits_the_sync(self):
        self.assertEqual(intake(self.conn, since="2026-02-01", bank=self.bank)["added"], 2)

    def test_cash_row_from_feed_is_flagged(self):
        intake(self.conn, bank=self.bank)
        self.assertEqual(flags_for(self.conn, "C1"), [NO_THIRD_PARTY_RECORD])
        self.assertEqual(flags_for(self.conn, "B1"), [])


class DedupeTests(unittest.TestCase):
    def test_skips_ids_in_ledger_and_repeats_in_batch(self):
        conn = make_conn()
        db.insert_transaction(conn, normalize(RAW[0]))
        batch = [normalize(RAW[0]), normalize(RAW[1]), normalize(RAW[1])]
        new, skipped = split_new(conn, batch)
        self.assertEqual([t["id"] for t in new], ["B2"])
        self.assertEqual(len(skipped), 2)
