"""Step 7 owner app: a FastAPI server serving phone-sized screens and a small JSON API.

Run:  py -m uvicorn --factory src.app.main:create_app --port 8000
Then open http://127.0.0.1:8000 (the database is data/hartra.db; nothing opens it on import).

The API has no route that edits or deletes the audit log, and none that sends or files
anything. Drafting needs the owner to press the approval button (POST /api/approve).
Bank data is simulated in the prototype.
"""
import json
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src import db
from src.agent.loop import AnthropicAgentModel, run_agent
from src.agent.tools import flagged_items, naira, present_estimate
from src.categorize import categorizer as cz
from src.categorize.model import AnthropicModel, ModelUnavailable
from src.estimator.estimator import completeness, estimate
from src.intake import evidence, manual
from src.intake.adapter import DEFAULT_SAMPLE, MockBank, MultiFileBank
from src.intake.normalizer import NormalizationError
from src.intake.tool import intake
from src.rules import library as lib
from src.rules.lookup import lookup_rules
from src.settings import FIXED_ASSETS_KOBO

ROOT = Path(__file__).resolve().parent.parent.parent
STATIC = Path(__file__).resolve().parent / "static"
I18N = ROOT / "i18n"
NEW_FEED = ROOT / "data" / "sample_new_transactions.json"
LANGUAGES = ("en", "yo", "ha")


class Answer(BaseModel):
    transaction_id: str
    answer: str


class Note(BaseModel):
    transaction_id: str
    note: str


class CashSale(BaseModel):
    date: str
    amount: str
    narration: str | None = None
    counterparty: str | None = None
    note: str | None = None


class Share(BaseModel):
    enabled: bool


class RunRequest(BaseModel):
    lang: str = "en"


class Approve(BaseModel):
    kind: str
    subject: str


def create_app(db_path=db.ledger.DEFAULT_DB, categorizer_model=None, agent_model=None,
               receipt_dir=evidence.RECEIPT_DIR, new_feed=NEW_FEED, main_feed=None):
    app = FastAPI(title="Hartra", docs_url=None, redoc_url=None)
    app.state.db_path = db_path
    app.state.categorizer_model = categorizer_model
    app.state.agent_model = agent_model
    app.state.receipt_dir = receipt_dir

    boot = db.connect(db_path)
    db.init_db(boot)
    lib.load_rules(boot, actor="agent")
    boot.close()

    def get_conn():
        conn = db.connect(app.state.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def cat_model():
        return app.state.categorizer_model or AnthropicModel()

    @app.exception_handler(ModelUnavailable)
    async def _model_down(_request, err):
        return JSONResponse(status_code=503, content={"detail": "The model is unavailable: %s" % err})

    @app.exception_handler(NormalizationError)
    @app.exception_handler(evidence.EvidenceError)
    @app.exception_handler(cz.CategorizerError)
    async def _bad_input(_request, err):
        return JSONResponse(status_code=400, content={"detail": str(err)})

    # ---- pages and strings -------------------------------------------------------------
    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/i18n/{lang}.json")
    def strings(lang: str):
        if lang not in LANGUAGES:
            raise HTTPException(404, "unknown language")
        base = json.loads((I18N / "en.json").read_text(encoding="utf-8"))
        path = I18N / ("%s.json" % lang)
        if lang != "en" and path.exists():
            base.update(json.loads(path.read_text(encoding="utf-8")))  # English fallback
        return base

    # ---- screen 1: connect and sync ---------------------------------------------------
    @app.get("/api/state")
    def state(conn=Depends(get_conn)):
        txs = db.list_transactions(conn)
        have = db.transaction_ids(conn)
        waiting = len({r["id"] for r in feed_bank(conn).get_transactions()} - have)
        return {"transactions": len(txs), "new_at_bank": waiting,
                "waiting_for_owner": sum(1 for t in txs if t["category"] == cz.ASK_OWNER),
                "uncategorized": sum(1 for t in txs if t["category"] is None),
                "bank_data_simulated": True}

    def feed_bank(conn):
        """The simulated bank: the sample feed, plus the new batch once it has been released."""
        paths = [main_feed or DEFAULT_SAMPLE]
        released = conn.execute(
            "SELECT 1 FROM audit_log WHERE action = 'feed.release' LIMIT 1").fetchone()
        if released:
            paths.append(new_feed)
        return MultiFileBank(paths)

    @app.post("/api/sync")
    def sync(conn=Depends(get_conn)):
        result = intake(conn, bank=feed_bank(conn), actor="owner")
        labeled = cz.categorize(conn, model=cat_model(), actor="agent")
        labeled.pop("asked_ids", None)
        return {"intake": {k: result[k] for k in ("added", "skipped", "rejected")},
                "categorize": labeled}

    @app.post("/api/simulate")
    def simulate(conn=Depends(get_conn)):
        """Simulate new bank transactions arriving at the bank (prototype only).

        They are not loaded here. The next sync, or the agent's daily check, picks them up.
        """
        records = json.loads(Path(new_feed).read_text(encoding="utf-8"))
        already = conn.execute(
            "SELECT 1 FROM audit_log WHERE action = 'feed.release' LIMIT 1").fetchone()
        if not already:
            db.append_audit(conn, "owner", "feed.release", None, {"records": len(records)})
        return {"released": 0 if already else len(records), "already_released": bool(already)}

    @app.post("/api/cash")
    def add_cash(sale: CashSale, conn=Depends(get_conn)):
        out = manual.add_cash_sale(conn, sale.date, sale.amount, sale.narration,
                                   sale.counterparty, sale.note, actor="owner")
        cz.categorize(conn, model=cat_model(), actor="agent")
        return out

    @app.post("/api/agent/run")
    def agent_run(body: RunRequest | None = None, conn=Depends(get_conn)):
        model = app.state.agent_model or AnthropicAgentModel()
        res = run_agent(conn, model, categorizer_model=cat_model(), bank=feed_bank(conn),
                        actor="agent", lang=body.lang if body and body.lang in LANGUAGES else "en")
        return {k: res[k] for k in ("status", "summary", "steps", "tool_calls", "waiting_for_owner",
                                    "unsupported_figures_in_summary")} | {
            "flagged_count": len(res["flagged"]), "drafts": res["drafts"]}

    # ---- screen 2: transactions -------------------------------------------------------
    def transactions_payload(conn):
        txs = db.list_transactions(conn)
        needs = completeness(conn, txs)["needs"]
        return [{"id": t["id"], "date": t["date"], "amount": naira(t["amount_kobo"]),
                 "direction": t["direction"], "counterparty": t["counterparty"],
                 "narration": t["narration"], "source": t["source"], "category": t["category"],
                 "reason": t["category_reason"], "confidence": t["confidence"],
                 "flags": needs.get(t["id"], [])} for t in txs]

    @app.get("/api/transactions")
    def transactions(conn=Depends(get_conn)):
        return transactions_payload(conn)

    # ---- screen 3: flagged items ------------------------------------------------------
    @app.get("/api/flagged")
    def flagged(conn=Depends(get_conn)):
        questions = []
        for t in db.list_transactions(conn):
            if t["category"] == cz.ASK_OWNER:
                drop = "supplier_payment" if t["direction"] == "in" else "sale"
                questions.append({"transaction_id": t["id"], "date": t["date"],
                                  "amount": naira(t["amount_kobo"]), "direction": t["direction"],
                                  "counterparty": t["counterparty"] or "", "narration": t["narration"] or "",
                                  "why": t["category_reason"],
                                  "options": [a for a in cz.OWNER_ANSWERS if a != drop]})
        evidence_items = [i for i in flagged_items(conn)
                          if "no receipt above the receipt limit" in i["issues"]
                          or "cash entry with no third-party record" in i["issues"]]
        return {"questions": questions, "evidence": evidence_items}

    @app.post("/api/answer")
    def answer(body: Answer, conn=Depends(get_conn)):
        applied = cz.record_owner_answer(conn, body.transaction_id, body.answer, actor="owner")
        return {"applied_to": applied}

    @app.post("/api/note")
    def note(body: Note, conn=Depends(get_conn)):
        evidence.attach_note(conn, body.transaction_id, body.note, actor="owner")
        return {"ok": True}

    @app.post("/api/receipt")
    def receipt(transaction_id: str = Form(...), file: UploadFile = File(...),
                conn=Depends(get_conn)):
        data = file.file.read()
        evidence.attach_receipt(conn, transaction_id, file.filename, data, actor="owner",
                                receipt_dir=app.state.receipt_dir)
        return {"ok": True}

    # ---- screen 4: estimate and readiness --------------------------------------------
    def estimate_payload(conn):
        raw = estimate(conn, fixed_assets_kobo=FIXED_ASSETS_KOBO, actor="owner", save=False,
                       audit=False)
        shown = present_estimate(raw)
        shown.pop("next_steps", None)  # instructions for the agent, not for the owner
        rules = lookup_rules(conn)
        estimate_rules = [r for r in rules["rules"] if r["rule_no"] in range(1, 14)]
        estimate_gaps = [g for g in rules["gaps"] if g["rule_no"] in range(1, 14)]
        return {"estimate": shown, "rules": estimate_rules, "gaps": estimate_gaps,
                "has_conflict": rules["has_conflict"], "bank_data_simulated": True,
                "needs_confirmation": rules["confirm_with_tax_office"]}

    @app.get("/api/estimate")
    def estimate_view(conn=Depends(get_conn)):
        return estimate_payload(conn)

    # ---- auditor: read-only view, shared by the owner, revocable -------------------------
    @app.get("/api/auditor/status")
    def auditor_status(conn=Depends(get_conn)):
        return {"shared": db.access_is_shared(conn)}

    @app.post("/api/auditor/share")
    def auditor_share(body: Share, conn=Depends(get_conn)):
        db.share_access(conn, body.enabled)
        return {"shared": db.access_is_shared(conn)}

    @app.get("/auditor")
    def auditor_page():
        return FileResponse(STATIC / "auditor.html")

    @app.get("/api/auditor/view")
    def auditor_view(conn=Depends(get_conn)):
        """Same figures as the owner, read-only. Every attempt is logged."""
        if not db.access_is_shared(conn):
            db.append_audit(conn, "auditor", "auditor.denied", None, {"reason": "not shared"})
            raise HTTPException(403, "The owner has not shared access, or has revoked it.")
        db.append_audit(conn, "auditor", "auditor.view", None, {"screens": "all"})
        return {"read_only": True, "transactions": transactions_payload(conn),
                "estimate": estimate_payload(conn),
                "audit_log": [{k: a[k] for k in ("id", "timestamp", "actor", "action")}
                              for a in db.get_audit_log(conn)][-200:]}

    # ---- screen 5: approval ------------------------------------------------------------
    @app.get("/api/approvals")
    def approvals(conn=Depends(get_conn)):
        rows = [dict(r) for r in conn.execute("SELECT * FROM approvals ORDER BY id")]
        granted = {(r["kind"], r["subject"]) for r in rows if r["status"] == "granted"}
        pending, seen = [], set()
        for r in rows:
            key = (r["kind"], r["subject"])
            if r["status"] == "requested" and key not in granted and key not in seen:
                pending.append({"kind": r["kind"], "subject": r["subject"],
                                "requested_at": r["created_at"]})
                seen.add(key)
        return {"pending": pending, "granted": sorted("%s:%s" % k for k in granted),
                "drafts": db.list_drafts(conn)}

    @app.post("/api/approve")
    def approve(body: Approve, conn=Depends(get_conn)):
        """The owner pressed the approval button for a request the agent made."""
        asked = conn.execute("SELECT 1 FROM approvals WHERE kind=? AND subject=? AND "
                             "status='requested'", (body.kind, body.subject)).fetchone()
        if not asked:
            raise HTTPException(404, "There is no pending approval request for that item.")
        db.grant_approval(conn, body.kind, body.subject)
        return {"granted": True}

    @app.post("/api/drafts/{draft_id}/send")
    def send_draft(draft_id: int, conn=Depends(get_conn)):
        """The owner pressed 'approve and send'. The prototype transmits nothing."""
        draft = next((d for d in db.list_drafts(conn) if d["id"] == draft_id), None)
        if draft is None:
            raise HTTPException(404, "There is no such draft.")
        if draft["status"] == "sent":
            raise HTTPException(409, "That draft was already marked as sent.")
        db.grant_approval(conn, "send_message", str(draft_id))
        db.mark_draft_sent(conn, draft_id)
        return {"status": "sent", "transmitted": False}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
