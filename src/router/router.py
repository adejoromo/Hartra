"""Step 9 office router: issue type to office, with the stored rules that justify it.

The mapping is small and explicit. Each route cites stored rules (18 for the federal
service, 19 for the State Service) so the owner sees why an office was chosen. If a
supporting rule is missing from the rulebook, no office is chosen. Which office handles
which tax varies by tax and taxpayer type, so every route carries a 'confirm' note.
"""
from src import db
from src.rules.lookup import citation

NRS = "Nigeria Revenue Service"
KWARA = "Kwara State Internal Revenue Service"
OFFICES = (NRS, KWARA)

# issue -> (office, stored rule ids that support the choice)
ROUTES = {
    "threshold_confirmation": (NRS, ("R18", "R2")),
    "records_question": (NRS, ("R18", "R10")),
    "vat_question": (NRS, ("R18",)),
    "state_levy_question": (KWARA, ("R19",)),
}
ISSUES = tuple(ROUTES) + ("other",)

CAUTIONS = {
    NRS: "The Act gives the Nigeria Revenue Service exclusive responsibility for taxes on "
         "companies and power over value added tax. Confirm with the tax office that this "
         "question belongs there.",
    KWARA: "The Act does not name which taxes the State Service collects from a company, and "
           "does not mention Kwara. Confirm with the tax office which state taxes, if any, "
           "apply.",
}


def route(conn, issue):
    """Return {'office', 'rules', 'note'}. office is None when no sourced route exists."""
    if issue not in ISSUES:
        raise ValueError("unknown issue %r; use one of %s" % (issue, ISSUES))
    if issue == "other":
        return {"office": None, "rules": [],
                "note": "No route is stored for this kind of question. The owner chooses the office."}
    office, rule_ids = ROUTES[issue]
    rules = [db.get_rule(conn, rid) for rid in rule_ids]
    if any(r is None for r in rules):
        return {"office": None, "rules": [],
                "note": "A rule that supports this route is not in the rulebook, so no office is chosen."}
    return {"office": office, "rules": [citation(r) for r in rules], "note": CAUTIONS[office]}


def routing_footer(routed):
    """Plain-text 'why this office' lines for the draft, with citations."""
    lines = ["Why this office: " + routed["note"]]
    for r in routed["rules"]:
        lines.append("- %s: %s, %s, effective %s (needs confirmation)"
                     % (r["rule_id"], r["source_file"], r["section"], r["effective_date"]))
    return "\n".join(lines)
