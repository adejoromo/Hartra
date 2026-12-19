# Hartra demo script (about three minutes)

Start the app: `py -m uvicorn --factory src.app.main:create_app --port 8000`, open
http://127.0.0.1:8000 on a phone-sized window. `ANTHROPIC_API_KEY` must be set in the environment.
First time only: `py scripts/build_db.py`.

## Say these three limits aloud, at the start and the end
1. **Hartra gives guidance. It is not tax advice.**
2. **The bank data is simulated in this prototype.**
3. **The rules are to be confirmed with the tax office.** Every rule is marked "needs confirmation".

## The story (Ms. Bisi, bakery stall, Ilorin)
1. **Sync.** Press "Sync bank transactions". 50 transactions load; a second press adds nothing.
2. **Transactions.** Every row has a category and a reason, or "Needs your answer".
3. **Flagged.** Six one-tap questions (two are the ambiguous transfers). Answer them. Add the
   three missing supplier receipts and a note on each cash sale. The completeness score reaches 100.
4. **Estimate.** The result is "confirm with the tax office", with two stated reasons: one version
   of the threshold is not in the rulebook, and the rules need confirmation. Every rule shows its
   quote, source file, section and effective date. No tax amount is shown, because the rulebook
   holds no rate.
5. **New data.** Press "Simulate new transactions", then "Run daily check". The agent picks up the
   four new transactions on its own and asks about the new unknown sender.
6. **Approval.** The agent asked to draft a question to the tax office. Nothing is drafted until
   you press "Approve drafting". Run the check again: the draft appears, addressed to the Nigeria
   Revenue Service with the reason and citations. It is a draft only. "Approve and send" is the
   owner's button, and the prototype transmits nothing.
7. **Auditor.** On the Approval screen, turn on "Share access with my auditor", open /auditor
   (same figures, read-only), then turn it off and refresh: access is gone.
8. **Language.** Switch to Yoruba or Hausa. Amounts and citations do not change. The draft notice
   shows because the translations are not yet reviewed.

## If asked
- *Why no tax amount?* No tax rate is in the supplied sources; Hartra will not invent one.
- *Why "confirm with the tax office"?* The small-business definition has one version in the
  rulebook; the other is a known gap (rule 1). Hartra never picks between conflicting rules.
- *Who calculates the numbers?* Plain code. The model explains them and never calculates.
- *What is in the audit log?* Every tool call, owner answer, approval, and auditor access. There is
  no route that edits or deletes it, and the database blocks changes to it.
