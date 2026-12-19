import unittest

from src import db
from src.estimator import estimator as est
from src.rules import library as lib
from src.rules.lookup import lookup_rules

NAIRA = 100


def add(conn, i, amount_naira, direction="in", category="sale", source="bank",
        counterparty="Cust", date="2026-10-01"):
    db.insert_transaction(conn, {
        "id": i, "date": date, "amount_kobo": amount_naira * NAIRA, "direction": direction,
        "narration": "n", "counterparty": counterparty, "source": source,
        "category": category, "category_reason": "r", "confidence": 0.9})


class EstimatorTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        lib.load_rules(self.conn)

    def tearDown(self):
        self.conn.close()

    def spread(self, annual_naira):
        """3 months of records whose annualised turnover is annual_naira."""
        add(self.conn, "S1", annual_naira // 4, date="2026-10-01")
        add(self.conn, "S2", 0, direction="out", category="flour", date="2026-12-30")

    def test_threshold_comes_from_the_stored_quote(self):
        rule = db.get_rule(self.conn, "R2")
        limits = est.parse_threshold(rule)
        self.assertEqual(limits["turnover_limit_kobo"], 100_000_000 * NAIRA)
        self.assertEqual(limits["fixed_assets_limit_kobo"], 250_000_000 * NAIRA)

    def test_version_a_threshold_comes_from_the_act_no_7_quote(self):
        limits = est.parse_threshold(db.get_rule(self.conn, "R1"))
        self.assertEqual(limits["turnover_limit_kobo"], 50_000_000 * NAIRA)
        self.assertEqual(limits["fixed_assets_limit_kobo"], 250_000_000 * NAIRA)

    def test_demo_shape_lands_on_confirm_because_threshold_versions_conflict(self):
        self.spread(72_900_000)
        out = est.estimate(self.conn, fixed_assets_kobo=0, save=False)
        self.assertEqual(out["threshold"]["state"], est.CONFIRM)
        self.assertIn("Stored threshold rules conflict.", out["threshold"]["reasons"])

    def test_unknown_fixed_assets_forces_confirm(self):
        self.conn.execute("UPDATE rules SET conflict_flag = 0 WHERE rule_no IN (1, 2)")
        self.spread(10_000_000)
        out = est.estimate(self.conn, fixed_assets_kobo=None, save=False)
        self.assertEqual(out["threshold"]["state"], est.CONFIRM)

    def test_both_versions_clear_and_assets_known_qualifies(self):
        self.conn.execute("UPDATE rules SET conflict_flag = 0 WHERE rule_no IN (1, 2)")
        self.spread(10_000_000)
        out = est.estimate(self.conn, fixed_assets_kobo=1_000_000 * NAIRA, save=False)
        self.assertEqual(out["threshold"]["state"], est.QUALIFIES)

    def test_over_every_version_does_not_qualify(self):
        self.conn.execute("UPDATE rules SET conflict_flag = 0 WHERE rule_no IN (1, 2)")
        self.spread(400_000_000)
        out = est.estimate(self.conn, fixed_assets_kobo=0, save=False)
        self.assertEqual(out["threshold"]["state"], est.NOT_QUALIFY)

    def test_versions_that_disagree_give_confirm(self):
        self.conn.execute("UPDATE rules SET conflict_flag = 0 WHERE rule_no IN (1, 2)")
        self.spread(72_000_000)  # over the lower figure, within the higher
        out = est.estimate(self.conn, fixed_assets_kobo=0, save=False)
        self.assertEqual(out["threshold"]["state"], est.CONFIRM)

    def test_conflict_flag_forces_confirm(self):
        self.conn.execute("UPDATE rules SET conflict_flag = 0 WHERE rule_no IN (1, 2)")
        self.conn.execute("UPDATE rules SET conflict_flag = 1 WHERE id = 'R2'")
        self.spread(10_000_000)
        out = est.estimate(self.conn, fixed_assets_kobo=0, save=False)
        self.assertEqual(out["threshold"]["state"], est.CONFIRM)

    def test_pending_answers_that_could_cross_the_limit_force_confirm(self):
        self.conn.execute("UPDATE rules SET conflict_flag = 0 WHERE rule_no IN (1, 2)")
        add(self.conn, "S1", 10_000_000, date="2026-10-01")
        add(self.conn, "P1", 3_000_000, category="ask_owner", date="2026-12-01")  # x4 crosses 50m
        out = est.estimate(self.conn, fixed_assets_kobo=0, save=False)
        self.assertEqual(out["threshold"]["state"], est.CONFIRM)
        self.assertGreater(out["annualised_turnover_if_pending_are_sales_kobo"],
                           out["annualised_turnover_kobo"])

    def test_changing_one_amount_changes_the_estimate(self):
        add(self.conn, "S1", 1_000_000, date="2026-10-01")
        add(self.conn, "E1", 400_000, direction="out", category="flour", date="2026-11-01")
        before = est.estimate(self.conn, save=False)
        self.conn.execute("UPDATE transactions SET amount_kobo = ? WHERE id = 'E1'",
                          (700_000 * NAIRA,))
        after = est.estimate(self.conn, save=False)
        self.assertEqual(before["net_position_kobo"], 600_000 * NAIRA)
        self.assertEqual(after["net_position_kobo"], 300_000 * NAIRA)
        self.assertEqual(after["expenses_kobo"], 700_000 * NAIRA)

    def test_personal_and_pending_are_not_counted_as_sales_or_expenses(self):
        add(self.conn, "S1", 1_000_000)
        add(self.conn, "P1", 500_000, category="personal")
        add(self.conn, "Q1", 200_000, category="ask_owner")
        add(self.conn, "X1", 100_000, direction="out", category="ask_owner")
        out = est.estimate(self.conn, save=False)
        self.assertEqual(out["turnover_kobo"], 1_000_000 * NAIRA)
        self.assertEqual(out["turnover_pending_owner_answers_kobo"], 200_000 * NAIRA)
        self.assertEqual(out["expenses_kobo"], 0)
        self.assertEqual(out["expenses_pending_owner_answers_kobo"], 100_000 * NAIRA)

    def test_no_tax_amount_without_a_stored_rate(self):
        add(self.conn, "S1", 1_000_000)
        out = est.estimate(self.conn, save=False)
        self.assertIsNone(out["estimated_tax_kobo"])
        self.assertIn("Company income tax is not calculated", out["estimated_tax_note"])
        self.assertIn("Guidance only", out["guidance_only"])

    def test_annualisation_uses_whole_months_of_records(self):
        add(self.conn, "S1", 1_000_000, date="2026-09-16")
        add(self.conn, "S2", 1_000_000, date="2026-12-13")  # 89 days is about 3 months
        out = est.estimate(self.conn, save=False)
        self.assertEqual(out["period"]["months"], 3)
        self.assertEqual(out["annualised_turnover_kobo"], 2_000_000 * NAIRA * 4)

    def test_assessment_row_and_audit_entry_are_written(self):
        add(self.conn, "S1", 1_000_000)
        out = est.estimate(self.conn)
        row = db.get_assessment(self.conn, out["assessment_id"])
        self.assertEqual(row["turnover_kobo"], 1_000_000 * NAIRA)
        self.assertIsNone(row["estimated_tax_kobo"])
        self.assertIn("tool.estimate", [a["action"] for a in db.get_audit_log(self.conn)])

    def test_completeness_flags_receipts_cash_and_pending(self):
        add(self.conn, "E1", 150_000, direction="out", category="flour")  # over limit, no receipt
        add(self.conn, "C1", 20_000, source="cash")  # cash, no third-party record
        add(self.conn, "Q1", 5_000, category="ask_owner")
        add(self.conn, "OK", 5_000)
        comp = est.completeness(self.conn, db.list_transactions(self.conn))
        self.assertEqual(set(comp["needs"]), {"E1", "C1", "Q1"})
        self.assertEqual(comp["score"], 25)


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        lib.load_rules(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_topic_returns_cited_rules_and_lists_its_gaps(self):
        out = lookup_rules(self.conn, topic="vat")
        self.assertEqual({r["rule_no"] for r in out["rules"]}, {6, 7, 8, 9})
        self.assertEqual(out["gaps"], [])
        for r in out["rules"]:
            for field in ("quote", "source_file", "section", "effective_date", "version"):
                self.assertTrue(r[field])
        self.assertTrue(out["confirm_with_tax_office"])

    def test_small_business_topic_returns_both_threshold_versions(self):
        out = lookup_rules(self.conn, topic="small_business")
        self.assertEqual(out["gaps"], [])
        self.assertEqual({r["rule_no"] for r in out["rules"]} & {1, 2}, {1, 2})
        self.assertEqual(out["conflicts"], ["R1", "R2"])

    def test_gap_entries_carry_no_figures_from_the_scope_file(self):
        for topic in ("small_business", "vat", "records"):
            for g in lookup_rules(self.conn, topic=topic)["gaps"]:
                self.assertNotRegex(g["title"] + g["status"], r"\d")

    def test_question_matches_text(self):
        out = lookup_rules(self.conn, question="how long must records be kept")
        self.assertIn(11, [r["rule_no"] for r in out["rules"]])

    def test_conflict_is_reported(self):
        out = lookup_rules(self.conn, topic="small_business")
        self.assertTrue(out["has_conflict"])
        self.assertEqual(out["conflicts"], ["R1", "R2"])

    def test_unknown_topic_is_refused(self):
        with self.assertRaises(ValueError):
            lookup_rules(self.conn, topic="gold")


if __name__ == "__main__":
    unittest.main()
