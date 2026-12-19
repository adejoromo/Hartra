"""Step 5 estimator: plain code, no model. Turnover, expenses and the threshold check.

The model explains these numbers; it never calculates or invents them.

Money is integer kobo. Threshold figures are not written in this file: they are read from
the quote of the stored small-business rule, so every figure traces to a cited source.
No applicable company income-tax rate is used by this estimator, so estimated_tax is None
with a stated reason. VAT is a separate tax and its rate is not used as an income-tax rate.

Threshold check states:
  likely qualifies | likely does not qualify | confirm with the tax office
The third is used whenever the rules conflict, a version of the rule is missing from the
rulebook, fixed assets are unknown, or pending owner answers could change the result.
"""
import json
import re
from datetime import date
from decimal import Decimal

from src import db
from src.categorize.categorizer import ASK_OWNER, EXPENSE_CATEGORIES
from src.intake import evidence
from src.rules import library as lib
from src.settings import RECEIPT_LIMIT_KOBO

QUALIFIES = "likely qualifies"
NOT_QUALIFY = "likely does not qualify"
CONFIRM = "confirm with the tax office"

EXPENSE_SET = set(EXPENSE_CATEGORIES) | {"supplier_payment"}
TURNOVER_RE = re.compile(r"turnover of N([\d,]+(?:\.\d+)?)", re.IGNORECASE)
ASSETS_RE = re.compile(
    r"fixed assets (?:of )?(?:not more than|not exceeding|not to exceed|under|below) "
    r"N([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
THRESHOLD_RULE_NOS = (1, 2)


def _kobo(naira_text):
    return int((Decimal(naira_text.replace(",", "")) * 100).to_integral_value())


def parse_threshold(rule):
    """Turnover and fixed-asset limits (kobo) read from a stored rule's quote, or None."""
    quote = rule["quote"] or ""
    turnover = TURNOVER_RE.search(quote)
    if not turnover:
        return None
    assets = ASSETS_RE.search(quote)
    return {"rule_id": rule["id"], "turnover_limit_kobo": _kobo(turnover.group(1)),
            "fixed_assets_limit_kobo": _kobo(assets.group(1)) if assets else None}


def period_info(transactions):
    """First and last date, days covered, whole months covered and the annualising factor."""
    dates = sorted(date.fromisoformat(t["date"]) for t in transactions)
    if not dates:
        return {"start": None, "end": None, "days": 0, "months": 0}
    days = (dates[-1] - dates[0]).days + 1
    months = max(1, int(Decimal(days) / (Decimal(365) / 12) + Decimal("0.5")))
    return {"start": dates[0].isoformat(), "end": dates[-1].isoformat(), "days": days,
            "months": months}


def _annualise(kobo, months):
    return (kobo * 12 + months // 2) // months  # integer, rounded half up


def completeness(conn, transactions, receipt_limit_kobo=RECEIPT_LIMIT_KOBO):
    """Share of transactions with nothing to fix, and what needs attention, by id."""
    needs = {}
    for t in transactions:
        issues = []
        if t["category"] in (None, ASK_OWNER):
            issues.append("needs an owner answer")
        if t["direction"] == "out" and t["amount_kobo"] >= receipt_limit_kobo \
                and not evidence.has_third_party_record(conn, t["id"]):
            issues.append("no receipt above the receipt limit")
        if t["source"] == "cash" and not evidence.has_third_party_record(conn, t["id"]):
            issues.append("cash entry with no third-party record")
        if issues:
            needs[t["id"]] = issues
    total = len(transactions)
    score = 100 if not total else (100 * (total - len(needs)) + total // 2) // total
    return {"score": score, "items_total": total, "items_needing_attention": len(needs),
            "needs": needs}


def threshold_check(conn, annual_low_kobo, annual_high_kobo, fixed_assets_kobo=None):
    """Compare annualised turnover with each stored version of the small-business rule."""
    stored = {r["rule_no"]: r for r in lib.list_rules(conn) if r["rule_no"] in THRESHOLD_RULE_NOS}
    reasons, versions = [], []
    conflict = any(r["conflict_flag"] for r in stored.values())
    for no in THRESHOLD_RULE_NOS:
        if no not in stored:
            reasons.append("Rule %d (a version of the small-company threshold) is not in the "
                           "rulebook yet, so the versions cannot be compared." % no)
    if conflict:
        reasons.append("Stored threshold rules conflict.")
    for rule in stored.values():
        limits = parse_threshold(rule)
        if limits is None:
            reasons.append("The stored text of rule %s has no readable threshold." % rule["id"])
            continue
        lim = limits["turnover_limit_kobo"]
        if annual_high_kobo <= lim:
            turnover_side = "within"
        elif annual_low_kobo > lim:
            turnover_side = "over"
        else:
            turnover_side = "straddles"
            reasons.append("Pending owner answers could move turnover across the %s limit."
                           % rule["id"])
        assets_side = "not applicable"
        if limits["fixed_assets_limit_kobo"] is not None:
            if fixed_assets_kobo is None:
                assets_side = "unknown"
                reasons.append("Fixed assets are not recorded, and %s also has a fixed-asset "
                               "limit." % rule["id"])
            else:
                assets_side = "within" if fixed_assets_kobo <= limits["fixed_assets_limit_kobo"] \
                    else "over"
        versions.append(dict(limits, turnover=turnover_side, fixed_assets=assets_side))
    if reasons or conflict:
        state = CONFIRM
    elif all(v["turnover"] == "within" and v["fixed_assets"] in ("within", "not applicable")
             for v in versions):
        state = QUALIFIES
    elif all(v["turnover"] == "over" or v["fixed_assets"] == "over" for v in versions):
        state = NOT_QUALIFY
    else:
        state = CONFIRM
        reasons.append("The stored threshold versions point to different results.")
    return {"state": state, "reasons": reasons, "versions": versions,
            "rule_ids": sorted(r["id"] for r in stored.values())}


def estimate(conn, fixed_assets_kobo=None, actor="agent", save=True, audit=True):
    """Totals, threshold state and completeness for the ledger as it stands."""
    txs = db.list_transactions(conn)
    period = period_info(txs)
    sales = sum(t["amount_kobo"] for t in txs if t["direction"] == "in" and t["category"] == "sale")
    pending_in = sum(t["amount_kobo"] for t in txs
                     if t["direction"] == "in" and t["category"] in (None, ASK_OWNER))
    expenses = sum(t["amount_kobo"] for t in txs
                   if t["direction"] == "out" and t["category"] in EXPENSE_SET)
    pending_out = sum(t["amount_kobo"] for t in txs
                      if t["direction"] == "out" and t["category"] in (None, ASK_OWNER))
    by_category = {}
    for t in txs:
        if t["direction"] == "out" and t["category"] in EXPENSE_SET:
            by_category[t["category"]] = by_category.get(t["category"], 0) + t["amount_kobo"]
    months = period["months"] or 1
    annual_low = _annualise(sales, months)
    annual_high = _annualise(sales + pending_in, months)
    check = threshold_check(conn, annual_low, annual_high, fixed_assets_kobo)
    result = {
        "period": period,
        "turnover_kobo": sales,
        "turnover_pending_owner_answers_kobo": pending_in,
        "annualised_turnover_kobo": annual_low,
        "annualised_turnover_if_pending_are_sales_kobo": annual_high,
        "annualisation_note": "Turnover for %d month(s) of records scaled to 12 months."
                              % period["months"],
        "fixed_assets_kobo": fixed_assets_kobo,
        "fixed_assets_note": "Fixed assets are not recorded." if fixed_assets_kobo is None
        else "Fixed assets as supplied by the owner.",
        "expenses_kobo": expenses,
        "expenses_pending_owner_answers_kobo": pending_out,
        "expenses_by_category_kobo": by_category,
        "net_position_kobo": sales - expenses,
        "estimated_tax_kobo": None,
        "estimated_tax_note": "Company income tax is not calculated; the stored VAT rate "
                              "does not determine income tax.",
        "threshold": check,
        "completeness": completeness(conn, txs),
        "guidance_only": "Guidance only, not tax advice. Confirm with the tax office.",
    }
    if save and txs:
        rules_used = {"rules": check["rule_ids"],
                      "fixed_assets_recorded": fixed_assets_kobo is not None,
                      "threshold_state": check["state"]}
        result["assessment_id"] = db.insert_assessment(conn, {
            "period": "%s to %s" % (period["start"], period["end"]),
            "turnover_kobo": sales,
            "fixed_assets_kobo": fixed_assets_kobo or 0,
            "estimated_tax_kobo": None,
            "rules_used": json.dumps(rules_used),
        }, actor=actor)
    if audit:
        db.append_audit(conn, actor, "tool.estimate", {"fixed_assets_kobo": fixed_assets_kobo},
                        {"turnover_kobo": sales, "threshold_state": check["state"],
                         "completeness": result["completeness"]["score"]})
    return result
