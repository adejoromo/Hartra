"""Guard for 'math in code': find figures in model text that no tool result supplied.

The model may only repeat numbers that came from a tool result (the estimator, a stored
rule, a ledger row). This scans text for naira amounts and large numbers and reports any
that do not appear in what the tools returned.
"""
import json
import re

TOKEN = re.compile(r"(?:₦|\bN)\s?\d[\d,]*(?:\.\d+)?|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b\d{4,}\b")


def _normalise(token):
    digits = re.sub(r"[^\d.]", "", token)
    if "." in digits:
        whole, frac = digits.split(".", 1)
        frac = frac.rstrip("0")
        digits = whole + ("." + frac if frac else "")
    return digits.lstrip("0") or "0"


def numbers_in(text):
    return {_normalise(t) for t in TOKEN.findall(text or "")}


def allowed_from(value):
    """Every number a tool result contains, including naira forms of whole-kobo integers."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    allowed = numbers_in(text)
    for n in re.findall(r"\b\d{3,}\b", text):
        allowed.add(_normalise(n))
    return allowed


def unsupported_figures(text, allowed):
    """Figures in text that no tool result supplied (sorted, normalised)."""
    return sorted(numbers_in(text) - set(allowed))
