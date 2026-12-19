"""Step 11 live check: the agent replies in Yoruba and Hausa with amounts and citations unchanged.

Uses an in-memory database per language and the real models (sends simulated sample data to
the Anthropic API). The Yoruba and Hausa replies are drafts: they still need a native speaker.
Run from the project root:  py scripts/check_language.py
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import db  # noqa: E402
from src.agent.loop import AnthropicAgentModel, run_agent  # noqa: E402
from src.agent.tools import present_estimate  # noqa: E402
from src.categorize.model import AnthropicModel, ModelUnavailable  # noqa: E402
from src.estimator.estimator import estimate  # noqa: E402
from src.rules import library as lib  # noqa: E402
from src.settings import FIXED_ASSETS_KOBO  # noqa: E402

failures = []


def check(ok, name, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"  {detail}" if detail else ""))
    if not ok:
        failures.append(name)


for lang, name in (("yo", "Yoruba"), ("ha", "Hausa")):
    conn = db.connect(":memory:")
    db.init_db(conn)
    lib.load_rules(conn)
    try:
        res = run_agent(conn, AnthropicAgentModel(), categorizer_model=AnthropicModel(), lang=lang)
    except ModelUnavailable as err:
        print("FAIL  model call failed:", err)
        sys.exit(1)
    est = present_estimate(estimate(conn, fixed_assets_kobo=FIXED_ASSETS_KOBO, save=False, audit=False))
    text = res["summary"]
    print(f"\n--- {name} summary ---\n{text}\n-----------------------\n")
    check(res["status"] in ("done", "waiting_for_owner"), f"{name}: the run finished", res["status"])
    for label, key in (("turnover", "turnover"), ("annualised turnover", "annualised_turnover"),
                       ("expenses", "expenses")):
        check(est[key] in text, f"{name}: the {label} amount appears exactly as the estimator wrote it", est[key])
    check("Nigeria-Tax-Act-2025.md" in text and "s.147" in text,
          f"{name}: the rule citation (file and section) is in English and unchanged")
    check("2025-06-26" in text, f"{name}: the effective date is unchanged")
    check(not res["unsupported_figures_in_summary"], f"{name}: no figure that a tool did not supply",
          str(res["unsupported_figures_in_summary"]))
    check(res["drafts"] == [], f"{name}: nothing was drafted without approval")
    conn.close()

if failures:
    print(f"\ncheck_language: {len(failures)} failure(s)")
    sys.exit(1)
print("\ncheck_language: all checks passed (translations are drafts; native-speaker review still needed)")
