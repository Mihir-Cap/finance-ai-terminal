"""
app/pipeline/extract.py  (full replacement)

Changes vs your version
1. `hint` parameter: build_facts passes the list of facts that failed grounding, so the retry
   is not an identical call (at temperature 0 an identical call gives an identical answer).
2. Two extra prompt rules for filings like Infosys: use consolidated Ind AS figures in INR
   crore (ignore standalone and IFRS/USD), and never compute EBITDA yourself.
"""
from google import genai
from google.genai import types
from pydantic import BaseModel
from app.core.config import settings

client = genai.Client(api_key=settings.GEMINI_API_KEY)

SYSTEM_PROMPT = """You extract financial facts from an annual report. Rules:
1. Copy values ONLY from the provided pages. Never estimate, compute, or use outside knowledge.
2. For every Fact set `page` to the page number shown in [PAGE n] and `quote` to a SHORT exact snippet (max 15 words) containing the number.
3. If a value is not present, set v=null and status="missing". Do not guess.
4. Keep numbers exactly as printed, without commas. Note the unit: crore, lakh, million, billion.
5. Consolidated figures only, unless the field says otherwise.
6. Output must strictly match the provided schema.
7. Use the CONSOLIDATED Ind AS statements in INR crore. Ignore standalone statements and any IFRS / USD-million statements.
8. If EBITDA is not printed in the report, return null for it. Do NOT compute it. If an 'operating profit' line is printed, put that in `operating_profit`.
9. A number printed in brackets, e.g. (1,234), is a negative number. Quote it exactly as printed."""


def extract(section_name: str, pages: list, schema: type[BaseModel], hint: str = "") -> BaseModel:
    """Passes the filtered pages to Gemini and forces a strict Pydantic JSON return."""
    ctx = "\n\n".join(f"[PAGE {p['page']}]\n{p['text'][:6000]}" for p in pages)
    extra = f"\n\nCORRECTION FROM THE PREVIOUS ATTEMPT:\n{hint}\n" if hint else ""
    prompt = f"SECTION: {section_name}{extra}\n\n{ctx}"

    response = client.models.generate_content(
        model="gemini-3.6-flash",
        contents=[SYSTEM_PROMPT, prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.0,
        ),
    )
    return schema.model_validate_json(response.text)