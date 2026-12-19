"""Step 6 live check: one agent run on the sample data.

Uses an in-memory database (never data/hartra.db), the real agent model and the real
categorizer, so it sends the simulated sample data to the Anthropic API.
Done when: the run ends with a summary, a list of flagged items and a full audit trail.
Run from the project root:  py scripts/check_agent.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import db  # noqa: E402
from src.agent.loop import AnthropicAgentModel, run_agent  # noqa: E402
from src.categorize.model import AnthropicModel, ModelUnavailable  # noqa: E402
from src.rules import library as lib  # noqa: E402

failures = []


def check(ok, name, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"  {detail}" if detail else ""))
    if not ok:
        failures.append(name)


conn = db.connect(":memory:")
db.init_db(conn)
lib.load_rules(conn)
agent_model = AnthropicAgentModel()
try:
    res = run_agent(conn, agent_model, categorizer_model=AnthropicModel())
except ModelUnavailable as err:
    print("FAIL  model call failed:", err)
    sys.exit(1)

log = db.get_audit_log(conn)
actions = [a["action"] for a in log]
print("INFO  model used:", agent_model.fallback if agent_model.using_fallback else agent_model.model)
print("INFO  status:", res["status"], "| steps:", res["steps"])
print("INFO  tool calls:", res["tool_calls"])
print("INFO  drafts saved:", len(res["drafts"]), "| approvals:",
      conn.execute("SELECT status, COUNT(*) FROM approvals GROUP BY status").fetchall())
print("\n--- agent summary ---\n" + res["summary"] + "\n---------------------\n")

check(res["status"] in ("done", "waiting_for_owner"), "the run finished inside the step limit", res["status"])
check(bool(res["summary"].strip()), "the run ends with a summary")
check(len(res["flagged"]) > 0, "it lists flagged items", f"{len(res['flagged'])} items")
for tool in ("intake", "categorize", "estimate"):
    check(tool in res["tool_calls"], f"the agent called {tool}")
check("ask_owner" in res["tool_calls"] and res["waiting_for_owner"],
      "it stopped to ask the owner (low confidence / unresolved rules)")
check(actions.count("agent.tool_call") == len(res["tool_calls"]),
      "every tool call is in the audit log", f"{actions.count('agent.tool_call')} entries")
check(not res["tool_errors"], "no tool errors", str([e["error"] for e in res["tool_errors"]]))
check(res["drafts"] == [], "nothing was drafted or sent without the owner's approval")
check(not res["unsupported_figures_in_summary"], "every figure in the summary came from a tool result",
      str(res["unsupported_figures_in_summary"]))
check("agent.run.start" in actions and "agent.run.end" in actions, "run start and end are logged")
check("tool.intake" in actions and "tool.categorize" in actions and "tool.estimate" in actions,
      "each tool's own audit entry is present")

if failures:
    print(f"\ncheck_agent: {len(failures)} failure(s)")
    sys.exit(1)
print("\ncheck_agent: all checks passed")
