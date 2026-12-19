"""Print the review table for data/rules_seed.json (rule, quote, source, page, status).

Writes docs/review_table.md and prints it. Run:  py scripts/review_table.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "data" / "rules_seed.json"
OUT = ROOT / "docs" / "review_table.md"


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def source_display(file_name, source_url):
    if source_url:
        return "[NRS catalogue](%s) — %s" % (source_url, file_name)
    return file_name


def main():
    doc = json.loads(SEED.read_text(encoding="utf-8"))
    lines = [
        "# Rule review table",
        "",
        "Source: `data/rules_seed.json`. Nothing here is verified. Check each quote against "
        "the PDF. Citations may point to Markdown sections or keys in the targeted Act No. 7 "
        "JSON extraction; that extraction labels non-verbatim summaries. Non-Act source links "
        "point to the supplied NRS catalogue page, not directly to individual PDFs.",
    ]
    pending_sources = [
        source for source in doc.get("sources", [])
        if source.get("local_file") is False
    ]
    if pending_sources:
        lines += ["", "## Additional source supplied (not yet reviewed)", ""]
        for source in pending_sources:
            lines.append("- [%s](%s): %s" % (
                source["title"], source["source_url"], source["note"]))

    lines += ["", "| Rule | Quote | Source | Page | Status |",
              "| --- | --- | --- | --- | --- |"]
    for e in doc["entries"]:
        rule = "%d. %s" % (e["rule_no"], e["title"])
        if e["coverage"] == "gap":
            quote = "GAP: " + e["gap_reason"]
            source = "not found in supplied sources"
            page = "n/a"
        else:
            quote = '"%s"' % e["quote"]
            if e.get("quote_note"):
                quote = e["quote_note"] + " " + quote
            source = source_display(e["source_file"], e.get("source_url"))
            if e.get("section_ref", {}).get("unit") == "json_key":
                page = e.get("page", "see extraction metadata")
            else:
                page = "%s (PDF page not in markdown)" % e["section"]
        status = e["status"]
        if e["coverage"] == "partial":
            status += " (partial)"
        if e["conflict_flag"]:
            status += ", CONFLICT"
        lines.append("| %s | %s | %s | %s | %s |" % tuple(
            cell(x) for x in (rule, quote, source, page, status)))

    supplemental = doc.get("supplemental_entries", [])
    if supplemental:
        lines += ["", "## Supplemental source-backed rules", "",
                  "| ID / related candidate | Rule | Quote | Source | PDF page | Scope note | Status |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for e in supplemental:
            related = ", ".join(e.get("related", []))
            label = "%s (supports %s)" % (e["id"], related)
            lines.append("| %s | %s | \"%s\" | %s | %s, p. %s | %s | %s |" % tuple(
                cell(x) for x in (
                    label, e["title"], e["quote"],
                    source_display(e["source_file"], e.get("source_url")), e["section"],
                    e["page"], e["scope_note"], e["status"])))

    lines += ["", "## What is missing, and who to confirm with", "",
              "| Rule | Coverage | What is missing | Confirm with | Basis |",
              "| --- | --- | --- | --- | --- |"]
    for e in doc["entries"]:
        if e["coverage"] == "found":
            continue
        missing = e.get("gap_reason") or e.get("missing") or ""
        lines.append("| %s | %s | %s | %s | %s |" % tuple(cell(x) for x in (
            "%d. %s" % (e["rule_no"], e["title"]), e["coverage"], missing,
            e["confirm_with"], "stated in " + e["confirm_with_basis"])))

    lines += ["", "## Conversion problems flagged", ""]
    lines += ["- " + f for f in doc["conversion_flags"]]
    text = "\n".join(lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    print("Original candidate counts:", doc["_meta"]["counts"])
    print("Supplemental source-backed entries:", len(supplemental))


if __name__ == "__main__":
    main()
