<div align="center">

<h1>Hartra <sup>✳</sup></h1>

<p><strong>From transaction noise to tax-readiness clarity.</strong></p>
<p>An evidence-first assistant prototype for small businesses in Kwara State, Nigeria.</p>

<p>
  <a href="#the-journey">The journey</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#safety-is-a-feature">Safety</a> ·
  <a href="#project-map">Project map</a>
</p>

<img src="docs/assets/hartra-flow.svg" alt="Animated flow showing records moving through intake, careful categorization, and cited rule checks." width="100%" />

<p>
  <kbd>Python 3</kbd>&nbsp;
  <kbd>SQLite</kbd>&nbsp;
  <kbd>Simulated bank feed</kbd>&nbsp;
  <kbd>Owner in control</kbd>
</p>

</div>

---

## A calmer way to get records ready

Hartra helps organize a small business’s transactions, highlight evidence gaps,
and prepare questions for review. It keeps uncertainty visible instead of
pretending every transaction or tax rule is clear.

<table>
  <tr>
    <td width="50%">
      <h3>01 · Bring records together</h3>
      Import a simulated bank feed, record cash sales, and attach notes or receipt files.
    </td>
    <td width="50%">
      <h3>02 · Make uncertainty visible</h3>
      Normalize and deduplicate transactions; send unclear or low-confidence items to the owner.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>03 · Ground every answer</h3>
      Look up stored rules with citations, conflicts, and gaps clearly identified.
    </td>
    <td width="50%">
      <h3>04 · Keep the owner in control</h3>
      Calculate totals in code and preserve an append-only audit trail. Nothing is filed or sent automatically.
    </td>
  </tr>
</table>

## The journey

1. **Intake** — load simulated bank transactions or enter a cash sale.
2. **Normalize** — convert records to one standard shape and skip duplicate IDs.
3. **Categorize** — propose a category with a reason and confidence; route uncertainty to `ask_owner`.
4. **Review** — surface missing evidence, rule conflicts, and unsourced gaps.
5. **Estimate** — calculate ledger totals with plain code; keep decisions with the owner.

### Inside the demo dataset

The sample scenario follows **Ms. Bisi**, a bakery-stall owner in Ilorin. The values below
describe simulated test data—not legal facts, thresholds, or advice.

<table>
  <tr>
    <td align="center"><h2>50</h2>unique transactions</td>
    <td align="center"><h2>70 / 30</h2>bank / cash split</td>
    <td align="center"><h2>2</h2>ambiguous transfers</td>
    <td align="center"><h2>3</h2>supplier payments without receipts</td>
    <td align="center"><h2>1</h2>duplicate in the feed</td>
  </tr>
</table>

Run the sample-data check to see the current counts and validate the planted cases.

## Safety is a feature

- **Guidance only.** Hartra is not tax advice and does not file returns.
- **Simulated feed.** There is no live bank connection in this prototype.
- **No invented certainty.** Unclear transactions are asked about, not guessed.
- **Sources stay visible.** Rules carry citations and remain subject to confirmation.
- **Approval stays human.** The agent does not file or send on the owner’s behalf.
- **Secrets stay out of source.** Live model access reads `ANTHROPIC_API_KEY` from the environment.

> **Scope note:** this repository contains the Python and SQLite core plus verification
> scripts; it does not currently include an owner-facing web app. Live categorization
> and agent checks send the included simulated transactions to Anthropic. Do not use
> real customer or bank data with those checks.

## Quick start

From the repository root, use Python 3:

```powershell
# Create the local SQLite database and load the rule library
py scripts/build_db.py

# Run the local tests and sample-data acceptance check
py -m unittest discover -v
py scripts/check_sample_data.py
```

The sample-data check uses an in-memory database. It does not overwrite the local
database. Unit tests for intake and categorization run without an API key.

### Optional · live model checks

The categorizer and agent checks use the Anthropic API. Install the SDK and configure
`ANTHROPIC_API_KEY` in your environment using your preferred secure method:

```powershell
py -m pip install anthropic
py scripts/check_categorize.py
py scripts/check_agent.py
```

Do not put API keys in source files, screenshots, or commits.

## Checks

```powershell
py -m unittest discover -v
py scripts/check_sample_data.py
py scripts/check_estimate.py
```

The estimate check uses a deterministic test labeler and an in-memory database.
The categorization and agent checks are live-model checks and require
`ANTHROPIC_API_KEY`.

## Project map

<details>
  <summary><strong>Browse source folders</strong></summary>

```text
src/
├── agent/       # Tool-using assistant, prompts, safe figure handling
├── categorize/ # Confidence checks and remembered owner answers
├── db/          # SQLite schema, ledger, append-only audit log
├── estimator/   # Deterministic totals and readiness calculations
├── intake/      # Mock bank, normalization, deduplication, evidence
└── rules/       # Stored rule library and citation-aware lookup

data/            # Simulated transactions, seeded rules, local database
docs/            # Project scope, implementation guide, animated flow
scripts/         # Database setup and acceptance checks
tests/           # Unit tests for the core modules
```

</details>

---

<div align="center">

**Careful with the data. Clear about the unknowns. Always owner-led.**

</div>