"""The six agent tools, their definitions, and a dispatcher that logs every call.

intake, categorize, lookup_rules, estimate are built in Steps 3 to 5. ask_owner and
draft_message are built here. draft_message is behind the approval gate: without a granted
owner approval it saves nothing. There is no tool that sends or files anything.
"""
import json
from decimal import Decimal

from src import db
from src.agent import figures
from src.categorize.categorizer import ASK_OWNER, OWNER_ANSWERS, categorize
from src.categorize.tool import CATEGORIZE_TOOL
from src.estimator.estimator import CONFIRM, estimate
from src.estimator.tool import ESTIMATE_TOOL
from src.intake import evidence
from src.intake.tool import INTAKE_TOOL, intake
from src.rules.lookup import LOOKUP_RULES_TOOL, lookup_rules
from src.settings import FIXED_ASSETS_KOBO, RECEIPT_LIMIT_KOBO

from src.router.router import ISSUES, OFFICES, route, routing_footer
RESULT_CHARS = 6000

ASK_OWNER_TOOL = {
    "name": "ask_owner",
    "description": (
        "Put the open questions to the owner as one-tap choices. Call this whenever any "
        "transaction is marked ask_owner, or when rules conflict or a rule is missing. After "
        "calling it, do not give a confident answer: summarise what is waiting for the owner."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}

DRAFT_MESSAGE_TOOL = {
    "name": "draft_message",
    "description": (
        "Draft a question for a tax office for the owner to review. It is only a draft: it is "
        "never sent. It requires the owner's approval first; without it the tool returns "
        "'blocked' and records an approval request. Use only figures returned by other tools."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "issue": {"type": "string", "enum": list(ISSUES)},
            "office": {"type": "string", "enum": list(OFFICES),
                       "description": "Optional. The router picks the office from the issue; "
                                      "give this only when the issue is 'other'."},
            "subject": {"type": "string"},
            "body": {"type": "string"},
        },
        "required": ["issue", "subject", "body"],
    },
}

TOOLS = [INTAKE_TOOL, CATEGORIZE_TOOL, LOOKUP_RULES_TOOL, ESTIMATE_TOOL, ASK_OWNER_TOOL,
         DRAFT_MESSAGE_TOOL]
TOOL_NAMES = [t["name"] for t in TOOLS]


def naira(kobo):
    return "N{:,.2f}".format(Decimal(kobo) / 100)


def present_estimate(result):
    """The estimate as the model sees it: amounts as naira text, no raw kobo to recompute."""
    th = result["threshold"]
    comp = result["completeness"]
    issue_counts = {}
    for issues in comp["needs"].values():
        for issue in issues:
            issue_counts[issue] = issue_counts.get(issue, 0) + 1
    out = {
        "period": "%s to %s (%d month(s) of records)" % (
            result["period"]["start"], result["period"]["end"], result["period"]["months"]),
        "turnover": naira(result["turnover_kobo"]),
        "turnover_waiting_on_owner_answers": naira(result["turnover_pending_owner_answers_kobo"]),
        "annualised_turnover": naira(result["annualised_turnover_kobo"]),
        "annualised_turnover_if_waiting_items_are_sales":
            naira(result["annualised_turnover_if_pending_are_sales_kobo"]),
        "annualisation_note": result["annualisation_note"],
        "fixed_assets": naira(result["fixed_assets_kobo"]) if result["fixed_assets_kobo"] is not None
        else "not recorded",
        "expenses": naira(result["expenses_kobo"]),
        "expenses_by_category": {k: naira(v) for k, v in result["expenses_by_category_kobo"].items()},
        "net_position": naira(result["net_position_kobo"]),
        "estimated_tax": "not calculated: " + result["estimated_tax_note"],
        "threshold_state": th["state"],
        "threshold_reasons": th["reasons"],
        "threshold_versions": [
            {"rule": v["rule_id"], "turnover_limit": naira(v["turnover_limit_kobo"]),
             "fixed_assets_limit": naira(v["fixed_assets_limit_kobo"])
             if v["fixed_assets_limit_kobo"] is not None else None,
             "turnover_result": v["turnover"], "fixed_assets_result": v["fixed_assets"]}
            for v in th["versions"]],
        "rules_compared": th["rule_ids"],
        "completeness_score": "%d out of 100" % comp["score"],
        "items_needing_attention": "%d of %d" % (comp["items_needing_attention"], comp["items_total"]),
        "attention_by_type": issue_counts,
        "receipt_limit": naira(RECEIPT_LIMIT_KOBO) + " (Hartra's own reminder setting chosen by "
                         "the owner, not a legal requirement)",
        "guidance_only": result["guidance_only"],
    }
    if th["state"] == CONFIRM:
        out["next_steps"] = [
            "Re-plan: call lookup_rules with topic small_business to show the rule versions "
            "and their citations.",
            "Then call draft_message for the tax office (it will be blocked until the owner "
            "approves drafting).",
            "Tell the owner the result is 'confirm with the tax office'. Do not give a "
            "confident answer.",
        ]
    return out


def flagged_items(conn):
    """What needs the owner, computed by code from the ledger (not by the model)."""
    from src.estimator.estimator import completeness
    txs = db.list_transactions(conn)
    comp = completeness(conn, txs)
    by_id = {t["id"]: t for t in txs}
    items = []
    for tid, issues in comp["needs"].items():
        t = by_id[tid]
        items.append({"id": tid, "date": t["date"], "amount": naira(t["amount_kobo"]),
                      "counterparty": t["counterparty"], "narration": t["narration"],
                      "issues": issues})
    return items


class Toolbox:
    """Runs tool calls for one agent run and logs every one to the audit log."""

    def __init__(self, conn, categorizer_model=None, bank=None, actor="agent",
                 fixed_assets_kobo=FIXED_ASSETS_KOBO):
        self.conn = conn
        self.categorizer_model = categorizer_model
        self.bank = bank
        self.actor = actor
        self.fixed_assets_kobo = fixed_assets_kobo  # the owner's stated figure (docs/scope.md)
        self.seen = set()  # numbers the model has been shown by tool results
        self.waiting_for_owner = False
        self.questions = []
        self.calls = []

    def call(self, name, args):
        args = args or {}
        error = None
        try:
            if name not in TOOL_NAMES:
                raise ValueError("unknown tool %r" % (name,))
            result = getattr(self, "_" + name)(args)
        except Exception as err:  # reported to the model as a tool error, and logged
            error = "%s: %s" % (type(err).__name__, err)
            result = {"error": error}
        self.seen |= figures.allowed_from(result)
        self.calls.append({"tool": name, "input": args, "error": error})
        db.append_audit(self.conn, self.actor, "agent.tool_call",
                        {"tool": name, "input": args},
                        {"error": error, "result": json.dumps(result, ensure_ascii=False)[:1500]})
        return result, error

    def _intake(self, args):
        return intake(self.conn, since=args.get("since"), bank=self.bank, actor=self.actor)

    def _categorize(self, args):
        return categorize(self.conn, model=self.categorizer_model, actor=self.actor)

    def _lookup_rules(self, args):
        return lookup_rules(self.conn, topic=args.get("topic"), question=args.get("question"))

    def _estimate(self, args):
        assets = args.get("fixed_assets_naira")
        kobo = self.fixed_assets_kobo if assets is None else int(Decimal(str(assets)) * 100)
        return present_estimate(estimate(self.conn, fixed_assets_kobo=kobo, actor=self.actor))

    def _ask_owner(self, args):
        txs = db.list_transactions(self.conn)
        questions = []
        for t in txs:
            if t["category"] == ASK_OWNER:
                options = [a for a in OWNER_ANSWERS
                           if a != ("supplier_payment" if t["direction"] == "in" else "sale")]
                questions.append({"transaction_id": t["id"], "date": t["date"],
                                  "amount": naira(t["amount_kobo"]),
                                  "direction": "money in" if t["direction"] == "in" else "money out",
                                  "counterparty": t["counterparty"] or "(blank)",
                                  "narration": t["narration"] or "(none)",
                                  "why_asked": t["category_reason"], "options": options})
        self.waiting_for_owner = True
        self.questions = questions
        return {"questions": questions, "question_count": len(questions),
                "other_flags": [i for i in flagged_items(self.conn)
                                if "no receipt above the receipt limit" in i["issues"]
                                or "cash entry with no third-party record" in i["issues"]][:15],
                "instruction": "The owner has been asked. Do not give a confident answer; "
                               "summarise what is waiting for the owner."}

    def _draft_message(self, args):
        issue, office = args.get("issue"), args.get("office")
        if issue not in ISSUES:
            raise ValueError("issue must be one of %s" % (ISSUES,))
        routed = route(self.conn, issue)
        if routed["office"] is not None:
            if office not in (None, routed["office"]):
                raise ValueError("the router sends a %r question to %s, not %s"
                                 % (issue, routed["office"], office))
            office = routed["office"]
        elif office not in OFFICES:
            raise ValueError("no route is stored for this issue; office must be one of %s" % (OFFICES,))
        if not args.get("subject") or not args.get("body"):
            raise ValueError("subject and body are required")
        if not db.has_approval(self.conn, "draft_message", issue):
            pending = self.conn.execute(
                "SELECT 1 FROM approvals WHERE kind='draft_message' AND subject=? AND "
                "status='requested'", (issue,)).fetchone()
            if not pending:
                db.request_approval(self.conn, "draft_message", issue, actor=self.actor)
            return {"status": "blocked",
                    "reason": "The owner has not approved drafting this message. An approval "
                              "request is waiting for the owner. Nothing was drafted or sent."}
        extra = figures.unsupported_figures(args["subject"] + " " + args["body"], self.seen)
        if extra:
            return {"status": "rejected",
                    "reason": "The draft states figures no tool result supplied: %s. Use only "
                              "figures from the estimate or lookup_rules results." % extra}
        body = args["body"].rstrip() + "\n\n" + routing_footer(routed) + (
            "\n\n(Prepared by Hartra as guidance only, not tax advice. This is a draft and has "
            "not been sent; it is sent only if the owner approves.)")
        draft_id = db.save_draft(self.conn, {"issue": issue, "office": office,
                                             "subject": args["subject"], "body": body},
                                 actor=self.actor)
        return {"status": "drafted", "draft_id": draft_id, "office": office, "sent": False,
                "routing": routed["note"]}
