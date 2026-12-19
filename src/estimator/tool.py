"""Agent tool definition for estimate (Step 6 wires it)."""
from src.estimator.estimator import estimate  # noqa: F401

ESTIMATE_TOOL = {
    "name": "estimate",
    "description": (
        "Compute turnover, expenses, net position, the small-business threshold state and a "
        "completeness score from the ledger. This is plain code: report its numbers exactly "
        "and never calculate or invent a figure yourself. The state is one of: likely "
        "qualifies, likely does not qualify, confirm with the tax office. If the state is "
        "'confirm with the tax office' or items need an owner answer, stop and ask the owner. "
        "No tax amount is returned unless a stored rule provides a rate."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "fixed_assets_naira": {
                "type": "number",
                "description": "Total fixed assets in naira, only if the owner states a new "
                               "figure. Omit to use the owner's stated figure on file.",
            }
        },
        "required": [],
    },
}
