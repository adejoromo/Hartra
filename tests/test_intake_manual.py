"""Step 3 tests for manual cash entry and receipt photo upload.

Run from the project root:  py -m unittest tests.test_intake_manual -v
"""
import tempfile
import unittest
from pathlib import Path

from src import db
from src.intake import (
    NO_THIRD_PARTY_RECORD, NormalizationError, add_cash_sale, attach_note, attach_receipt,
    flags_for,
)
from src.intake.evidence import EvidenceError


class ManualCashTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        self.receipts = tempfile.mkdtemp()

    def test_cash_sale_is_flagged_until_note_or_photo(self):
        made = add_cash_sale(self.conn, "2026-03-01", "12,500.50", narration="cake",
                             receipt_dir=self.receipts)
        self.assertEqual(made["flags"], [NO_THIRD_PARTY_RECORD])
        tx = db.get_transaction(self.conn, made["id"])
        self.assertEqual((tx["source"], tx["direction"], tx["amount_kobo"]),
                         ("cash", "in", 1250050))
        attach_note(self.conn, made["id"], "weekly cash book, page 3")
        self.assertEqual(flags_for(self.conn, made["id"]), [])

    def test_receipt_photo_clears_the_flag(self):
        made = add_cash_sale(self.conn, "2026-03-02", 4000, receipt_dir=self.receipts)
        path = attach_receipt(self.conn, made["id"], "../../evil name.JPG", b"\xff\xd8data",
                              receipt_dir=self.receipts)
        self.assertTrue(Path(path).exists())
        self.assertEqual(Path(path).parent, Path(self.receipts))
        self.assertEqual(flags_for(self.conn, made["id"]), [])

    def test_cash_sale_with_note_is_not_flagged(self):
        made = add_cash_sale(self.conn, "2026-03-03", 900, note="sold to school",
                             receipt_dir=self.receipts)
        self.assertEqual(made["flags"], [])

    def test_cash_sale_with_photo_is_not_flagged(self):
        made = add_cash_sale(self.conn, "2026-03-03", 900, receipt_name="r.png",
                             receipt_bytes=b"\x89PNG", receipt_dir=self.receipts)
        self.assertEqual(made["flags"], [])

    def test_bad_uploads_and_notes_refused(self):
        made = add_cash_sale(self.conn, "2026-03-04", 100, receipt_dir=self.receipts)
        with self.assertRaises(EvidenceError):
            attach_receipt(self.conn, made["id"], "x.exe", b"data", receipt_dir=self.receipts)
        with self.assertRaises(EvidenceError):
            attach_receipt(self.conn, made["id"], "x.jpg", b"", receipt_dir=self.receipts)
        with self.assertRaises(EvidenceError):
            attach_receipt(self.conn, "nope", "x.jpg", b"d", receipt_dir=self.receipts)
        with self.assertRaises(EvidenceError):
            attach_note(self.conn, made["id"], "   ")
        self.assertEqual(flags_for(self.conn, made["id"]), [NO_THIRD_PARTY_RECORD])

    def test_bad_amount_or_date_not_stored(self):
        with self.assertRaises(NormalizationError):
            add_cash_sale(self.conn, "2026-03-05", "-10")
        with self.assertRaises(NormalizationError):
            add_cash_sale(self.conn, "yesterday", 10)
        self.assertEqual(db.list_transactions(self.conn), [])

    def test_every_manual_write_is_audited(self):
        made = add_cash_sale(self.conn, "2026-03-06", 500, note="n", receipt_dir=self.receipts)
        actions = [e["action"] for e in db.get_audit_log(self.conn)]
        self.assertEqual(actions, ["transaction.insert", "evidence.insert"])
        self.assertEqual(flags_for(self.conn, made["id"]), [])


if __name__ == "__main__":
    unittest.main()
