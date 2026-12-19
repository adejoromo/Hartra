import inspect
import json
import unittest

from src import db
from src.agent import figures, loop, tools
from src.agent.loop import Reply, ScriptedAgentModel, run_agent, tool_use
from src.categorize.model import StubModel
from src.rules import library as lib


def labeler(_system, user):
    rows = json.loads(user.split("\n", 1)[1])
    out = []
    for r in rows:
        if r["direction"] == "out":
            out.append({"id": r["id"], "category": "flour", "reason": "kw", "confidence": 0.9})
        elif r["counterparty"] in ("ZX Holdings", "Aunty Funke O."):
            out.append({"id": r["id"], "category": "unclear", "reason": "?", "confidence": 0.2})
        else:
            out.append({"id": r["id"], "category": "sale", "reason": "cust", "confidence": 0.9})
    return json.dumps(out)


def calls(*items):
    return Reply("tool_use", [tool_use("c%d" % i, n, **a) for i, (n, a) in enumerate(items)])


def text(t):
    return Reply("end_turn", [{"type": "text", "text": t}])


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        lib.load_rules(self.conn)

    def tearDown(self):
        self.conn.close()

    def run_full(self, final="Done."):
        model = ScriptedAgentModel([
            calls(("intake", {})),
            calls(("categorize", {})),
            calls(("estimate", {})),
            calls(("lookup_rules", {"topic": "small_business"}),
                  ("ask_owner", {}),
                  ("draft_message", {"issue": "threshold_confirmation",
                                     "subject": "Small business threshold",
                                     "body": "Please confirm which threshold applies."})),
            text(final),
        ])
        return run_agent(self.conn, model, categorizer_model=StubModel([labeler, labeler])), model

    def test_full_run_ends_with_summary_flags_and_audit_trail(self):
        res, _ = self.run_full("Synced and labeled. Confirm with the tax office.")
        self.assertEqual(res["status"], "waiting_for_owner")
        self.assertTrue(res["summary"])
        self.assertTrue(res["flagged"])
        self.assertEqual(res["tool_calls"], ["intake", "categorize", "estimate", "lookup_rules",
                                             "ask_owner", "draft_message"])
        log = [a["action"] for a in db.get_audit_log(self.conn)]
        self.assertEqual(log.count("agent.tool_call"), 6)
        self.assertIn("agent.run.start", log)
        self.assertIn("agent.run.end", log)

    def test_draft_is_blocked_without_owner_approval_and_nothing_is_saved(self):
        res, _ = self.run_full()
        self.assertEqual(res["drafts"], [])
        row = self.conn.execute("SELECT status FROM approvals").fetchall()
        self.assertEqual([r[0] for r in row], ["requested"])
        self.assertIn("approval.requested", [a["action"] for a in db.get_audit_log(self.conn)])

    def test_draft_after_owner_approval_is_saved_unsent(self):
        db.grant_approval(self.conn, "draft_message", "threshold_confirmation")
        res, _ = self.run_full()
        self.assertEqual(len(res["drafts"]), 1)
        self.assertEqual(res["drafts"][0]["status"], "drafted")
        self.assertIn("not been sent", res["drafts"][0]["body"])

    def test_agent_cannot_grant_approval(self):
        with self.assertRaises(Exception):
            self.conn.execute(
                "INSERT INTO approvals (kind, subject, status, actor, created_at)"
                " VALUES ('draft_message', 'x', 'granted', 'agent', 'now')")

    def test_draft_with_an_invented_figure_is_rejected(self):
        db.grant_approval(self.conn, "draft_message", "threshold_confirmation")
        box = tools.Toolbox(self.conn)
        res, _ = box.call("draft_message", {"issue": "threshold_confirmation",
                                            "office": "Nigeria Revenue Service",
                                            "subject": "s", "body": "Our turnover is N987,654,321."})
        self.assertEqual(res["status"], "rejected")
        self.assertEqual(db.list_drafts(self.conn), [])

    def test_step_limit_stops_the_loop(self):
        model = ScriptedAgentModel([calls(("lookup_rules", {}))] * 5)
        res = run_agent(self.conn, model, step_limit=3)
        self.assertEqual((res["status"], res["steps"]), ("step_limit", 3))
        self.assertEqual(len(res["tool_calls"]), 3)

    def test_unknown_tool_is_an_error_result_not_a_crash(self):
        model = ScriptedAgentModel([calls(("send_email", {})), text("ok")])
        res = run_agent(self.conn, model)
        self.assertEqual(len(res["tool_errors"]), 1)
        self.assertEqual(res["status"], "done")

    def test_there_is_no_send_or_file_tool(self):
        names = " ".join(tools.TOOL_NAMES).lower()
        self.assertEqual(sorted(tools.TOOL_NAMES), sorted(
            ["intake", "categorize", "lookup_rules", "estimate", "ask_owner", "draft_message"]))
        self.assertNotRegex(names, r"send|file|submit")
        src = inspect.getsource(db.ledger)
        save_body = src.split("def save_draft")[1].split("def mark_draft_sent")[0]
        self.assertNotIn("'sent'", save_body)  # the agent's path can only create 'drafted' rows

    def test_summary_figures_not_from_tools_are_reported(self):
        res, _ = self.run_full("Your turnover is N999,999,999.")
        self.assertEqual(res["unsupported_figures_in_summary"], ["999999999"])

    def test_estimate_figures_pass_the_guard(self):
        res, model = self.run_full("x")
        box = tools.Toolbox(self.conn)
        out, _ = box.call("estimate", {})
        self.assertEqual(figures.unsupported_figures(out["turnover"], box.seen), [])

    def test_estimate_result_tells_the_agent_to_replan_on_confirm(self):
        run_agent(self.conn, ScriptedAgentModel([calls(("intake", {})), calls(("categorize", {})),
                                                 text("x")]), categorizer_model=StubModel([labeler]))
        box = tools.Toolbox(self.conn)
        out, _ = box.call("estimate", {})
        self.assertEqual(out["threshold_state"], "confirm with the tax office")
        self.assertTrue(out["next_steps"])

    def test_ask_owner_offers_only_answers_that_fit_the_direction(self):
        run_agent(self.conn, ScriptedAgentModel([calls(("intake", {})), calls(("categorize", {})),
                                                 text("x")]), categorizer_model=StubModel([labeler]))
        box = tools.Toolbox(self.conn)
        out, _ = box.call("ask_owner", {})
        for q in out["questions"]:
            self.assertNotIn("supplier_payment", q["options"]) if q["direction"] == "money in" \
                else self.assertNotIn("sale", q["options"])
        self.assertTrue(box.waiting_for_owner)

    def test_every_tool_has_a_description_and_schema(self):
        for t in tools.TOOLS:
            self.assertTrue(t["description"])
            self.assertEqual(t["input_schema"]["type"], "object")

    def test_prompt_states_boundaries_and_no_tax_figures(self):
        from src.agent.prompts import SYSTEM_PROMPT
        for phrase in ("never file", "Cite sources", "Never calculate", "guidance only"):
            self.assertIn(phrase.lower(), SYSTEM_PROMPT.lower())
        self.assertEqual(figures.numbers_in(SYSTEM_PROMPT), set())


if __name__ == "__main__":
    unittest.main()
