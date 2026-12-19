"""Step 4 categorizer and the data side of ask_owner.

For each transaction the model returns a category, a one-line reason and a confidence
score. High confidence is labeled automatically. Low confidence becomes 'ask_owner' with a
one-tap question (sale, supplier payment, personal, not sure). The owner's answer is
remembered per counterparty, so the same question is not asked twice. The model never
invents a business purpose: if it cannot tell, the transaction is asked, not guessed.
Every model reply is validated against a schema; one retry, then the item is flagged.
No tax figure appears in any prompt.
"""
import json
import re

from src import db
from src.categorize.model import AnthropicModel

ASK_OWNER = "ask_owner"
EXPENSE_CATEGORIES = ("flour", "sugar", "butter", "gas", "packaging", "delivery",
                      "stall_fee", "other_expense")
IN_CATEGORIES = ("sale", "personal")
MODEL_CATEGORIES = ("sale", "personal", "unclear") + EXPENSE_CATEGORIES
OWNER_ANSWERS = ("sale", "supplier_payment", "personal", "not_sure")
# Hartra's own cut-off for labeling without asking. It is not a tax figure.
CONFIDENCE_THRESHOLD = 0.75
BATCH_SIZE = 25
MAX_REASON_CHARS = 200

SYSTEM_PROMPT = """You label bank and cash transactions for a small bakery business (bread, \
cakes, small chops) so its owner can get tax-ready. You give guidance only, not tax advice.

For every transaction return a category, a one-line reason and a confidence between 0 and 1.

Categories:
- sale: money in from a customer for bakery goods.
- flour, sugar, butter, gas, packaging, delivery, stall_fee: money out for that expense.
- other_expense: money out that is clearly a business cost but none of the above.
- personal: clearly not for the business.
- unclear: you cannot tell.

Rules:
- Use only the fields given (date, amount, direction, narration, counterparty, source).
- Never invent a business purpose. A blank narration or a name that could be a customer or a \
family member is "unclear" with low confidence.
- Direction 'in' can only be sale, personal or unclear. Direction 'out' can only be an \
expense category, personal or unclear.
- Do not state any tax rule, tax rate or tax threshold.
- Reply with JSON only, no prose and no code fence: a list with one object per transaction, \
in this form: {"id": "<id>", "category": "<category>", "reason": "<one short line>", \
"confidence": <0 to 1>}"""


class CategorizerError(RuntimeError):
    pass


def counterparty_key(name):
    """Normalised counterparty name used to remember owner answers. None when blank."""
    if not name:
        return None
    key = re.sub(r"[^a-z0-9 ]+", " ", str(name).lower())
    key = re.sub(r"\s+", " ", key).strip()
    return key or None


def _allowed_for(direction):
    return ("sale", "personal", "unclear") if direction == "in" else (
        ("personal", "unclear") + EXPENSE_CATEGORIES)


def _prompt_for(batch):
    rows = [{
        "id": t["id"], "date": t["date"], "amount_naira": t["amount_kobo"] / 100,
        "direction": t["direction"], "narration": t["narration"] or "",
        "counterparty": t["counterparty"] or "", "source": t["source"],
    } for t in batch]
    return "Label these transactions:\n" + json.dumps(rows, ensure_ascii=False)


def parse_and_validate(text, batch):
    """Return (results_by_id, errors). results hold only items that passed the schema."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except ValueError as err:
        return {}, ["reply is not valid JSON: %s" % err]
    if not isinstance(data, list):
        return {}, ["reply must be a JSON list"]
    by_id = {t["id"]: t for t in batch}
    results, errors = {}, []
    for item in data:
        if not isinstance(item, dict):
            errors.append("each item must be an object")
            continue
        tid = item.get("id")
        if tid not in by_id:
            errors.append("unknown id %r" % (tid,))
            continue
        category, reason, conf = item.get("category"), item.get("reason"), item.get("confidence")
        if category not in MODEL_CATEGORIES:
            errors.append("%s: category %r is not allowed" % (tid, category))
        elif not isinstance(reason, str) or not reason.strip():
            errors.append("%s: reason must be a non-empty string" % tid)
        elif isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
            errors.append("%s: confidence must be a number from 0 to 1" % tid)
        else:
            results[tid] = {"category": category, "reason": reason.strip()[:MAX_REASON_CHARS],
                            "confidence": float(conf)}
    for tid in by_id:
        if tid not in results and not any(e.startswith(str(tid)) for e in errors):
            errors.append("%s: missing from the reply" % tid)
    return results, errors


def _classify_batch(model, batch):
    """One call plus at most one retry. Returns (results_by_id, model_calls, invalid_ids)."""
    prompt = _prompt_for(batch)
    calls = 1
    results, errors = parse_and_validate(model.complete(SYSTEM_PROMPT, prompt), batch)
    if len(results) < len(batch):
        calls += 1
        retry = prompt + "\n\nYour previous reply had these problems, fix them and answer " \
            "again for every id:\n- " + "\n- ".join(errors[:10])
        again, errors = parse_and_validate(model.complete(SYSTEM_PROMPT, retry), batch)
        for tid, res in again.items():
            results.setdefault(tid, res)
    invalid = [t["id"] for t in batch if t["id"] not in results]
    return results, calls, invalid


def _apply_model_result(conn, tx, res, actor):
    if res["category"] not in _allowed_for(tx["direction"]) or res["category"] == "unclear" \
            or res["confidence"] < CONFIDENCE_THRESHOLD:
        reason = "Asking the owner: " + res["reason"]
        db.set_category(conn, tx["id"], ASK_OWNER, reason, res["confidence"], actor=actor)
        return "asked"
    db.set_category(conn, tx["id"], res["category"], res["reason"], res["confidence"], actor=actor)
    return "labeled"


def _answer_category(answer, direction):
    """Category for an owner answer, or None when it cannot apply to this direction."""
    if answer == "personal":
        return "personal"
    if answer == "sale" and direction == "in":
        return "sale"
    if answer == "supplier_payment" and direction == "out":
        return "supplier_payment"
    return None


def _apply_answer(conn, tx, answer, actor, reason):
    cat = _answer_category(answer, tx["direction"])
    if cat is None:
        reason = "Still asking: the answer %r does not fit this %s transaction." % (
            answer, "money-in" if tx["direction"] == "in" else "money-out") \
            if answer != "not_sure" else "Owner is not sure; still needs an answer."
        db.set_category(conn, tx["id"], ASK_OWNER, reason, None, actor=actor)
        return "asked"
    db.set_category(conn, tx["id"], cat, reason, 1.0, actor=actor)
    return "reused"


def categorize(conn, model=None, actor="agent"):
    """Label every uncategorized transaction. Returns counts and the ids to ask about."""
    model = model if model is not None else AnthropicModel()
    todo = [t for t in db.list_transactions(conn) if t["category"] is None]
    counts = {"labeled": 0, "asked": 0, "reused": 0, "flagged_invalid": 0, "model_calls": 0}
    pending = []
    for tx in todo:
        key = counterparty_key(tx["counterparty"])
        memory = db.get_counterparty_answer(conn, key) if key else None
        if memory:
            reason = "Owner answered %r for %s earlier." % (memory["answer"], memory["counterparty"])
            outcome = _apply_answer(conn, tx, memory["answer"], actor, reason)
            counts["reused" if outcome == "reused" else "asked"] += 1
        else:
            pending.append(tx)
    for i in range(0, len(pending), BATCH_SIZE):
        batch = pending[i:i + BATCH_SIZE]
        results, calls, invalid = _classify_batch(model, batch)
        counts["model_calls"] += calls
        for tx in batch:
            if tx["id"] in invalid:
                db.set_category(conn, tx["id"], ASK_OWNER,
                                "Asking the owner: the model reply could not be validated.",
                                None, actor=actor)
                counts["flagged_invalid"] += 1
                counts["asked"] += 1
            else:
                counts[_apply_model_result(conn, tx, results[tx["id"]], actor)] += 1
    asked_ids = [t["id"] for t in db.list_transactions(conn) if t["category"] == ASK_OWNER]
    counts["asked_ids"] = asked_ids
    db.append_audit(conn, actor, "tool.categorize", {"to_categorize": len(todo)},
                    {k: v for k, v in counts.items() if k != "asked_ids"})
    return counts


def record_owner_answer(conn, tx_id, answer, actor="owner"):
    """Apply the owner's one-tap answer and remember it for the counterparty.

    Also resolves the same counterparty's other transactions that are waiting on an answer.
    """
    if answer not in OWNER_ANSWERS:
        raise CategorizerError("answer must be one of %s" % (OWNER_ANSWERS,))
    tx = db.get_transaction(conn, tx_id)
    if tx is None:
        raise CategorizerError("unknown transaction: %r" % (tx_id,))
    key = counterparty_key(tx["counterparty"])
    targets = [tx]
    if key:
        db.remember_counterparty_answer(conn, key, tx["counterparty"], answer, actor=actor)
        targets += [t for t in db.list_transactions(conn)
                    if t["id"] != tx_id and t["category"] == ASK_OWNER
                    and counterparty_key(t["counterparty"]) == key]
    reason = "Owner answered %r." % answer
    affected = []
    for t in targets:
        _apply_answer(conn, t, answer, actor, reason)
        affected.append(t["id"])
    db.append_audit(conn, actor, "owner.answer", {"transaction": tx_id},
                    {"answer": answer, "applied_to": affected})
    return affected
