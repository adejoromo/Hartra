"""Step 5 agent tool: lookup_rules.

Given a topic or a question, returns the matching stored rules with their citations, flags
any conflict, and lists the rules that are gaps for that topic. Every rule returned carries
its source file, section, effective date, version and source quote or clearly identified
extraction summary. Nothing here states a tax rule from memory: it only reads the rules
table and the seed's gap list.
"""
import re

from src.rules import library as lib

TOPICS = {
    "small_business": (1, 2, 3, 4, 5),
    "vat": (6, 7, 8, 9),
    "records": (10, 11, 12, 13),
    "filing": (14, 15, 16),
    "registration": (17, 18, 19, 20),
}

LOOKUP_RULES_TOOL = {
    "name": "lookup_rules",
    "description": (
        "Look up stored tax rules with their citations (source, section, effective date, "
        "quote). Pass a topic (small_business, vat, records, filing, registration) or a "
        "free-text question. The result flags conflicts and lists rules that are not in the "
        "rulebook yet (gaps). Every rule is 'needs confirmation': tell the owner to confirm "
        "with the tax office. Never state a tax figure that did not come from this result "
        "or from the estimate tool."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "topic": {"type": "string", "enum": sorted(TOPICS)},
            "question": {"type": "string",
                         "description": "Free-text question; matched against rule titles and text."},
        },
        "required": [],
    },
}


def citation(rule):
    return {
        "rule_id": rule["id"], "rule_no": rule["rule_no"], "title": rule["title"],
        "text": rule["text"], "quote": rule["quote"], "source_file": rule["source_file"],
        "section": rule["section"], "source_url": rule["source_url"],
        "effective_date": rule["effective_date"], "version": rule["version"],
        "status": rule["status"], "confirm_with": rule["confirm_with"],
        "conflict_flag": bool(rule["conflict_flag"]),
    }


def _words(text):
    return {w for w in "".join(c.lower() if c.isalnum() else " " for c in text).split()
            if len(w) > 2}


def lookup_rules(conn, topic=None, question=None, seed=None):
    rules = lib.list_rules(conn)
    gaps = lib.list_gaps(seed)
    wanted = None
    if topic:
        if topic not in TOPICS:
            raise ValueError("unknown topic %r; use one of %s" % (topic, sorted(TOPICS)))
        wanted = set(TOPICS[topic])
    if wanted is not None:
        rules = [r for r in rules if r["rule_no"] in wanted]
        gaps = [g for g in gaps if g["rule_no"] in wanted]
    if question:
        terms = _words(question)
        rules = [r for r in rules if terms & _words(r["title"] + " " + r["text"])]
        gaps = [g for g in gaps if terms & _words(g["title"])]
    # Gap titles come from docs/scope.md, not from a source text, so any figure in them is
    # not a sourced tax figure. The model sees the rule number and a figure-free title only.
    gaps = [{"id": g["id"], "rule_no": g["rule_no"],
             "title": re.sub(r"\s*\([^)]*\d[^)]*\)", "", g["title"]).strip(),
             "status": "not found in the supplied source texts; not in the rulebook"}
            for g in gaps]
    cited = [citation(r) for r in rules]
    conflicts = [c["rule_id"] for c in cited if c["conflict_flag"]]
    return {
        "rules": cited,
        "conflicts": conflicts,
        "has_conflict": bool(conflicts),
        "gaps": gaps,
        "confirm_with_tax_office": any(c["status"] != "verified" for c in cited) or bool(gaps),
    }
