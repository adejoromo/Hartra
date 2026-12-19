# Hartra: step-by-step implementation guide

Build order for the Kwara SME tax-readiness agent, written for a one-hour hackathon build.

## How to use this guide

Each step lists what it depends on, what to build, and a check that tells you it is done. Do not start a step until the steps it depends on pass their check. Most failed builds come from skipping this order: a screen built before the data exists, or an agent built before its tools work.

## Dependency map

| Step | Build | Depends on | Why it must come first |
| --- | --- | --- | --- |
| 0 | Freeze scope | nothing | Every later choice (rules, data, screens) depends on it |
| 1 | Data model and ledger | 0 | Everything reads from or writes to it |
| 2 | Rule library | 0, 1 | The agent must cite rules, so they must exist before it runs |
| 3 | Bank adapter and intake | 1 | Nothing to categorize without transactions |
| 4 | Categorizer | 1, 3 | Needs transactions to label |
| 5 | Rules lookup and estimator | 2, 4 | Needs labeled transactions and stored rules |
| 6 | Agent loop | 3, 4, 5 | The agent can only orchestrate tools that already work |
| 7 | Owner app | 1, 6 | A screen needs real data and agent output to show |
| 8 | Scheduler | 6 | It triggers the agent, so the agent comes first |
| 9 | Office router | 2, 6 | Needs the rule library and the agent |
| 10 | Auditor view | 1, 7 | Reuses the ledger and the owner screens |
| 11 | Languages | 7 | Needs finished interface text to translate |
| 12 | End-to-end test and rehearsal | all of the above | Tests the whole chain |

Steps 8, 9, 10 and 11 do not depend on each other, so they can run in parallel if you are working as a team.

## Step 0: Freeze the scope (5 minutes)

**Depends on:** nothing.

**Build:**

- Pick one jurisdiction: Kwara State, Nigeria.
- Pick one user: a small shop owner or freelancer.
- Write the single demo story, for example: a trader who is near the small-business threshold, has three payments without receipts, and does not know which office to ask.
- List the 10 to 15 rules the story needs, and nothing more.

**Done when:** the story, the user, and the rule list fit on half a page and everyone on the team agrees.

## Step 1: Data model and ledger (5 to 8 minutes)

**Depends on:** Step 0.

**Build** five stores (SQLite or JSON files are enough):

- transactions: id, date, amount, narration, counterparty, source (bank, cash, receipt photo), category, category\_reason, confidence
- evidence: transaction\_id, file or note, status (present or missing)
- rules: id, text, source URL, effective date, version, status (verified or needs confirmation)
- assessments: period, turnover, fixed assets, estimated tax, rules used
- audit\_log: timestamp, actor (owner, agent, auditor), action, before, after

Make the audit log append-only. Never update or delete rows in it.

**Done when:** you can insert a transaction, read it back, and see a matching audit log entry.

## Step 2: Rule library (8 minutes)

**Depends on:** Steps 0 and 1.

**Build:** enter your 10 to 15 rules with a source link and an effective date for each. Include these cases, because they drive the demo:

- The small-company threshold. Sources conflict: one version of the law sets the corporate income tax exemption at ₦50 million turnover, while the administration Act and some summaries use ₦100 million with fixed assets under ₦250 million. Store both as separate entries and mark the status as “needs confirmation”.
- The exclusion of professional services from the small business definition.
- The VAT filing exemption for small businesses.
- The filing penalty for late returns.

Verify every rule against the official text or the tax office before the demo. Do not rely on summaries, including this guide.

**Done when:** every rule has a source and a date, and the conflicting threshold appears as two entries.

## Step 3: Bank adapter and intake (8 minutes)

**Depends on:** Step 1.

**Build:**

- A `BankAdapter` interface with one method, `get_transactions(since)`.
- A `MockBank` that reads about 50 sample transactions from a JSON file.
- A normalizer that converts every transaction to one standard shape.
- A deduplicator that skips ids already in the ledger.
- Manual entry for cash sales and an upload for receipt photos, so the app does not depend on a bank feed alone.

Make the sample data tell the demo story: clear sales and expenses, two ambiguous transfers, three payments above your receipt limit with no receipt, one duplicate, some with no narration, and turnover close to the threshold.

**Done when:** one sync loads the sample transactions into the ledger, and a second sync adds nothing new.

## Step 4: Categorizer (8 minutes)

**Depends on:** Steps 1 and 3.

**Build:** a prompt that returns, for each transaction, a category, a one-line reason, and a confidence score. Then add the rules for missing descriptions:

- High confidence: label it automatically and show the reason.
- Low confidence: mark it as needing an answer, and ask in one tap (sale, supplier payment, personal, not sure).
- Remember the owner’s answer per counterparty, so the same question is not asked twice.
- Never invent a business purpose. If the agent cannot tell, it asks.

**Done when:** every sample transaction has a label or an “ask the owner” flag, and a repeated counterparty reuses the earlier answer.

## Step 5: Rules lookup and estimator (10 minutes)

**Depends on:** Steps 2 and 4.

**Build:**

- Rules lookup: given a category or question, return the matching rules with their sources and dates, and flag any conflict.
- Estimator: plain code, not the model, that totals turnover and fixed assets and computes the estimate. The model explains the number but never calculates it.
- A threshold check that returns one of three states: likely qualifies, likely does not qualify, or confirm with the tax office (used whenever the rules conflict).

**Done when:** the demo data produces the confirm-with-the-tax-office state, and changing one amount changes the estimate correctly.

## Step 6: Agent loop (10 minutes)

**Depends on:** Steps 3, 4 and 5.

**Build:**

- A system prompt that states the goal (get this business tax-ready), the boundaries (guidance only, never file or send without approval), and the rule to cite sources.
- Tool definitions for intake, categorize, rules lookup, and estimate, each with a clear description.
- The loop: send the goal and history, run any tool the model requests, return the result, repeat until the model finishes or a step limit is reached.
- Escalation: when confidence is low or rules conflict, the agent stops and asks the owner instead of producing a confident answer.
- Re-planning: when turnover nears a threshold or a rule changes, the agent adds a step (look up both rule versions, draft a question for the tax office).
- Log every tool call to the audit log.

**Done when:** one run on the sample data ends with a summary, a list of flagged items, and a full trail in the audit log.

## Step 7: Owner app (10 minutes)

**Depends on:** Steps 1 and 6.

**Build** five screens and keep them simple:

1. Connect and sync, with a Simulate new transactions button.
2. Transactions, showing category, reason, and any flag.
3. Flagged items, with one-tap answers and a receipt upload.
4. Estimate and readiness, showing the tax estimate, the threshold state, and a completeness score.
5. Approval, a single button that the owner must press before anything is drafted for filing or sent.

**Done when:** the owner can complete the whole demo story using only these screens.

## Step 8: Scheduler (5 minutes)

**Depends on:** Step 6.

**Build:** a Run daily check button that starts the agent loop, plus a timer if time allows. Use the Simulate new transactions button to feed it new data during the demo.

**Done when:** pressing the button makes the agent pick up new transactions and change its plan without further input.

## Step 9: Office router (5 minutes)

**Depends on:** Steps 2 and 6.

**Build:** a small mapping from issue type to office (for example, federal revenue service or the Kwara State Internal Revenue Service), and a drafted message the owner can review. Confirm which office handles which tax before the demo, since this varies by tax and taxpayer type.

**Done when:** the threshold conflict produces a drafted question addressed to the right office, which only sends after the owner approves.

## Step 10: Auditor view (5 minutes)

**Depends on:** Steps 1 and 7.

**Build:** a read-only page over the same ledger, with an owner-controlled Share access toggle that can be revoked. Log every grant, view, and revocation in the audit log.

**Done when:** the auditor sees the same figures as the owner, cannot edit anything, and loses access when the owner revokes it.

## Step 11: Languages (10 minutes, parallel with Steps 8 to 10)

**Depends on:** Step 7.

**Build:**

- A language switcher for English, Yoruba, and Hausa.
- One strings file per language for the interface text, covering only what the demo screens use.
- A line in the agent prompt: reply in the chosen language, keep numbers, naira amounts and official names exactly as written, and give rule citations in English.
- A fallback to English if a string is missing.
- A review of the 15 to 20 key tax terms by a native speaker.

**Done when:** the full demo story runs in each language with amounts and citations unchanged.

## Step 12: End-to-end test and rehearsal (10 minutes)

**Depends on:** all earlier steps.

**Check in this order:**

1. Run the demo story once, start to finish, on a phone-sized screen.
2. Confirm the amounts match between the ledger, the estimate, and the auditor view.
3. Confirm every rule shown has a source and date.
4. Confirm nothing is drafted or sent without pressing the approval button.
5. Rehearse the pitch twice, and name the limits aloud: guidance only, simulated bank data, rules to be confirmed with the tax office.

## If you only have 60 minutes

The work above is more than an hour, so protect the core and cut in this order.

**Protect (the chain that proves it works):** Steps 0, 1, 2 (shortened), 3, 4, 5, 6, then a minimal Step 7 with three screens.

**Cut in this order when time runs short:**

1. The second language. Keep one language working well, and show the switcher.
2. The auditor view. Show it as a read-only screen over the same data, without the consent toggle.
3. The office router logic. Show a prepared drafted message instead of building the mapping.
4. The timer in Step 8. Keep only the button.

**Never cut:** the approval step, the source citation on each rule, exact math in code, and the audit log. These are what make the system trustworthy, and they are what judges will probe.

## Final checklist before the demo

- Every number on screen comes from the estimator, not the model.
- Every rule shown has a source and an effective date.
- The conflicting threshold shows as “confirm with the tax office”.
- Low-confidence transactions are asked about, not guessed.
- Approval is required before any filing draft or message.
- The pitch states clearly that Hartra gives guidance, is not tax advice, and uses simulated bank data in the prototype.
