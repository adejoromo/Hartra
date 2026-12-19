"""Step 7 check: the owner completes the whole demo story through the app's own endpoints.

Starts the real server on a throwaway database (never data/hartra.db), then drives it over
HTTP with the real models: sync, answer the flagged questions, add receipts and notes, read
the estimate, run the agent, hit the approval gate, approve, and read the draft.
Sends simulated sample data to the Anthropic API. Run:  py scripts/check_app.py
"""
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import uvicorn  # noqa: E402

from src import db  # noqa: E402
from src.app.main import create_app  # noqa: E402

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
failures = []


def check(ok, name, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"  {detail}" if detail else ""))
    if not ok:
        failures.append(name)


tmp = tempfile.TemporaryDirectory()
db_path = Path(tmp.name) / "story.db"
app = create_app(db_path=db_path, receipt_dir=Path(tmp.name) / "receipts")
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
for _ in range(100):
    if server.started:
        break
    time.sleep(0.1)

client = httpx.Client(base_url=BASE, timeout=300)
try:
    page = client.get("/")
    check(page.status_code == 200 and "banner.simulated" in page.text, "the page is served with the simulated-data banner")

    s = client.post("/api/sync").json()
    check(s["intake"]["added"] == 50, "screen 1: sync loads the sample transactions", str(s["intake"]))
    check(client.post("/api/sync").json()["intake"]["added"] == 0, "screen 1: a second sync adds nothing")
    tx = client.get("/api/transactions").json()
    check(len(tx) == 50 and all(t["category"] for t in tx), "screen 2: every transaction shows a category or an ask flag",
          f"{len(tx)} rows")

    flagged = client.get("/api/flagged").json()
    questions = flagged["questions"]
    print(f"INFO  flagged: {len(questions)} questions, {len(flagged['evidence'])} missing records")
    for q in questions:
        if q["transaction_id"] not in {x["transaction_id"] for x in client.get("/api/flagged").json()["questions"]}:
            continue  # already resolved by a remembered answer for the same counterparty
        answer = "personal" if q["counterparty"].startswith("Aunty") else (
            "sale" if q["direction"] == "in" else "supplier_payment")
        client.post("/api/answer", json={"transaction_id": q["transaction_id"], "answer": answer})
    left = client.get("/api/flagged").json()
    check(left["questions"] == [], "screen 3: one-tap answers clear every question")

    for item in left["evidence"]:
        if "no receipt above the receipt limit" in item["issues"]:
            r = client.post("/api/receipt", data={"transaction_id": item["id"]},
                            files={"file": ("receipt.jpg", b"\xff\xd8simulated", "image/jpeg")})
            assert r.status_code == 200, r.text
        elif "cash entry with no third-party record" in item["issues"]:
            client.post("/api/note", json={"transaction_id": item["id"], "note": "weekly sales book"})
    after = client.get("/api/flagged").json()
    check(after["evidence"] == [], "screen 3: receipt uploads and notes clear every missing record")

    rel = client.post("/api/simulate").json()
    check(rel["released"] == 4 and client.get("/api/state").json()["transactions"] == 50,
          "screen 1: Simulate new transactions releases 4 at the bank without loading them", str(rel))
    est = client.get("/api/estimate").json()
    e = est["estimate"]
    print("INFO  estimate:", {k: e[k] for k in ("turnover", "annualised_turnover", "expenses", "net_position",
                                               "completeness_score", "threshold_state")})
    check(e["completeness_score"].startswith("100"), "screen 4: completeness is 100 after the owner fixes everything",
          e["completeness_score"])
    check(e["threshold_state"] == "confirm with the tax office", "screen 4: the threshold state is 'confirm with the tax office'")
    check(all(r["quote"] and r["source_file"] and r["section"] and r["effective_date"] for r in est["rules"]),
          "screen 4: every rule shown has a source, a section and an effective date")
    check(est["needs_confirmation"] and est["bank_data_simulated"], "screen 4: confirm and simulated flags are on")

    def naira(text):
        return round(float(text.replace("N", "").replace(",", "")), 2)

    ledger_sales = sum(naira(t["amount"]) for t in client.get("/api/transactions").json()
                       if t["direction"] == "in" and t["category"] == "sale")
    check(abs(ledger_sales - naira(e["turnover"])) < 0.005,
          "amounts match: ledger sales equal the estimate's turnover", f"{ledger_sales:,.2f} = {e['turnover']}")

    run1 = client.post("/api/agent/run").json()
    print("INFO  agent run 1:", run1["status"], run1["tool_calls"])
    check(run1["drafts"] == [], "screen 5: nothing is drafted before the owner approves")
    check(not run1["unsupported_figures_in_summary"], "the agent summary states no figure a tool did not supply",
          str(run1["unsupported_figures_in_summary"]))
    pending = client.get("/api/approvals").json()["pending"]
    check(client.get('/api/state').json()['transactions'] == 54 and len(pending) >= 1, "screen 5: the daily check picked up the 4 new transactions and the draft request is waiting", str(pending))

    if pending:
        p = pending[0]
        check(client.post("/api/approve", json={"kind": p["kind"], "subject": p["subject"]}).status_code == 200,
              "screen 5: the owner presses Approve")
        run2 = client.post("/api/agent/run").json()
        print("INFO  agent run 2:", run2["status"], run2["tool_calls"])
        drafts = client.get("/api/approvals").json()["drafts"]
        check(len(drafts) >= 1 and all(d["status"] == "drafted" for d in drafts),
              "after approval the agent writes a draft, still unsent", f"{len(drafts)} draft(s)")
        if drafts:
            print("\n--- draft ---\n" + drafts[0]["office"] + "\n" + drafts[0]["subject"] + "\n" + drafts[0]["body"] + "\n-------------\n")
    # Step 10 and 12: the auditor sees the same figures, read-only, and loses access on revoke.
    check(client.get("/api/auditor/view").status_code == 403, "auditor: blocked until the owner shares")
    client.post("/api/auditor/share", json={"enabled": True})
    aud = client.get("/api/auditor/view").json()
    check(aud["transactions"] == client.get("/api/transactions").json()
          and aud["estimate"] == client.get("/api/estimate").json(),
          "auditor: the same transactions and the same estimate as the owner sees")
    check(client.post("/api/auditor/view").status_code == 405, "auditor: cannot change anything")
    client.post("/api/auditor/share", json={"enabled": False})
    check(client.get("/api/auditor/view").status_code == 403, "auditor: loses access when the owner revokes")

    # Step 9 and 12: sending is the owner's button, and the prototype transmits nothing.
    drafts_now = client.get("/api/approvals").json()["drafts"]
    if drafts_now:
        check(drafts_now[0]["office"] in ("Nigeria Revenue Service", "Kwara State Internal Revenue Service")
              and "Why this office" in drafts_now[0]["body"],
              "router: the draft is addressed to an office, with the reason and rule citations")
        sent = client.post(f"/api/drafts/{drafts_now[0]['id']}/send").json()
        check(sent == {"status": "sent", "transmitted": False}, "send: only on the owner's button, and nothing is transmitted")
finally:
    client.close()
    server.should_exit = True
    thread.join(timeout=10)

conn = db.connect(db_path)
log = db.get_audit_log(conn)
actors = {a["actor"] for a in log}
sent = conn.execute("SELECT COUNT(*) FROM drafts WHERE status = 'sent'").fetchone()[0]
conn.close()
check(sent <= 1, "at most the one draft the owner chose to send is marked sent", str(sent))
check({"owner", "agent"} <= actors, "the audit log records owner and agent actions", f"{len(log)} entries")
tmp.cleanup()
if failures:
    print(f"\ncheck_app: {len(failures)} failure(s)")
    sys.exit(1)
print("\ncheck_app: all checks passed")
