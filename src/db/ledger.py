"""Hartra Step 1: insert and read functions for the five stores.

Every ledger write appends an audit_log row in the same database transaction, so a write
and its audit entry either both happen or neither does.

The audit log has exactly one write function (append_audit) and one read function
(get_audit_log). There is no update or delete function for it anywhere in the code.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from src.db.schema import SCHEMA

DEFAULT_DB = Path(__file__).resolve().parent.parent.parent / "data" / "hartra.db"

TX_FIELDS = (
    "id", "date", "amount_kobo", "direction", "narration", "counterparty",
    "source", "category", "category_reason", "confidence",
)
EVIDENCE_FIELDS = ("transaction_id", "file_or_note", "status")
RULE_FIELDS = (
    "id", "rule_no", "title", "text", "quote", "source_file", "section", "source_url",
    "effective_date", "version", "status", "conflict_flag", "confirm_with",
)
ASSESSMENT_FIELDS = (
    "period", "turnover_kobo", "fixed_assets_kobo", "estimated_tax_kobo", "rules_used",
)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _json(value):
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def connect(path=DEFAULT_DB):
    """Open the database, creating its folder if needed. Foreign keys are enforced."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) != ":memory:":
        # Write-ahead log: far fewer disk syncs per commit. Still crash-safe for the file.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def _audit(conn, actor, action, before, after):
    """Append one audit row without committing; callers share their own transaction."""
    conn.execute(
        "INSERT INTO audit_log (timestamp, actor, action, before, after)"
        " VALUES (?, ?, ?, ?, ?)",
        (_now(), actor, action, _json(before), _json(after)),
    )


def append_audit(conn, actor, action, before=None, after=None):
    """Append an audit entry (for tool calls, owner answers, approvals, auditor access)."""
    with conn:
        _audit(conn, actor, action, before, after)


def access_is_shared(conn):
    """True when the owner's latest consent event is a grant. Derived from the audit log."""
    row = conn.execute(
        "SELECT action FROM audit_log WHERE action IN ('auditor.access.granted',"
        " 'auditor.access.revoked') ORDER BY id DESC LIMIT 1").fetchone()
    return bool(row) and row[0] == "auditor.access.granted"


def share_access(conn, enabled):
    """Owner shares (or stops sharing) the read-only view. Each change is an audit entry."""
    action = "auditor.access.granted" if enabled else "auditor.access.revoked"
    append_audit(conn, "owner", action, {"was_shared": access_is_shared(conn)},
                 {"shared": bool(enabled)})


def get_audit_log(conn):
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def _get(conn, sql, params):
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row else None


def insert_transaction(conn, tx, actor="agent"):
    row = {k: tx.get(k) for k in TX_FIELDS}
    row["created_at"] = _now()
    with conn:
        conn.execute(
            "INSERT INTO transactions (id, date, amount_kobo, direction, narration,"
            " counterparty, source, category, category_reason, confidence, created_at)"
            " VALUES (:id, :date, :amount_kobo, :direction, :narration, :counterparty,"
            " :source, :category, :category_reason, :confidence, :created_at)",
            row,
        )
        _audit(conn, actor, "transaction.insert", None, row)
    return row["id"]


def get_transaction(conn, tx_id):
    return _get(conn, "SELECT * FROM transactions WHERE id = ?", (tx_id,))


def transaction_ids(conn):
    """Every transaction id already in the ledger (used by the intake deduplicator)."""
    return {row[0] for row in conn.execute("SELECT id FROM transactions")}


def list_transactions(conn):
    rows = conn.execute("SELECT * FROM transactions ORDER BY date, id").fetchall()
    return [dict(r) for r in rows]


def set_category(conn, tx_id, category, reason, confidence, actor="agent"):
    """Label a transaction (or mark it 'ask_owner'). The old and new labels are audited."""
    before = _get(
        conn,
        "SELECT category, category_reason, confidence FROM transactions WHERE id = ?",
        (tx_id,),
    )
    if before is None:
        raise ValueError("unknown transaction: %r" % (tx_id,))
    after = {"category": category, "category_reason": reason, "confidence": confidence}
    with conn:
        conn.execute(
            "UPDATE transactions SET category = :category, category_reason = :category_reason,"
            " confidence = :confidence WHERE id = :id",
            dict(after, id=tx_id),
        )
        _audit(conn, actor, "transaction.categorize", dict(before, id=tx_id), dict(after, id=tx_id))


def remember_counterparty_answer(conn, key, counterparty, answer, actor="owner"):
    """Store the owner's one-tap answer for a counterparty, so it is never asked twice."""
    row = {"counterparty_key": key, "counterparty": counterparty, "answer": answer,
           "created_at": _now()}
    before = get_counterparty_answer(conn, key)
    with conn:
        conn.execute(
            "INSERT INTO counterparty_answers (counterparty_key, counterparty, answer, created_at)"
            " VALUES (:counterparty_key, :counterparty, :answer, :created_at)"
            " ON CONFLICT(counterparty_key) DO UPDATE SET answer = excluded.answer,"
            " counterparty = excluded.counterparty, created_at = excluded.created_at",
            row,
        )
        _audit(conn, actor, "counterparty.answer", before, row)


def get_counterparty_answer(conn, key):
    return _get(conn, "SELECT * FROM counterparty_answers WHERE counterparty_key = ?", (key,))


def request_approval(conn, kind, subject, actor="agent"):
    """Record that the agent needs the owner's approval. Granting is a separate owner action."""
    row = {"kind": kind, "subject": subject, "status": "requested", "actor": actor,
           "created_at": _now()}
    with conn:
        cur = conn.execute(
            "INSERT INTO approvals (kind, subject, status, actor, created_at)"
            " VALUES (:kind, :subject, :status, :actor, :created_at)", row)
        _audit(conn, actor, "approval.requested", None, dict(row, id=cur.lastrowid))
    return cur.lastrowid


def grant_approval(conn, kind, subject):
    """The owner pressed the approval button. Only the owner can grant (enforced by schema)."""
    row = {"kind": kind, "subject": subject, "status": "granted", "actor": "owner",
           "created_at": _now()}
    with conn:
        cur = conn.execute(
            "INSERT INTO approvals (kind, subject, status, actor, created_at)"
            " VALUES (:kind, :subject, :status, :actor, :created_at)", row)
        _audit(conn, "owner", "approval.granted", None, dict(row, id=cur.lastrowid))
    return cur.lastrowid


def has_approval(conn, kind, subject):
    row = conn.execute(
        "SELECT 1 FROM approvals WHERE kind = ? AND subject = ? AND status = 'granted'",
        (kind, subject)).fetchone()
    return row is not None


def save_draft(conn, draft, actor="agent"):
    """Store a drafted message. Status is always 'drafted': nothing here sends anything."""
    row = {k: draft.get(k) for k in ("issue", "office", "subject", "body")}
    row["status"] = "drafted"
    row["created_at"] = _now()
    with conn:
        cur = conn.execute(
            "INSERT INTO drafts (issue, office, subject, body, status, created_at)"
            " VALUES (:issue, :office, :subject, :body, :status, :created_at)", row)
        _audit(conn, actor, "draft.saved", None, dict(row, id=cur.lastrowid))
    return cur.lastrowid


def mark_draft_sent(conn, draft_id):
    """Mark a draft as sent. Needs the owner's granted 'send_message' approval for that draft.

    The prototype transmits nothing: 'sent' records that the owner approved sending.
    """
    if not has_approval(conn, "send_message", str(draft_id)):
        raise PermissionError("The owner has not approved sending draft %s." % draft_id)
    draft = _get(conn, "SELECT * FROM drafts WHERE id = ?", (draft_id,))
    if draft is None:
        raise ValueError("unknown draft: %r" % (draft_id,))
    with conn:
        conn.execute("UPDATE drafts SET status = 'sent' WHERE id = ?", (draft_id,))
        _audit(conn, "owner", "draft.sent", {"id": draft_id, "status": draft["status"]},
               {"id": draft_id, "status": "sent", "transmitted": False})


def list_drafts(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM drafts ORDER BY id").fetchall()]


def insert_evidence(conn, ev, actor="owner"):
    row = {k: ev.get(k) for k in EVIDENCE_FIELDS}
    row["created_at"] = _now()
    with conn:
        cur = conn.execute(
            "INSERT INTO evidence (transaction_id, file_or_note, status, created_at)"
            " VALUES (:transaction_id, :file_or_note, :status, :created_at)",
            row,
        )
        _audit(conn, actor, "evidence.insert", None, dict(row, id=cur.lastrowid))
    return cur.lastrowid


def get_evidence(conn, transaction_id):
    rows = conn.execute(
        "SELECT * FROM evidence WHERE transaction_id = ? ORDER BY id", (transaction_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def insert_rule(conn, rule, actor="agent"):
    row = {k: rule.get(k) for k in RULE_FIELDS}
    if row["conflict_flag"] is None:
        row["conflict_flag"] = 0
    if row["status"] == "verified":
        raise ValueError("Rules are never loaded as verified; only the owner verifies a rule.")
    row["created_at"] = _now()
    with conn:
        conn.execute(
            "INSERT INTO rules (id, rule_no, title, text, quote, source_file, section,"
            " source_url, effective_date, version, status, conflict_flag, confirm_with,"
            " created_at) VALUES (:id, :rule_no, :title, :text, :quote, :source_file,"
            " :section, :source_url, :effective_date, :version, :status, :conflict_flag,"
            " :confirm_with, :created_at)",
            row,
        )
        _audit(conn, actor, "rule.insert", None, row)
    return row["id"]


def get_rule(conn, rule_id):
    return _get(conn, "SELECT * FROM rules WHERE id = ?", (rule_id,))


def set_rule_conflict_flag(conn, rule_id, conflict_flag, actor="agent"):
    """Update a sourced conflict marker and audit the before/after values."""
    if conflict_flag not in (0, 1):
        raise ValueError("conflict_flag must be 0 or 1")
    current = get_rule(conn, rule_id)
    if current is None:
        raise ValueError("unknown rule %r" % rule_id)
    if current["conflict_flag"] == conflict_flag:
        return False
    before = {"id": rule_id, "conflict_flag": current["conflict_flag"]}
    after = {"id": rule_id, "conflict_flag": conflict_flag}
    with conn:
        conn.execute("UPDATE rules SET conflict_flag = ? WHERE id = ?",
                     (conflict_flag, rule_id))
        _audit(conn, actor, "rule.conflict_flag.update", before, after)
    return True


def insert_assessment(conn, assessment, actor="agent"):
    row = {k: assessment.get(k) for k in ASSESSMENT_FIELDS}
    if not isinstance(row["rules_used"], str):
        row["rules_used"] = json.dumps(row["rules_used"])
    row["created_at"] = _now()
    with conn:
        cur = conn.execute(
            "INSERT INTO assessments (period, turnover_kobo, fixed_assets_kobo,"
            " estimated_tax_kobo, rules_used, created_at) VALUES (:period, :turnover_kobo,"
            " :fixed_assets_kobo, :estimated_tax_kobo, :rules_used, :created_at)",
            row,
        )
        _audit(conn, actor, "assessment.insert", None, dict(row, id=cur.lastrowid))
    return cur.lastrowid


def get_assessment(conn, assessment_id):
    return _get(conn, "SELECT * FROM assessments WHERE id = ?", (assessment_id,))
