"""Agent tool definition for categorize, and the data side of ask_owner (Step 6 wires it)."""
from src.categorize.categorizer import ASK_OWNER, categorize  # noqa: F401

CATEGORIZE_TOOL = {
    "name": "categorize",
    "description": (
        "Label every uncategorized transaction in the ledger with a category, a one-line "
        "reason and a confidence. High-confidence items are labeled automatically; "
        "low-confidence items are marked ask_owner and must be put to the owner as a "
        "one-tap question. Reuses the owner's earlier answer for the same counterparty. "
        "Call after intake. Returns counts and the ids that need an owner answer."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}
