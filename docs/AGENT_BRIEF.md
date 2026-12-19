# AGENT_BRIEF.md

Read this file first. It tells you what you are building, how to work, and what you must never do.

## 1. What you are building

**Hartra** is a tax-readiness agent for small businesses in Kwara State, Nigeria. It pulls in a business's transactions, labels them, checks them against stored tax rules, estimates the position, flags what is unclear, and drafts questions to the right tax office. It gives guidance only. It is not tax advice.

Demo user: Ms. Bisi, a bakery owner in Ilorin. Her full story, the rule list, and the sample data spec are in `docs/scope.md`. That file is the frozen scope. Do not change it.

This is a one-hour hackathon build. Speed matters, but the order and the checks matter more.

## 2. Files to read, in this order

1. `docs/scope.md` (story, user, rule list, sample data spec)
2. `docs/implementation-guide.md` (build order, "done when" checks, cut order)
3. `data/source_texts/SOURCES.md` (which tax files exist, their dates, current or superseded)
4. `data/source_texts/md/` and `source_texts/json/` (supplied tax texts and targeted extractions)
5. The corresponding official PDF when available; the PDF is authoritative

## 3. How to work

- Follow the step order in `docs/implementation-guide.md`. Do not start a step until the steps it depends on pass their "done when" check.
- Do one step at a time. Before each step, write a short plan (a few lines) and show it. After each step, run its check and show the real output. Do not say something works unless you ran it.
- Keep each step small. If a check fails twice, stop, show me the error and the relevant file, and propose the smallest fix. Do not rewrite the module.
- Do not build features that are not in the guide or in `docs/scope.md`.
- Stop and wait for my go-ahead at these points: after the read-only inspection, after rule extraction, and after Step 6.

## 4. Stack

- Language: Python 3.
- Storage: SQLite.
- Web app: a simple server (Flask or FastAPI) serving phone-sized HTML screens. Keep the frontend plain HTML, CSS and JavaScript.
- Model calls: the Anthropic API, with the key read from the `ANTHROPIC_API_KEY` environment variable. Never write a key into any file.
- Models at runtime: `claude-haiku-5-5` for categorizing transactions and for plain-language explanations. `claude-sonnet-5-5` for the agent loop if it is available, otherwise Haiku with a low step limit.
- If I name a different stack, follow that instead.

## 5. Non-negotiables

These four are never cut, even when time runs short.

1. **Approval gate.** Nothing is drafted for filing or sent without the owner pressing the approval button. The agent never files or sends on its own.
2. **Citations.** Every rule shown anywhere carries its source, page or section, and effective date.
3. **Math in code.** Turnover, fixed assets, and the tax estimate are computed by plain code in the estimator. The model explains numbers. It never calculates them and never invents them.
4. **Append-only audit log.** Every tool call, owner answer, approval, and auditor access is logged. There is no update or delete path for the audit log.

## 6. Tax rules: strict handling

Tax content is the highest-risk part of this project. Follow these rules exactly.

- Extract rules only from supplied Markdown sources and explicitly scoped JSON extractions. Never fill a rule from memory or general knowledge.
- If a rule on the list in `docs/scope.md` is not in the files, list it as a **gap**. Do not guess it, and do not drop it silently.
- Every rule entry must contain: plain-language text, source file, page or section reference, URL if known, effective date, version, and status. Use a verbatim quote where the source provides one; clearly label extracted summaries as non-verbatim and require confirmation against the official PDF.
- Status is always `needs confirmation`. **Never set a rule to `verified`.** Only the owner does that, after checking the PDF.
- If two sources disagree, create **separate entries** and set a conflict flag. Do not choose one. The small-company threshold is expected to conflict (one source with a lower turnover figure, another with a higher turnover figure plus a fixed-assets limit). The conflict drives the "confirm with the tax office" state.
- The Markdown files are machine conversions of PDFs and may contain errors. The PDFs are the authority. If a table looks broken, a number looks garbled, or a figure looks inconsistent with another source, flag it to me. Do not use it.
- If `SOURCES.md` marks a file as superseded, do not extract from it except to record the conflict.
- After extraction, write `scripts/check_quotes.py` to confirm every quote or clearly identified summary appears in its cited source file and section or extraction key. Run it and fix failures. Then produce a review table (rule, quote or summary, source, page, status) for me to check.
- Do not state a tax figure in any prompt, UI string, or message unless it comes from a stored rule or from the estimator.

## 7. Behavior of the agent you build

- Goal in the system prompt: get this business tax-ready. Boundaries: guidance only, cite sources, never file or send without approval.
- Never invent a business purpose for a transaction. If confidence is low, mark it "ask the owner" and offer a one-tap answer (sale, supplier payment, personal, not sure). Remember the answer per counterparty so the same question is not asked twice.
- When rules conflict or confidence is low, stop and ask the owner. Do not produce a confident answer.
- The threshold check returns one of three states: likely qualifies, likely does not qualify, or confirm with the tax office. Use the third whenever rules conflict.
- Validate every JSON output from a model against a schema. Retry once on failure, then flag the item.
- Set a step limit on the agent loop. Log every tool call.
- If the owner chooses Yoruba or Hausa, the agent replies in that language but keeps numbers, naira amounts, and official names exactly as written, and gives rule citations in English.

## 8. If time runs short

Protect, in order: Steps 0 to 6, then a minimal Step 7 with three screens (sync, flagged items, estimate and readiness), plus the approval button.

Cut in this order:

1. The Hausa language. Keep English and Yoruba, then cut Yoruba to the switcher only if needed.
2. The auditor consent toggle. Show a read-only screen over the same data.
3. The office router logic. Use a prepared drafted message instead.
4. The scheduler timer. Keep only the "Run daily check" button.

Never cut the four non-negotiables in section 5.

## 9. Sample data

- Generate `data/sample_transactions.json` in a separate pass from the spec in `docs/scope.md`.
- Write `scripts/check_sample_data.py` to count each planted case (missing receipts, ambiguous transfers, blank narrations, duplicate, transfer/cash split) and confirm they match the spec.
- If the receipt limit or turnover target in `docs/scope.md` is blank, stop and ask me. Do not invent either.

## 10. Languages

- English first, then Yoruba, then Hausa.
- Interface strings live in `i18n/*.json`. Fall back to English if a string is missing.
- Yoruba and Hausa tax terms are drafts. Flag them for native-speaker review. Do not present them as final.

## 11. Pitch limits (the app must reflect these)

- Show "Guidance only, not tax advice" on the estimate screen.
- Show that bank data is simulated in the prototype.
- Show "confirm with the tax office" wherever a rule is marked `needs confirmation`.

## 12. When you are unsure

Ask me. For anything involving a tax rule, a number, an office, or a translation, a short question is always better than a guess.

## 13. First task

Do not build anything yet. Do this and stop:

1. Read the files in section 2.
2. List each file in `data/source_texts/md/` and `source_texts/json/`: title, issuer, date, what it covers, and whether it has page markers, section headings, or extraction keys.
3. Flag any conversion problems you can see (broken tables, garbled numbers, missing sections).
4. Tell me which of the 20 rules in `docs/scope.md` you can find and which are gaps.
5. Give me your build plan, following the guide's step order.

Then wait for my go-ahead.
