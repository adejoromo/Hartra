"""Check data/rules_seed.json against the Markdown and targeted JSON sources.

For every entry (and every supporting reference):
  * the quoted source string must appear in the cited file or JSON key,
  * inside the cited section or extraction key,
  * every number in an entry's plain text must appear in one of its quotes,
  * no rule may be 'verified'; a gap must carry no quote and no source.

Run from the project root:  py scripts/check_quotes.py
Exit code 0 = all checks passed, 1 = at least one failure.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "data" / "rules_seed.json"
SOURCE_DIRS = [
    ROOT / "data" / "source_texts" / "md",
    ROOT / "source_texts" / "md",
    ROOT / "source_texts" / "json",
]
ALLOWED_STATUS = {"needs confirmation", "gap"}
REQUIRED = ("text", "quote", "source_file", "section", "section_ref", "page",
            "published_date", "effective_date", "version", "status", "conflict_flag")
SECTION_START = re.compile(r"^\*\*(\d+)(?:\.|\*\*\s*\.)")


def source_path(name):
    for folder in SOURCE_DIRS:
        if (folder / name).exists():
            return folder / name
    return None


def norm(text):
    """Strip markdown, escapes and layout so only the wording is compared."""
    text = text.replace("\\", "").replace("*", "")
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\(\s+([A-Za-z0-9]+)\s+\)", r"(\1)", text)
    return re.sub(r"\s+", " ", text).strip()


def section_lines(lines, unit, number):
    """Return the lines of one section, regulation or heading of a source file."""
    if unit in ("section", "regulation"):
        starts = []
        for i, line in enumerate(lines):
            m = SECTION_START.match(line)
            if m:
                starts.append((int(m.group(1)), i))
        for pos, (num, i) in enumerate(starts):
            if num == int(number):
                end = starts[pos + 1][1] if pos + 1 < len(starts) else len(lines)
                return lines[i:end]
        return None
    if unit == "heading":
        for i, line in enumerate(lines):
            if line.startswith("#") and re.search(r"\b" + re.escape(str(number)) + r"\b", line):
                end = len(lines)
                for j in range(i + 1, len(lines)):
                    if lines[j].startswith("## ") or lines[j].startswith("### "):
                        end = j
                        break
                return lines[i:end]
    return None


def check_quote(quote, file_name, ref, cache, problems, label):
    path = source_path(file_name) if file_name else None
    if path is None:
        problems.append(label + ": source file not found: " + str(file_name))
        return
    if file_name not in cache:
        cache[file_name] = path.read_text(encoding="utf-8").splitlines()
    lines = cache[file_name]
    needle = norm(quote)
    if not needle:
        problems.append(label + ": empty quote")
        return
    if needle not in norm("\n".join(lines)):
        problems.append(label + ": quote NOT FOUND anywhere in " + file_name)
        return
    if ref["unit"] == "json_key":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as err:
            problems.append(label + ": could not read JSON source: " + str(err))
            return
        section = data.get(str(ref["number"]))
        if section is None:
            problems.append(label + ": JSON source key not found: " + str(ref["number"]))
        elif needle not in norm(json.dumps(section, ensure_ascii=False)):
            problems.append(label + ": quote NOT FOUND inside JSON source key "
                            + str(ref["number"]))
        return
    scope = section_lines(lines, ref["unit"], ref["number"])
    if scope is None:
        problems.append(label + ": cited %s %s not found in %s"
                        % (ref["unit"], ref["number"], file_name))
    elif needle not in norm("\n".join(scope)):
        problems.append(label + ": quote exists in the file but NOT inside the cited %s %s"
                        % (ref["unit"], ref["number"]))


def check_entry(e, cache, problems):
    """Run every check on one entry. Returns the number of quotes checked."""
    rid, checked = e["id"], 0
    if e.get("status") == "verified":
        problems.append(rid + ": status is 'verified' (never allowed)")
    if e.get("status") not in ALLOWED_STATUS:
        problems.append(rid + ": bad status " + repr(e.get("status")))
    if not e.get("confirm_with") or not e.get("confirm_with_basis"):
        problems.append(rid + ": missing confirm_with or confirm_with_basis")
    if e["coverage"] == "gap":
        for field in ("quote", "source_file", "section", "section_ref"):
            if e.get(field):
                problems.append(rid + ": a gap must not carry " + field)
        if not e.get("gap_reason"):
            problems.append(rid + ": gap has no gap_reason")
    else:
        for field in REQUIRED:
            if e.get(field) in (None, ""):
                problems.append(rid + ": missing field " + field)
        if e.get("conflict_flag") not in (0, 1):
            problems.append(rid + ": conflict_flag must be 0 or 1")
        if e.get("quote") and e.get("section_ref"):
            check_quote(e["quote"], e["source_file"], e["section_ref"], cache, problems,
                        rid + " main quote")
            checked += 1
            if e["section_ref"]["unit"] in ("section", "regulation") \
                    and str(e["section_ref"]["number"]) not in str(e.get("section", "")):
                problems.append(rid + ": section label does not mention the cited number")
        blob = norm(" ".join([e.get("quote") or ""] + [r["quote"] for r in e["references"]]))
        plain = re.sub(r"\bR\d+\b", "", norm(e["text"]))
        for token in re.findall(r"N?\d[\d,]*(?:\.\d+)?", plain):
            if token.rstrip(".,") not in blob:
                problems.append(rid + ": number " + token + " in text is not in any quote")
    for n, r in enumerate(e["references"], 1):
        check_quote(r["quote"], r["source_file"], r["section_ref"], cache, problems,
                    "%s reference %d (%s)" % (rid, n, r["section"]))
        checked += 1
    return checked


def main():
    doc = json.loads(SEED.read_text(encoding="utf-8"))
    problems, cache, checked = [], {}, 0
    entries = doc["entries"]
    ids = [e["id"] for e in entries]
    if ids != ["R%d" % n for n in range(1, 21)]:
        problems.append("entries are not R1..R20 in order: " + ", ".join(ids))
    supplemental = doc.get("supplemental_entries", [])
    supplemental_ids = [e["id"] for e in supplemental]
    if supplemental_ids != ["S%d" % n for n in range(1, 6)]:
        problems.append("supplemental_entries are not S1..S5 in order: "
                        + ", ".join(supplemental_ids))
    for e in entries + supplemental:
        checked += check_entry(e, cache, problems)

    print("Quotes checked: %d across %d entries"
          % (checked, len(entries) + len(supplemental)))
    for p in problems:
        print("FAIL  " + p)
    if problems:
        print("\ncheck_quotes: %d problem(s)" % len(problems))
        return 1
    print("check_quotes: all quotes found in their cited sections; no entry is verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
