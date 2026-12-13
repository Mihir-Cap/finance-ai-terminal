"""
app/pipeline/build_facts.py  (full replacement)

What changed vs your version
1. Removed the first "dead" loop. It only printed "--- Extracting X ---" and slept 4 s,
   it never called Gemini, so your log did not show real progress.
2. Each section is retried on its own (rate limit / overload only). A failure in SEGMENTS
   no longer re-runs INCOME, BALANCE and CASHFLOW.
3. Real error details are printed (HTTP code + message + traceback).
4. If one section fails, the others are kept and the failure is recorded in data_quality.
5. facts.json is cached per PDF, so the equity and IB reports share ONE extraction.
6. The grounding retry now tells Gemini WHAT failed (at temperature 0 an identical retry
   returns the identical answer).
7. EBITDA is derived (operating profit + D&A) when the report does not print it.
8. meta.fy is read from the data instead of being hard-coded to "FY24".
"""
import json
import os
import time
import traceback
from datetime import datetime

from google.genai.errors import APIError

from app.pipeline.models import MasterFacts, Income, Balance, Cashflow, Segments, Fact
from app.pipeline.pages import pdf_to_pages
from app.pipeline.locate import top_pages
from app.pipeline.extract import extract
from app.pipeline.ground import ground
from app.pipeline.normalize import normalize_fact
from app.pipeline.validate import validate_facts

FACTS_VERSION = 2            # bump when you change the schemas, so old cached facts are ignored
MAX_API_TRIES = 4
TRANSIENT_CODES = (429, 500, 503, 504)

SECTION_SCHEMAS = {
    "income": Income,
    "balance": Balance,
    "cashflow": Cashflow,
    "segments": Segments,
}


def walk_facts(obj):
    """Recursively yields every Fact object inside the Pydantic models."""
    if isinstance(obj, Fact):
        yield obj
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_facts(v)
    elif hasattr(obj, "__dict__"):
        for v in obj.__dict__.values():
            yield from walk_facts(v)


def extract_with_backoff(section, pages, schema, hint=""):
    """Calls Gemini for ONE section. Only transient errors are retried."""
    for attempt in range(1, MAX_API_TRIES + 1):
        try:
            return extract(section, pages, schema, hint=hint)
        except APIError as e:
            code = getattr(e, "code", None)
            print(f"[{section}] Gemini APIError code={code} (try {attempt}/{MAX_API_TRIES}): {e}")
            # 400 = bad request / schema problem: retrying will never fix it, so surface it now
            if code not in TRANSIENT_CODES or attempt == MAX_API_TRIES:
                raise
            wait = min(60, 5 * 2 ** attempt)
            print(f"[{section}] waiting {wait}s, then retrying this section only")
            time.sleep(wait)


def derive_missing(facts: dict):
    """EBITDA = operating profit + D&A, when the report does not print EBITDA (e.g. IT services)."""
    inc = facts.get("income")
    if not inc:
        return
    ebitda = inc.get("ebitda") or {}
    op = inc.get("operating_profit") or {}
    dep = inc.get("depreciation") or {}
    if ebitda.get("v") is None and op.get("v") is not None and dep.get("v") is not None:
        inc["ebitda"] = {
            "v": op["v"] + dep["v"],
            "unit": "INR_crore",
            "page": op.get("page"),
            "quote": f"derived: operating profit (p.{op.get('page')}) + D&A (p.{dep.get('page')})",
            "period": op.get("period", "FY26"),
            "status": "derived",
        }


def build_facts(pdf_path: str, company: str, ticker: str) -> dict:
    pdf_hash, pages = pdf_to_pages(pdf_path)
    by_no = {p["page"]: p["text"] for p in pages}
    out_dir = f"cache/{pdf_hash}"
    out_file = f"{out_dir}/facts.json"

    # ---- cache: the equity and IB reports now share one extraction ----
    if os.path.exists(out_file):
        with open(out_file, "r", encoding="utf-8") as fh:
            cached = json.load(fh)
        if cached.get("meta", {}).get("facts_version") == FACTS_VERSION:
            print(f"[facts] cache hit for {pdf_hash}, skipping extraction")
            return cached

    print(f"--- BUILDING FACTS FOR {company} ({len(pages)} pages) ---")
    facts = {
        "meta": {
            "company": company,
            "ticker": ticker,
            "pdf_hash": pdf_hash,
            "fy": "unknown",
            "currency": "INR_crore",
            "facts_version": FACTS_VERSION,
            "built_at": datetime.now().isoformat(),
        }
    }
    quality = {"ungrounded_removed": [], "failed_sections": []}

    for section, schema in SECTION_SCHEMAS.items():
        t0 = time.time()
        relevant = top_pages(pages, section)
        print(f"[{section}] pages selected: {[p['page'] for p in relevant]}")
        if not relevant:
            quality["failed_sections"].append({"section": section, "error": "no relevant pages found"})
            continue

        obj, results, bad, hint = None, [], [], ""
        try:
            for attempt in range(2):
                obj = extract_with_backoff(section, relevant, schema, hint)
                results = [(f, ground(f, by_no)) for f in walk_facts(obj)]
                bad = [(f, r) for f, r in results if r not in ("ok", "missing")]
                if not bad:
                    break
                hint = (
                    "These values could NOT be found on the page you cited. For each one, re-read the "
                    "pages and copy the exact text, or return null:\n"
                    + "\n".join(f"- value={f.v} page={f.page} quote={f.quote!r} problem={r}" for f, r in bad)
                )
                print(f"[{section}] grounding failed for {len(bad)} fact(s), retrying with feedback")
        except Exception as e:
            print(f"[{section}] FAILED: {type(e).__name__}: {e}")
            traceback.print_exc()
            quality["failed_sections"].append({"section": section, "error": f"{type(e).__name__}: {e}"})
            continue  # keep the other sections

        # still ungrounded after 2 tries -> remove the value instead of keeping a possible hallucination
        for f, reason in bad:
            quality["ungrounded_removed"].append(
                {"section": section, "page": f.page, "quote": f.quote, "reason": reason}
            )
            f.v = None
            f.status = "missing"

        for f in walk_facts(obj):
            normalize_fact(f)

        facts[section] = obj.model_dump()
        ok = sum(1 for _, r in results if r == "ok")
        missing = sum(1 for _, r in results if r == "missing")
        print(f"[{section}] facts={len(results)} grounded_ok={ok} missing={missing} "
              f"removed={len(bad)} time={time.time() - t0:.1f}s")

    derive_missing(facts)
    facts["meta"]["fy"] = ((facts.get("income") or {}).get("revenue") or {}).get("period") or "unknown"

    try:
        quality["accounting_validation"] = validate_facts(MasterFacts.model_validate(facts))
    except Exception as e:
        quality["accounting_validation"] = [("validate", f"{type(e).__name__}: {e}")]

    facts["data_quality"] = quality

    if not quality["failed_sections"]:
        os.makedirs(out_dir, exist_ok=True)
        with open(out_file, "w", encoding="utf-8") as fh:
            json.dump(facts, fh, indent=2)
    else:
        print(f"[facts] incomplete ({[s['section'] for s in quality['failed_sections']]}), not cached")

    return facts