import copy
import json
import tempfile
import unittest
from pathlib import Path

from src.db import ledger as db
from src.rules import library as lib

GAP_NUMBERS = {13}


class RuleLibraryTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_loads_every_citable_rule_and_no_gap(self):
        result = lib.load_rules(self.conn)
        rows = lib.list_rules(self.conn)
        self.assertEqual(len(rows), 24)  # 19 candidate rules + 5 supporting entries
        self.assertEqual(len(result["loaded"]), 24)
        stored = {r["rule_no"] for r in rows if r["rule_no"]}
        self.assertFalse(stored & GAP_NUMBERS)
        self.assertEqual(set(range(1, 21)) - stored, GAP_NUMBERS)
        self.assertEqual({int(g[1:]) for g in result["gaps_not_loaded"]}, GAP_NUMBERS)

    def test_every_rule_has_source_section_quote_date_version_and_safe_status(self):
        lib.load_rules(self.conn)
        for r in lib.list_rules(self.conn):
            for field in ("quote", "source_file", "section", "effective_date", "version"):
                self.assertTrue(r[field], f"{r['id']} missing {field}")
            self.assertRegex(r["effective_date"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertEqual(r["status"], "needs confirmation")

    def test_second_load_adds_nothing(self):
        lib.load_rules(self.conn)
        again = lib.load_rules(self.conn)
        self.assertEqual(again["loaded"], [])
        self.assertEqual(len(again["already_present"]), 24)
        self.assertEqual(len(lib.list_rules(self.conn)), 24)

    def test_every_insert_is_audited(self):
        lib.load_rules(self.conn)
        actions = [a["action"] for a in db.get_audit_log(self.conn)]
        self.assertEqual(actions.count("rule.insert"), 24)
        self.assertEqual(actions.count("tool.load_rules"), 1)

    def test_partial_and_scope_limits_are_kept_in_the_stored_text(self):
        lib.load_rules(self.conn)
        r5 = db.get_rule(self.conn, "R5")
        self.assertIn("Partial coverage", r5["text"])
        s1 = db.get_rule(self.conn, "S1")
        self.assertIn("not a small-company", s1["text"])

    def test_both_threshold_versions_are_loaded_and_flagged_for_confirmation(self):
        lib.load_rules(self.conn)
        r1 = db.get_rule(self.conn, "R1")
        r2 = db.get_rule(self.conn, "R2")
        self.assertIsNotNone(r1)
        self.assertIsNotNone(r2)
        self.assertEqual((r1["conflict_flag"], r2["conflict_flag"]), (1, 1))

    def test_reload_updates_stale_conflict_flag_and_audits_the_change(self):
        seed = lib.read_seed()
        next(e for e in seed["entries"] if e["id"] == "R2")["conflict_flag"] = 0
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seed.json"
            path.write_text(json.dumps(seed), encoding="utf-8")
            lib.load_rules(self.conn, seed_path=path)
        self.assertEqual(db.get_rule(self.conn, "R2")["conflict_flag"], 0)

        lib.load_rules(self.conn)
        self.assertEqual(db.get_rule(self.conn, "R2")["conflict_flag"], 1)
        actions = [a["action"] for a in db.get_audit_log(self.conn)]
        self.assertEqual(actions.count("rule.conflict_flag.update"), 1)

    def test_gap_is_never_loaded_as_a_rule(self):
        seed = lib.read_seed()
        gap = next(e for e in seed["entries"] if e["status"] == "gap")
        with self.assertRaises(ValueError):
            lib.rule_row(gap)

    def test_verified_or_undated_entries_are_refused(self):
        seed = lib.read_seed()
        good = next(e for e in seed["entries"] if e["id"] == "R2")
        verified = dict(copy.deepcopy(good), status="verified")
        with self.assertRaises(ValueError):
            lib.rule_row(verified)
        undated = dict(copy.deepcopy(good), effective_date="not stated in source")
        with self.assertRaises(ValueError):
            lib.rule_row(undated)
        no_quote = dict(copy.deepcopy(good), quote="")
        with self.assertRaises(ValueError):
            lib.rule_row(no_quote)

    def test_two_conflicting_entries_store_and_keep_the_flag(self):
        """When version A is sourced it will arrive as a second entry with the flag set."""
        seed = lib.read_seed()
        a = copy.deepcopy(next(e for e in seed["entries"] if e["id"] == "R2"))
        b = copy.deepcopy(a)
        a.update(id="R1", rule_no=1, status="needs confirmation", conflict_flag=1)
        b.update(conflict_flag=1)
        seed["entries"] = [a if e["id"] == "R1" else b if e["id"] == "R2" else e
                           for e in seed["entries"]]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seed.json"
            path.write_text(json.dumps(seed), encoding="utf-8")
            lib.load_rules(self.conn, seed_path=path)
        flagged = [r["id"] for r in lib.list_rules(self.conn) if r["conflict_flag"]]
        self.assertEqual(sorted(flagged), ["R1", "R2"])


if __name__ == "__main__":
    unittest.main()
