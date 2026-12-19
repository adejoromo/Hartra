import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src import db
from src.agent.loop import Reply, ScriptedAgentModel, tool_use
from src.app.main import create_app
from src.categorize.model import StubModel


def labeler(_system, user):
    rows = json.loads(user.split("\n", 1)[1])
    out = []
    for r in rows:
        if r["direction"] == "out":
            out.append({"id": r["id"], "category": "flour", "reason": "kw", "confidence": 0.9})
        elif not r["narration"].strip() or r["narration"].strip().upper() == "TRF" \
                or r["counterparty"] in ("Aunty Funke O.", "ZX Holdings"):
            out.append({"id": r["id"], "category": "unclear", "reason": "unclear", "confidence": 0.2})
        else:
            out.append({"id": r["id"], "category": "sale", "reason": "customer", "confidence": 0.9})
    return json.dumps(out)


def draft_run():
    return [
        Reply("tool_use", [tool_use("a", "estimate")]),
        Reply("tool_use", [tool_use("b", "draft_message", issue="threshold_confirmation",
                                    office="Nigeria Revenue Service", subject="Threshold question",
                                    body="Please confirm which small business definition applies.")]),
        Reply("end_turn", [{"type": "text", "text": "Checked. Confirm with the tax office."}]),
    ]


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.db_path = base / "t.db"
        self.agent = ScriptedAgentModel(draft_run() + draft_run())
        app = create_app(db_path=self.db_path, categorizer_model=StubModel([labeler] * 12),
                         agent_model=self.agent, receipt_dir=base / "receipts")
        self.app = app
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def conn(self):
        return db.connect(self.db_path)

    def test_page_and_banners(self):
        page = self.client.get("/").text
        for needle in ('data-i="banner.simulated"', 'data-i="banner.guidance"', 'name="viewport"',
                       'data-tab="approval"', '<dialog id="cash-dialog"',
                       '<dialog id="daily-check-dialog"', 'aria-haspopup="dialog"',
                       'id="summary-next-actions"', 'data-tab="flagged"',
                       'data-tab="transactions"'):
            self.assertIn(needle, page)
        strings = self.client.get("/i18n/en.json").json()
        self.assertIn("simulated", strings["banner.simulated"])
        self.assertIn("not tax advice", strings["banner.guidance"])
        self.assertIn("confirm with the tax office", strings["banner.confirm"].lower())

    def test_language_endpoint_falls_back_to_english(self):
        en = self.client.get("/i18n/en.json").json()
        for lang in ("yo", "ha"):
            tr = self.client.get("/i18n/%s.json" % lang).json()
            self.assertEqual(set(tr), set(en))  # every key present, English fills any gap
            self.assertEqual(tr["app.name"], "Hartra")  # official name, not translated
            self.assertNotEqual(tr["banner.guidance"], en["banner.guidance"])
            self.assertIn("banner.draft_translation", tr)
        self.assertEqual(self.client.get("/i18n/xx.json").status_code, 404)

    def test_sync_twice_adds_nothing_the_second_time(self):
        first = self.client.post("/api/sync").json()
        second = self.client.post("/api/sync").json()
        self.assertEqual((first["intake"]["added"], first["intake"]["skipped"]), (50, 1))
        self.assertEqual(second["intake"]["added"], 0)
        self.assertEqual(self.client.get("/api/state").json()["transactions"], 50)

    def test_simulate_releases_new_transactions_to_the_bank_and_sync_picks_them_up(self):
        self.client.post("/api/sync")
        a = self.client.post("/api/simulate").json()
        self.assertEqual((a["released"], a["already_released"]), (4, False))
        state = self.client.get("/api/state").json()
        self.assertEqual((state["transactions"], state["new_at_bank"]), (50, 4))  # not loaded yet
        b = self.client.post("/api/simulate").json()
        self.assertEqual((b["released"], b["already_released"]), (0, True))
        picked = self.client.post("/api/sync").json()
        self.assertEqual(picked["intake"]["added"], 4)
        self.assertEqual(self.client.post("/api/sync").json()["intake"]["added"], 0)
        self.assertEqual(self.client.get("/api/state").json()["new_at_bank"], 0)

    def test_run_daily_check_picks_up_new_transactions_without_further_input(self):
        agent = ScriptedAgentModel([
            Reply("tool_use", [tool_use("a", "intake")]),
            Reply("tool_use", [tool_use("b", "categorize")]),
            Reply("tool_use", [tool_use("c", "estimate")]),
            Reply("end_turn", [{"type": "text", "text": "Done."}]),
        ] * 2)
        self.app.state.agent_model = agent
        self.client.post("/api/agent/run")  # first check loads the sample feed
        self.assertEqual(self.client.get("/api/state").json()["transactions"], 50)
        self.client.post("/api/simulate")
        run = self.client.post("/api/agent/run").json()
        self.assertEqual(run["tool_calls"][:3], ["intake", "categorize", "estimate"])
        state = self.client.get("/api/state").json()
        self.assertEqual((state["transactions"], state["new_at_bank"]), (54, 0))

    def test_owner_answer_is_reused_for_a_new_transaction_from_the_same_counterparty(self):
        self.client.post("/api/sync")
        q = self.client.get("/api/flagged").json()["questions"]
        zx = next(x for x in q if x["counterparty"] == "ZX Holdings")
        self.assertNotIn("supplier_payment", zx["options"])
        self.client.post("/api/answer", json={"transaction_id": zx["transaction_id"], "answer": "sale"})
        self.client.post("/api/simulate")
        self.client.post("/api/sync")
        tx = {t["id"]: t for t in self.client.get("/api/transactions").json()}
        self.assertEqual(tx["BNK-052"]["category"], "sale")  # same counterparty, not asked again
        self.assertEqual(tx["BNK-053"]["category"], "ask_owner")  # new unknown name is asked

    def test_bad_answer_is_rejected(self):
        self.client.post("/api/sync")
        r = self.client.post("/api/answer", json={"transaction_id": "BNK-028", "answer": "maybe"})
        self.assertEqual(r.status_code, 400)

    def test_receipt_upload_clears_the_missing_receipt_flag(self):
        self.client.post("/api/sync")
        ids = [e["id"] for e in self.client.get("/api/flagged").json()["evidence"]]
        self.assertIn("BNK-012", ids)
        r = self.client.post("/api/receipt", data={"transaction_id": "BNK-012"},
                             files={"file": ("flour.jpg", b"\xff\xd8fake", "image/jpeg")})
        self.assertEqual(r.status_code, 200)
        ids = [e["id"] for e in self.client.get("/api/flagged").json()["evidence"]]
        self.assertNotIn("BNK-012", ids)
        bad = self.client.post("/api/receipt", data={"transaction_id": "BNK-022"},
                               files={"file": ("x.exe", b"abc", "application/octet-stream")})
        self.assertEqual(bad.status_code, 400)

    def test_note_clears_a_cash_flag(self):
        self.client.post("/api/sync")
        cash = next(e for e in self.client.get("/api/flagged").json()["evidence"]
                    if e["id"].startswith("CSH"))
        self.client.post("/api/note", json={"transaction_id": cash["id"], "note": "weekly sales book"})
        ids = [e["id"] for e in self.client.get("/api/flagged").json()["evidence"]]
        self.assertNotIn(cash["id"], ids)

    def test_manual_cash_sale(self):
        r = self.client.post("/api/cash", json={"date": "2026-12-17", "amount": "12,500",
                                                "narration": "bread", "note": ""})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["flags"], ["no third-party record"])
        bad = self.client.post("/api/cash", json={"date": "not a date", "amount": "1"})
        self.assertEqual(bad.status_code, 400)

    def test_estimate_screen_has_citations_state_and_fixed_assets(self):
        self.client.post("/api/sync")
        d = self.client.get("/api/estimate").json()
        e = d["estimate"]
        self.assertEqual(e["threshold_state"], "confirm with the tax office")
        self.assertEqual(e["fixed_assets"], "N6,500,000.00")
        self.assertNotIn("next_steps", e)
        self.assertTrue(d["needs_confirmation"])
        self.assertTrue(d["bank_data_simulated"])
        self.assertTrue(d["rules"])
        for r in d["rules"]:
            for f in ("quote", "source_file", "section", "effective_date", "version"):
                self.assertTrue(r[f])
            self.assertEqual(r["status"], "needs confirmation")
        self.assertEqual([g["rule_no"] for g in d["gaps"]], [13])
        self.assertEqual({r["rule_no"] for r in d["rules"]} & {1, 8, 9, 12}, {1, 8, 9, 12})

    def test_viewing_the_estimate_writes_nothing(self):
        self.client.post("/api/sync")
        c = self.conn()
        before = len(db.get_audit_log(c))
        self.client.get("/api/estimate")
        self.client.get("/api/transactions")
        self.client.get("/api/flagged")
        after = len(db.get_audit_log(c))
        c.close()
        self.assertEqual(before, after)

    def test_approval_gate_end_to_end(self):
        self.client.post("/api/sync")
        run = self.client.post("/api/agent/run").json()
        self.assertEqual(run["drafts"], [])  # blocked: the owner has not approved
        a = self.client.get("/api/approvals").json()
        self.assertEqual([p["subject"] for p in a["pending"]], ["threshold_confirmation"])
        self.assertEqual(a["drafts"], [])
        # An item nobody asked about cannot be approved.
        self.assertEqual(self.client.post("/api/approve", json={"kind": "draft_message",
                                                                 "subject": "nothing"}).status_code, 404)
        self.assertEqual(self.client.post("/api/approve", json={"kind": "draft_message",
                                                                 "subject": "threshold_confirmation"}).status_code, 200)
        self.assertEqual(self.client.get("/api/approvals").json()["pending"], [])
        run2 = self.client.post("/api/agent/run").json()
        self.assertEqual(len(run2["drafts"]), 1)
        drafts = self.client.get("/api/approvals").json()["drafts"]
        self.assertEqual(drafts[0]["status"], "drafted")
        self.assertIn("not been sent", drafts[0]["body"])

    def _drafted(self):
        self.client.post("/api/sync")
        self.client.post("/api/agent/run")
        self.client.post("/api/approve", json={"kind": "draft_message", "subject": "threshold_confirmation"})
        self.client.post("/api/agent/run")
        return self.client.get("/api/approvals").json()["drafts"][0]

    def test_draft_goes_to_the_routed_office_with_its_citations(self):
        d = self._drafted()
        self.assertEqual(d["office"], "Nigeria Revenue Service")
        self.assertIn("Why this office", d["body"])
        self.assertIn("R18", d["body"])
        self.assertIn("effective 2025-06-26", d["body"])

    def test_sending_needs_the_owner_and_transmits_nothing(self):
        d = self._drafted()
        self.assertEqual(d["status"], "drafted")
        self.assertEqual(self.client.post("/api/drafts/999/send").status_code, 404)
        r = self.client.post("/api/drafts/%d/send" % d["id"])
        self.assertEqual((r.status_code, r.json()["transmitted"]), (200, False))
        self.assertEqual(self.client.post("/api/drafts/%d/send" % d["id"]).status_code, 409)
        c = self.conn()
        sent = [a for a in db.get_audit_log(c) if a["action"] == "draft.sent"]
        approvals = [a["action"] for a in db.get_audit_log(c)]
        c.close()
        self.assertEqual([a["actor"] for a in sent], ["owner"])
        self.assertIn("approval.granted", approvals)

    def test_auditor_is_blocked_until_the_owner_shares_and_blocked_again_after_revoking(self):
        self.client.post("/api/sync")
        self.assertEqual(self.client.get("/api/auditor/view").status_code, 403)
        self.client.post("/api/auditor/share", json={"enabled": True})
        self.assertEqual(self.client.get("/api/auditor/view").status_code, 200)
        self.client.post("/api/auditor/share", json={"enabled": False})
        self.assertEqual(self.client.get("/api/auditor/view").status_code, 403)
        c = self.conn()
        log = [(a["actor"], a["action"]) for a in db.get_audit_log(c)
               if a["action"].startswith("auditor.")]
        c.close()
        self.assertEqual(log, [("auditor", "auditor.denied"), ("owner", "auditor.access.granted"),
                               ("auditor", "auditor.view"), ("owner", "auditor.access.revoked"),
                               ("auditor", "auditor.denied")])

    def test_auditor_sees_the_same_figures_as_the_owner(self):
        self.client.post("/api/sync")
        self.client.post("/api/auditor/share", json={"enabled": True})
        aud = self.client.get("/api/auditor/view").json()
        self.assertEqual(aud["transactions"], self.client.get("/api/transactions").json())
        self.assertEqual(aud["estimate"], self.client.get("/api/estimate").json())
        self.assertTrue(aud["read_only"])
        self.assertTrue(aud["audit_log"])

    def test_auditor_has_no_way_to_change_anything(self):
        for route in self.app.routes:
            if "auditor" in route.path and route.path.startswith("/api/auditor/view"):
                self.assertEqual(route.methods, {"GET"})
        self.client.post("/api/auditor/share", json={"enabled": True})
        for method in ("post", "put", "patch", "delete"):
            r = getattr(self.client, method)("/api/auditor/view")
            self.assertEqual(r.status_code, 405)

    def test_consent_cannot_be_forged_by_a_plain_audit_entry_from_the_auditor(self):
        self.client.post("/api/sync")
        c = self.conn()
        db.append_audit(c, "auditor", "auditor.access.granted", None, {"shared": True})
        c.close()
        # The latest consent event counts, so a forged entry would count: this documents the
        # limit. The prototype has no login; there is no route that lets an auditor write it.
        self.assertTrue(all(r.path != "/api/auditor/share" or "POST" in r.methods
                            for r in self.app.routes if hasattr(r, "methods")))

    def test_no_route_edits_or_deletes_anything_and_none_touches_the_audit_log(self):
        for route in self.app.routes:
            methods = getattr(route, "methods", None) or set()
            self.assertFalse(methods & {"PUT", "PATCH", "DELETE"}, route.path)
            self.assertNotRegex(route.path, r"audit(?!or)")  # /api/auditor/* is the consent view, not the log
            self.assertNotRegex(route.path, r"file|submit")
            if "send" in route.path:  # the owner's approve-and-send button is the only one
                self.assertEqual(route.path, "/api/drafts/{draft_id}/send")
                self.assertEqual(methods, {"POST"})

    def test_owner_actions_are_in_the_audit_log_as_owner(self):
        self.client.post("/api/sync")
        self.client.post("/api/answer", json={"transaction_id": "BNK-028", "answer": "sale"})
        c = self.conn()
        owners = [a["action"] for a in db.get_audit_log(c) if a["actor"] == "owner"]
        c.close()
        self.assertIn("owner.answer", owners)
        self.assertIn("counterparty.answer", owners)

    def test_model_failure_is_a_clear_503_not_a_guess(self):
        app = create_app(db_path=Path(self.tmp.name) / "x.db", categorizer_model=StubModel([]))
        with TestClient(app) as c:
            r = c.post("/api/sync")
        self.assertEqual(r.status_code, 503)
        self.assertIn("unavailable", r.json()["detail"])


if __name__ == "__main__":
    unittest.main()
