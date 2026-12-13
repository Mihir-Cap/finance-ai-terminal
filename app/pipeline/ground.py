"""
app/pipeline/ground.py  (full replacement)

Fixes vs your version
1. Negative numbers: a loss printed as (1,234) was extracted as -1234, and "-1234" never
   appears on the page, so valid values were deleted. We now compare absolute values.
2. False positives: the old check searched for the digits anywhere on the page after
   stripping all spaces and commas, so 88 "matched" inside 1788. We now compare real
   numbers, and when a quote exists the number must be inside the QUOTE.
"""
import re

NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def norm(s: str) -> str:
    """Strips spaces and commas for text comparison (quotes may span lines in the PDF)."""
    if not s:
        return ""
    return re.sub(r"[\s,]", "", str(s).lower())


def numbers_in(text: str) -> set:
    out = set()
    for m in NUM_RE.findall(text or ""):
        try:
            out.add(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def ground(fact, pages_by_no: dict) -> str:
    """Returns: ok | missing | bad_page | quote_not_on_page | value_not_in_quote | value_not_on_page"""
    if fact.v is None:
        return "missing"

    page_text = pages_by_no.get(fact.page)
    if not page_text:
        return "bad_page"

    if fact.quote:
        if norm(fact.quote) not in norm(page_text):
            return "quote_not_on_page"
        pool = numbers_in(fact.quote) or numbers_in(page_text)  # quote with no digits -> fall back to page
        miss = "value_not_in_quote"
    else:
        pool = numbers_in(page_text)
        miss = "value_not_on_page"

    target = abs(fact.v)
    tol = max(1e-9, 1e-6 * target)
    return "ok" if any(abs(n - target) <= tol for n in pool) else miss