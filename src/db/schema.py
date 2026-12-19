"""Hartra Step 1 schema. Money is stored as integer kobo (no float math).

audit_log is append-only. Triggers abort any UPDATE or DELETE. A third trigger blocks
INSERT OR REPLACE onto an existing id, because SQLite does not fire delete triggers for
REPLACE unless recursive_triggers is on. This protects against application code and plain
SQL on the connection; someone with raw file access could still drop the table.
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id              TEXT PRIMARY KEY,
    date            TEXT NOT NULL,
    amount_kobo     INTEGER NOT NULL CHECK (amount_kobo >= 0),
    direction       TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    narration       TEXT,
    counterparty    TEXT,
    source          TEXT NOT NULL CHECK (source IN ('bank', 'cash', 'receipt_photo')),
    category        TEXT,
    category_reason TEXT,
    confidence      REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id TEXT NOT NULL REFERENCES transactions(id),
    file_or_note   TEXT,
    status         TEXT NOT NULL CHECK (status IN ('present', 'missing')),
    created_at     TEXT NOT NULL,
    CHECK (status = 'missing' OR file_or_note IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS rules (
    id             TEXT PRIMARY KEY,
    rule_no        INTEGER CHECK (rule_no IS NULL OR rule_no BETWEEN 1 AND 20),
    title          TEXT NOT NULL,
    text           TEXT NOT NULL,
    quote          TEXT,
    source_file    TEXT,
    section        TEXT,
    source_url     TEXT,
    effective_date TEXT,
    version        TEXT,
    status         TEXT NOT NULL CHECK (status IN ('needs confirmation', 'verified', 'gap')),
    conflict_flag  INTEGER NOT NULL DEFAULT 0 CHECK (conflict_flag IN (0, 1)),
    confirm_with   TEXT,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assessments (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    period             TEXT NOT NULL,
    turnover_kobo      INTEGER NOT NULL,
    fixed_assets_kobo  INTEGER NOT NULL,
    estimated_tax_kobo INTEGER,
    rules_used         TEXT NOT NULL,
    created_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS counterparty_answers (
    counterparty_key TEXT PRIMARY KEY,
    counterparty     TEXT NOT NULL,
    answer           TEXT NOT NULL CHECK (answer IN ('sale', 'supplier_payment', 'personal', 'not_sure')),
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    subject    TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('requested', 'granted')),
    actor      TEXT NOT NULL CHECK (actor IN ('owner', 'agent', 'auditor')),
    created_at TEXT NOT NULL,
    CHECK (status = 'requested' OR actor = 'owner')
);

CREATE TABLE IF NOT EXISTS drafts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    issue      TEXT NOT NULL,
    office     TEXT NOT NULL,
    subject    TEXT NOT NULL,
    body       TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('drafted', 'sent')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    actor     TEXT NOT NULL CHECK (actor IN ('owner', 'agent', 'auditor')),
    action    TEXT NOT NULL,
    before    TEXT,
    after     TEXT
);

CREATE TRIGGER IF NOT EXISTS audit_log_block_update BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only: update not allowed');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_block_delete BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only: delete not allowed');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_block_replace BEFORE INSERT ON audit_log
WHEN EXISTS (SELECT 1 FROM audit_log WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only: cannot overwrite an existing entry');
END;
"""
