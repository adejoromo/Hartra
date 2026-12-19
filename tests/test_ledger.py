"""Step 1 tests: ledger insert and read, matching audit entries, append-only audit log.

Run from the project root:  python -m unittest tests.test_ledger -v
"""
import inspect
import json
import re
import sqlite3
import threading
import unittest
from pathlib import Path

from src import db
from src.db import ledger

TX = {
    "id": "T001", "date": "2026-01-05", "amount_kobo": 1500000, "direction": "in",
    "narration": "bread order", "counterparty": "Test Customer", "source": "bank",
}


def make_conn():
    conn = db.connect(":memory:")
    db.init_db(conn)
    return conn


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_conn()

    def tearDown(self):
        self.conn.close()

    def test_connection_can_be_used_and_closed_from_another_worker_thread(self):
        conn = make_conn()
        results, errors = [], []

        def use_and_close():
            try:
                results.append(conn.execute("SELECT 1").fetchone()[0])
                conn.close()
            except Exception as err:
                errors.append(err)

        worker = threading.Thread(target=use_and_close)
        worker.start()
        worker.join()
        self.assertEqual(results, [1])
        self.assertEqual(errors, [])

    def test_insert_transaction_and_read_back(self):
        db.insert_transaction(self.conn, TX)
        back = db.get_transaction(self.conn, "T001")
        for key, value in TX.items():
            self.assertEqual(back[key], value)
        self.assertIsNone(back["category"])
        self.assertEqual(len(db.list_transactions(self.conn)), 1)

    def test_insert_writes_matching_audit_entry(self):
        db.insert_transaction(self.conn, TX, actor="agent")
        entries = db.get_audit_log(self.conn)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["actor"], "agent")
        self.assertEqual(entry["action"], "transaction.insert")
        self.assertIsNone(entry["before"])
        after = json.loads(entry["after"])
        for key, value in TX.items():
            self.assertEqual(after[key], value)
        self.assertRegex(entry["timestamp"], r"^\d{4}-\d{2}-\d{2}T")

    def test_every_ledger_write_writes_an_audit_entry(self):
        db.insert_transaction(self.conn, TX)
        db.insert_evidence(self.conn, {"transaction_id": "T001", "status": "missing"})
        db.insert_rule(self.conn, {
            "id": "R-test", "rule_no": 10, "title": "t", "text": "t", "quote": "q",
            "source_file": "f.md", "section": "s.31", "effective_date": "not stated",
            "version": "v1", "status": "needs confirmation", "confirm_with": "office",
        })
        db.insert_assessment(self.conn, {
            "period": "2026-Q1", "turnover_kobo": 1, "fixed_assets_kobo": 0,
            "estimated_tax_kobo": None, "rules_used": ["R-test"],
        })
        actions = [e["action"] for e in db.get_audit_log(self.conn)]
        self.assertEqual(actions, [
            "transaction.insert", "evidence.insert", "rule.insert", "assessment.insert",
        ])

    def test_failed_insert_leaves_no_audit_entry(self):
        db.insert_transaction(self.conn, TX)
        with self.assertRaises(sqlite3.IntegrityError):
            db.insert_transaction(self.conn, TX)
        self.assertEqual(len(db.get_audit_log(self.conn)), 1)

    def test_evidence_roundtrip_and_constraints(self):
        db.insert_transaction(self.conn, TX)
        db.insert_evidence(self.conn, {"transaction_id": "T001", "status": "missing"})
        db.insert_evidence(self.conn, {
            "transaction_id": "T001", "file_or_note": "receipt_T001.jpg", "status": "present",
        })
        self.assertEqual([e["status"] for e in db.get_evidence(self.conn, "T001")],
                         ["missing", "present"])
        with self.assertRaises(sqlite3.IntegrityError):
            db.insert_evidence(self.conn, {"transaction_id": "T001", "status": "present"})
        with self.assertRaises(sqlite3.IntegrityError):
            db.insert_evidence(self.conn, {"transaction_id": "NOPE", "status": "missing"})

    def test_bad_transaction_values_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            db.insert_transaction(self.conn, dict(TX, id="T2", amount_kobo=-1))
        with self.assertRaises(sqlite3.IntegrityError):
            db.insert_transaction(self.conn, dict(TX, id="T3", source="crypto"))
        self.assertEqual(db.get_audit_log(self.conn), [])

    def test_rule_cannot_be_loaded_as_verified(self):
        rule = {"id": "R1", "title": "t", "text": "t", "status": "verified"}
        with self.assertRaises(ValueError):
            db.insert_rule(self.conn, rule)
        self.assertIsNone(db.get_rule(self.conn, "R1"))
        self.assertEqual(db.get_audit_log(self.conn), [])


class AuditLogAppendOnlyTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_conn()
        db.insert_transaction(self.conn, TX)
        db.append_audit(self.conn, "owner", "owner.answer", None, {"q": "x"})
        self.before = db.get_audit_log(self.conn)

    def tearDown(self):
        self.conn.close()

    def assertUnchanged(self):
        self.assertEqual(db.get_audit_log(self.conn), self.before)

    def test_update_is_blocked(self):
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("UPDATE audit_log SET action = 'tampered'")
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("UPDATE audit_log SET actor = 'owner' WHERE id = 1")
        self.assertUnchanged()

    def test_delete_is_blocked(self):
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("DELETE FROM audit_log WHERE id = 1")
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("DELETE FROM audit_log")
        self.assertUnchanged()

    def test_replace_over_existing_row_is_blocked(self):
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute(
                "INSERT OR REPLACE INTO audit_log (id, timestamp, actor, action)"
                " VALUES (1, 'x', 'agent', 'overwritten')"
            )
        self.assertUnchanged()

    def test_actor_must_be_owner_agent_or_auditor(self):
        with self.assertRaises(sqlite3.IntegrityError):
            db.append_audit(self.conn, "stranger", "x")
        self.assertUnchanged()

    def test_no_function_in_the_code_can_modify_or_delete_audit_rows(self):
        """Every public db function, and every write statement in src/, is checked."""
        public = [n for n, f in inspect.getmembers(db, inspect.isfunction)]
        audit_funcs = [n for n in public if "audit" in n]
        self.assertEqual(sorted(audit_funcs), ["append_audit", "get_audit_log"])
        for name in public:
            self.assertFalse(re.search(r"(update|delete|remove|edit|purge|truncate)", name),
                             "unexpected mutator: " + name)

        src_root = Path(ledger.__file__).resolve().parent.parent
        forbidden = re.compile(
            r"(UPDATE\s+audit_log|DELETE\s+FROM\s+audit_log"
            r"|DROP\s+TABLE\s+(IF\s+EXISTS\s+)?audit_log|REPLACE\s+INTO\s+audit_log)",
            re.IGNORECASE,
        )
        for path in src_root.rglob("*.py"):
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "RAISE(ABORT" in line or "append-only" in line:
                    continue
                self.assertIsNone(forbidden.search(line), "%s:%d %s" % (path, lineno, line))


if __name__ == "__main__":
    unittest.main()
