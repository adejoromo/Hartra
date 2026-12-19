import unittest

from src import db
from src.agent.tools import Toolbox
from src.router import router
from src.rules import library as lib


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        lib.load_rules(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_company_questions_route_to_the_federal_service_with_citations(self):
        for issue in ("threshold_confirmation", "records_question", "vat_question"):
            out = router.route(self.conn, issue)
            self.assertEqual(out["office"], router.NRS, issue)
            self.assertIn("R18", [r["rule_id"] for r in out["rules"]])
            for r in out["rules"]:
                for f in ("quote", "source_file", "section", "effective_date"):
                    self.assertTrue(r[f])
            self.assertIn("Confirm with the tax office", out["note"])

    def test_state_question_routes_to_kwara_and_says_the_sources_do_not_name_its_taxes(self):
        out = router.route(self.conn, "state_levy_question")
        self.assertEqual(out["office"], router.KWARA)
        self.assertEqual([r["rule_id"] for r in out["rules"]], ["R19"])
        self.assertIn("does not name", out["note"])

    def test_other_has_no_route_and_unknown_is_refused(self):
        self.assertIsNone(router.route(self.conn, "other")["office"])
        with self.assertRaises(ValueError):
            router.route(self.conn, "gossip")

    def test_missing_supporting_rule_means_no_office(self):
        self.conn.execute("DELETE FROM rules WHERE id = 'R18'")
        self.assertIsNone(router.route(self.conn, "vat_question")["office"])

    def test_every_route_points_at_rules_that_exist_in_the_seed(self):
        stored = {r["id"] for r in lib.list_rules(self.conn)}
        for issue, (_office, ids) in router.ROUTES.items():
            self.assertTrue(set(ids) <= stored, issue)

    def test_the_federal_route_matches_the_stored_rule_text(self):
        r18 = db.get_rule(self.conn, "R18")
        self.assertIn("companies", r18["quote"])

    def test_draft_tool_uses_the_router_and_rejects_a_wrong_office(self):
        db.grant_approval(self.conn, "draft_message", "vat_question")
        box = Toolbox(self.conn)
        res, err = box.call("draft_message", {"issue": "vat_question",
                                              "office": router.KWARA, "subject": "s", "body": "b"})
        self.assertIn("router sends", err)
        res, err = box.call("draft_message", {"issue": "vat_question", "subject": "s", "body": "b"})
        self.assertEqual((res["status"], res["office"]), ("drafted", router.NRS))

    def test_other_issue_needs_an_explicit_office(self):
        db.grant_approval(self.conn, "draft_message", "other")
        box = Toolbox(self.conn)
        _res, err = box.call("draft_message", {"issue": "other", "subject": "s", "body": "b"})
        self.assertIn("no route is stored", err)
        res, _ = box.call("draft_message", {"issue": "other", "office": router.KWARA,
                                            "subject": "s", "body": "b"})
        self.assertEqual(res["office"], router.KWARA)

    def test_send_requires_a_granted_approval(self):
        db.grant_approval(self.conn, "draft_message", "vat_question")
        box = Toolbox(self.conn)
        res, _ = box.call("draft_message", {"issue": "vat_question", "subject": "s", "body": "b"})
        with self.assertRaises(PermissionError):
            db.mark_draft_sent(self.conn, res["draft_id"])
        self.assertEqual(db.list_drafts(self.conn)[0]["status"], "drafted")
        db.grant_approval(self.conn, "send_message", str(res["draft_id"]))
        db.mark_draft_sent(self.conn, res["draft_id"])
        self.assertEqual(db.list_drafts(self.conn)[0]["status"], "sent")


if __name__ == "__main__":
    unittest.main()
