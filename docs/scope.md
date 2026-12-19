# Hartra scope (Step 0)

Frozen scope for the hackathon build. Every later choice (rules, data, screens) depends on this file. Do not change it without the owner's approval.

## Jurisdiction

Kwara State, Nigeria.

## User

A small business owner: Ms. Bisi.

## Demo story

Ms. Bisi runs a bakery stall in an Ilorin market selling bread, cakes, and small chops. She registered her business as a limited company with the CAC three months ago. Most customers pay by bank transfer, and the rest pay cash. She records her cash sales by hand each week and keeps photos of supplier receipts. Her annual revenue is near the small-business tax threshold, but her records have gaps:

* Three supplier payments (flour, sugar, and packaging) have no receipts.
* Two bank transfers have unclear senders (possibly customers or family).
* Several transfers have no notes.

Because of this, she is unsure if she qualifies as a small business, needs to register for VAT, or should contact the federal revenue service or the Kwara State Internal Revenue Service.

## Business type (assumption)

Limited company registered with the CAC. If the source texts only cover companies, or her status is unclear, the agent flags that her status needs confirmation. It does not assume.

## Intake paths

* Primary: bank transfers through the mock bank adapter.
* Secondary: manual cash-sale entry and receipt photo upload.
* Cash entries carry the flag "no third-party record" unless a note or photo is attached.

## Sample data spec (about 50 transactions, 3 months)

* Roughly 70% bank transfers and 30% cash.
* Exactly 3 supplier payments (flour, sugar, packaging) above the receipt limit with no receipt.
* Exactly 2 ambiguous transfers: one from a family-sounding name, one from an unknown name.
* At least 4 transfers with no narration.
* 1 duplicate transaction.
* Expenses: flour, sugar, butter, gas, packaging, delivery, stall fee.
* Turnover set inside the conflict zone between the two threshold versions, so the check lands on "confirm with the tax office".
* A script must count each planted case and confirm it matches this spec.

**Receipt limit:** ₦100,000 (owner-approved demo setting; Hartra's receipt reminder threshold, not a legal requirement; simulated)

**Turnover target:** ₦72,900,000 (owner-approved demo figure for the simulated business, annualised from 3 months of sample sales; compare against both sourced threshold versions, which remain subject to confirmation)

**Fixed assets (demo):** ₦6,500,000 (owner-approved simulated figure for ovens, a mixer and display units; treated as the owner's stated figure, not read from any record)

## Rule list (20 candidates)

The agent extracts these only from the supplied source files in `source_texts/md/` and `source_texts/json/`. Any rule not found in the sources is logged as a gap, not filled from memory. Status is always "needs confirmation" until the owner verifies it against the PDF.

**A. Small business status**
1. Small-company threshold, version A (Act No. 7: ₦50 million turnover and ₦250 million fixed-asset ceiling)
2. Small-company threshold, version B (₦100 million turnover, fixed assets under ₦250 million)
3. Professional services exclusion from the small business definition
4. How turnover is measured (period and what income counts)
5. What happens when a business crosses the threshold during the year

**B. VAT**
6. VAT registration requirement
7. VAT filing exemption for small businesses
8. VAT rate
9. VAT-exempt items (relevant to food and bakery goods)

**C. Records and evidence**
10. Duty to keep books and records
11. How long records must be kept
12. Evidence needed to support an expense claim
13. Treatment of cash transactions and undocumented payments

**D. Filing and penalties**
14. Annual return filing deadline
15. Late filing penalty
16. Penalty for failing to keep records or for under-declaring

**E. Registration and offices**
17. Tax identification number requirement
18. Taxes collected by the federal revenue service
19. Taxes collected by the Kwara State Internal Revenue Service
20. Obligations that follow CAC company registration (tax ID, filing duties)

## Notes on the rules

* Rules 1 and 2 conflict and must be stored as two separate entries, both marked "needs confirmation". This drives the "confirm with the tax office" state.
* Rules 5 and 20 may not exist in the sources. Drop them if they are not found.
* Rule 13 remains a gap until an applicable source establishes the treatment of cash and undocumented payments.
* Rules 18 and 19 feed the office router and must come from official sources.

## Non-negotiables

* Every number on screen comes from the estimator code, not the model.
* Every rule shown has a source, a page or section, and an effective date.
* Low-confidence transactions are asked about, not guessed.
* Nothing is drafted for filing or sent without the owner pressing the approval button.
* The audit log is append-only.

## Language priority

English first, then Yoruba. Hausa is the first to cut if time runs short.

## Pitch limits (state aloud)

* Hartra gives guidance. It is not tax advice.
* The prototype uses simulated bank data.
* Rules are to be confirmed with the tax office.
