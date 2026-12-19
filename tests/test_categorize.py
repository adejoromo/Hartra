import json
import unittest

from src import db
from src.categorize import categorizer as cz
from src.categorize.model import StubModel


def tx(i, direction="in", counterparty="Ilorin Grand Hotel", narration="", source="bank"):
    return {"id": i, "date": "2026-10-01", "amount_kobo": 100000, "direction": direction,
            "narration": narration, "counterparty": counterparty, "source": source}


def reply(*items):
    return json.dumps([{"id": i, "category": c, "reason": r, "confidence": f}
                       for i, c, r, f in items])


class CategorizerTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def add(self, *txs):
        for t in txs:
            db.insert_transaction(self.conn, t)

    def cat(self, i):
        return db.get_transaction(self.conn, i)

    def test_high_confidence_is_labeled_with_a_reason(self):
        self.add(tx("T1", "out", "Ilorin Flour Mills", "Flour purchase"))
        stub = StubModel([reply(("T1", "flour", "Narration says flour purchase.", 0.95))])
        out = cz.categorize(self.conn, stub)
        row = self.cat("T1")
        self.assertEqual((row["category"], row["confidence"]), ("flour", 0.95))
        self.assertTrue(row["category_reason"])
        self.assertEqual((out["labeled"], out["asked"]), (1, 0))

    def test_low_confidence_is_asked_not_guessed(self):
        self.add(tx("T1", "in", "ZX Holdings", "TRF"))
        stub = StubModel([reply(("T1", "sale", "Could be a customer.", 0.4))])
        out = cz.categorize(self.conn, stub)
        self.assertEqual(self.cat("T1")["category"], cz.ASK_OWNER)
        self.assertEqual(out["asked_ids"], ["T1"])

    def test_unclear_is_asked_even_when_model_is_confident(self):
        self.add(tx("T1"))
        cz.categorize(self.conn, StubModel([reply(("T1", "unclear", "No narration.", 0.99))]))
        self.assertEqual(self.cat("T1")["category"], cz.ASK_OWNER)

    def test_category_that_contradicts_direction_is_asked(self):
        self.add(tx("T1", "in"))
        cz.categorize(self.conn, StubModel([reply(("T1", "flour", "Looks like flour.", 0.95))]))
        self.assertEqual(self.cat("T1")["category"], cz.ASK_OWNER)

    def test_invalid_json_retries_once_then_flags(self):
        self.add(tx("T1"))
        stub = StubModel(["not json", "still not json"])
        out = cz.categorize(self.conn, stub)
        self.assertEqual(len(stub.calls), 2)
        self.assertEqual(out["flagged_invalid"], 1)
        self.assertEqual(self.cat("T1")["category"], cz.ASK_OWNER)

    def test_retry_can_repair_a_bad_reply(self):
        self.add(tx("T1"))
        stub = StubModel(["oops", reply(("T1", "sale", "Hotel catering payment.", 0.9))])
        out = cz.categorize(self.conn, stub)
        self.assertEqual(self.cat("T1")["category"], "sale")
        self.assertEqual((out["model_calls"], out["flagged_invalid"]), (2, 0))

    def test_schema_rejects_bad_category_and_confidence(self):
        batch = [tx("T1"), tx("T2"), tx("T3")]
        text = json.dumps([
            {"id": "T1", "category": "lottery", "reason": "x", "confidence": 0.9},
            {"id": "T2", "category": "sale", "reason": "x", "confidence": 1.5},
            {"id": "T3", "category": "sale", "reason": "", "confidence": 0.9},
        ])
        results, errors = cz.parse_and_validate(text, batch)
        self.assertEqual(results, {})
        self.assertEqual(len(errors), 3)

    def test_code_fence_is_tolerated(self):
        batch = [tx("T1")]
        text = "```json\n" + reply(("T1", "sale", "ok", 0.9)) + "\n```"
        results, errors = cz.parse_and_validate(text, batch)
        self.assertEqual(list(results), ["T1"])
        self.assertEqual(errors, [])

    def test_owner_answer_is_remembered_per_counterparty(self):
        self.add(tx("T1", "in", "ZX Holdings", "TRF"), tx("T2", "in", "ZX Holdings", "TRF"))
        stub = StubModel([reply(("T1", "unclear", "?", 0.2), ("T2", "unclear", "?", 0.2))])
        cz.categorize(self.conn, stub)
        affected = cz.record_owner_answer(self.conn, "T1", "sale")
        self.assertEqual(sorted(affected), ["T1", "T2"])
        self.assertEqual(self.cat("T2")["category"], "sale")
        # A later transaction from the same counterparty reuses the answer: no model call.
        self.add(tx("T3", "in", "  zx holdings. ", "TRF"))
        stub2 = StubModel([])
        out = cz.categorize(self.conn, stub2)
        self.assertEqual(stub2.calls, [])
        self.assertEqual((out["reused"], self.cat("T3")["category"]), (1, "sale"))

    def test_not_sure_stays_asked_and_is_not_asked_of_the_model_again(self):
        self.add(tx("T1", "in", "ZX Holdings"))
        cz.categorize(self.conn, StubModel([reply(("T1", "unclear", "?", 0.2))]))
        cz.record_owner_answer(self.conn, "T1", "not_sure")
        self.assertEqual(self.cat("T1")["category"], cz.ASK_OWNER)
        self.add(tx("T2", "in", "ZX Holdings"))
        stub = StubModel([])
        cz.categorize(self.conn, stub)
        self.assertEqual(stub.calls, [])
        self.assertEqual(self.cat("T2")["category"], cz.ASK_OWNER)

    def test_answer_that_does_not_fit_direction_keeps_asking(self):
        self.add(tx("T1", "out", "Mama Put"))
        cz.categorize(self.conn, StubModel([reply(("T1", "unclear", "?", 0.1))]))
        cz.record_owner_answer(self.conn, "T1", "sale")
        self.assertEqual(self.cat("T1")["category"], cz.ASK_OWNER)

    def test_blank_counterparty_answers_only_that_transaction(self):
        self.add(tx("T1", "in", ""), tx("T2", "in", ""))
        cz.categorize(self.conn, StubModel([reply(("T1", "unclear", "?", 0.1),
                                                  ("T2", "unclear", "?", 0.1))]))
        self.assertEqual(cz.record_owner_answer(self.conn, "T1", "sale"), ["T1"])
        self.assertEqual(self.cat("T2")["category"], cz.ASK_OWNER)

    def test_bad_owner_answer_is_refused(self):
        self.add(tx("T1"))
        with self.assertRaises(cz.CategorizerError):
            cz.record_owner_answer(self.conn, "T1", "maybe")

    def test_labeled_transactions_are_not_sent_again(self):
        self.add(tx("T1"))
        cz.categorize(self.conn, StubModel([reply(("T1", "sale", "ok", 0.9))]))
        stub = StubModel([])
        cz.categorize(self.conn, stub)
        self.assertEqual(stub.calls, [])

    def test_every_label_and_answer_is_audited(self):
        self.add(tx("T1", "in", "ZX Holdings"))
        cz.categorize(self.conn, StubModel([reply(("T1", "unclear", "?", 0.1))]))
        cz.record_owner_answer(self.conn, "T1", "sale")
        actions = [a["action"] for a in db.get_audit_log(self.conn)]
        for expected in ("transaction.categorize", "tool.categorize", "counterparty.answer",
                         "owner.answer"):
            self.assertIn(expected, actions)

    def test_no_tax_figure_or_rule_in_the_prompt(self):
        self.assertNotRegex(cz.SYSTEM_PROMPT, r"\d{2,}%|N\d|₦|million|threshold of")


if __name__ == "__main__":
    unittest.main()
