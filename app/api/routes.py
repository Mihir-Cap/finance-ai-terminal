import os
import re
import shutil
import traceback
import uuid
from typing import List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from google.genai.errors import APIError
from pydantic import BaseModel, Field

from app.schemas.common import ChatRequest
from app.services.equity_service import generate_equity_indepth, generate_equity_summary
from app.services.ib_service import generate_ib_indepth, generate_ib_summary
from app.services.llm_client import generate_structured, generate_text
from app.services.market_data import sanitize_ticker

try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS

router = APIRouter()

UPLOAD_DIR = "temp_uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


class InDepthRequest(BaseModel):
    report_id: str
    report_type: str = "equity_research"
    force_refresh: bool = False


class TerminalNewsItem(BaseModel):
    tag: str = Field(
        description="1-2 word uppercase category tag: EARNINGS, MARKETS, M&A, PRODUCT, REGULATORY, or MACRO"
    )
    source: str = Field(
        description="Short publisher name e.g. CNBC, Reuters, Bloomberg, Economic Times, or Market Wire"
    )
    date: str = Field(
        default="",
        description="Short date if stated in the source e.g. Nov 2, 2026, else empty string",
    )
    fact: str = Field(
        description="One complete, concise, grammatically finished factual sentence (12-26 words). No trailing '...', no clickbait questions, no broken fragments."
    )


class TerminalNewsFeed(BaseModel):
    items: List[TerminalNewsItem] = Field(default_factory=list)


def _handle_api_error(e: APIError):
    code = getattr(e, "code", 503)
    if code == 503:
        raise HTTPException(
            status_code=503,
            detail="Gemini servers are temporarily overloaded (503). Please try again in 20-30 seconds.",
        )
    if code == 429:
        raise HTTPException(
            status_code=429,
            detail="Gemini rate limit reached across active models (429). Please wait 30 seconds and retry.",
        )
    raise HTTPException(status_code=502, detail=f"Gemini API error ({code}): {str(e)}")


def _fallback_clean_headline(raw_title: str) -> str:
    """Strips publisher suffixes and broken ellipsis fragments if LLM synthesis is unavailable."""
    cleaned = re.sub(r"\s*[\-|–|—|\|]\s*[^\-|–|—|\|]{2,35}$", "", raw_title or "").strip()
    cleaned = re.sub(r"\.{2,}$", "", cleaned).strip()
    return cleaned


@router.get("/quick-news")
def get_quick_news(company_name: str = Query(..., description="Company name to fetch live terminal news for")):
    """Fetches recent news and distills it into complete, concise terminal wire facts on the 500-RPD fast tier."""
    raw_items = []
    try:
        with DDGS() as ddgs:
            try:
                news_hits = list(ddgs.news(f"{company_name} stock earnings business", max_results=10))
                for item in news_hits:
                    raw_items.append(
                        {
                            "title": item.get("title", ""),
                            "body": item.get("body", ""),
                            "source": item.get("source", ""),
                            "date": item.get("date", ""),
                        }
                    )
            except Exception:
                pass

            if not raw_items:
                text_hits = list(ddgs.text(f"{company_name} stock news earnings M&A", max_results=10))
                for item in text_hits:
                    raw_items.append(
                        {
                            "title": item.get("title", ""),
                            "body": item.get("body", ""),
                            "source": "",
                            "date": "",
                        }
                    )
    except Exception:
        raw_items = []

    if raw_items:
        raw_digest = "\n".join(
            f"- [{i.get('source') or 'Web'} | {i.get('date') or 'Recent'}] {i.get('title', '')} :: {i.get('body', '')}"
            for i in raw_items[:10]
        )
        wire_prompt = f"""
You are a Bloomberg / institutional financial terminal news editor preparing a live ticker for {company_name}.

RAW SCRAPED ARTICLES:
{raw_digest}

TASK:
Distill the raw items into 6 to 8 distinct, factual terminal wire briefs about {company_name}.

STRICT RULES:
1. Every `fact` MUST be ONE complete, grammatically finished sentence (12 to 26 words) conveying the whole takeaway cleanly.
2. NEVER end with '...' or leave a sentence hanging. NEVER copy broken meta-snippets verbatim.
3. SKIP clickbait headlines ("Buy or Sell?", "3 Reasons to...", "Earnings Loom") unless they contain a concrete verifiable fact (like an exact earnings date or reported metric).
4. ONLY state numbers, dates, and events explicitly present in the raw articles above — NEVER invent or guess missing figures.
5. Deduplicate overlapping articles covering the same event into one crisp sentence.
6. ALWAYS write numbers, percentages, multiples, and currencies in compact financial numerals (e.g., "$114.5B", "30%", "39.4x", "₹2,212 Cr") — NEVER spell numbers out in words.
"""
        try:
            feed: TerminalNewsFeed = generate_structured(
                contents=wire_prompt,
                schema=TerminalNewsFeed,
                tier="fast",
            )
            cleaned_items = [
                item.model_dump()
                for item in feed.items
                if item.fact and len(item.fact.strip()) > 20 and not item.fact.strip().endswith("...")
            ]
            if cleaned_items:
                return {"news": cleaned_items}
        except Exception as e:
            print(f"[Quick-News] Fast wire synthesis fallback triggered: {e}")

        fallback_list = []
        seen = set()
        for i in raw_items:
            line = _fallback_clean_headline(i.get("title", ""))
            if line and line.lower() not in seen and "?" not in line:
                seen.add(line.lower())
                fallback_list.append(
                    {
                        "tag": "MARKET WIRE",
                        "source": i.get("source") or "LIVE FEED",
                        "date": str(i.get("date") or "")[:10],
                        "fact": line if line.endswith(".") else f"{line}.",
                    }
                )
        if fallback_list:
            return {"news": fallback_list[:8]}

    return {
        "news": [
            {
                "tag": "FILING AUDIT",
                "source": "TERMINAL",
                "date": "",
                "fact": f"Extracting audited consolidated income statement, debt stack, and cash flow notes for {company_name}.",
            },
            {
                "tag": "VALUATION",
                "source": "TERMINAL",
                "date": "",
                "fact": f"Running deterministic Python valuation bridges, peer multiples, and sensitivity grids for {company_name}.",
            },
            {
                "tag": "BRAND ENGINE",
                "source": "TERMINAL",
                "date": "",
                "fact": f"Resolving {company_name} institutional brand palette and preparing vector report charts.",
            },
        ]
    }


@router.post("/analyze")
def analyze_company(
    company_name: str = Form(...),
    ticker_symbol: str = Form(...),
    user_thesis: str = Form(""),
    report_type: str = Form("equity_research"),
    manual_cmp: Optional[str] = Form(None),
    pdf_file: UploadFile = File(...),
):
    """
    Step 1 endpoint (Unified Two-Step Architecture):
    - equity_research    -> Page 1 Executive Brief + report_id for 12-Section In-Depth expansion.
    - investment_banking -> Page 1 Deal Tear-Sheet + report_id for 5-Page Institutional M&A Deal Memo.
    """
    if not (pdf_file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF annual reports are supported.")

    clean_ticker = sanitize_ticker(ticker_symbol)
    parsed_cmp: Optional[float] = None
    if manual_cmp and manual_cmp.strip():
        try:
            parsed_cmp = float(manual_cmp.strip().replace(",", ""))
        except ValueError:
            raise HTTPException(status_code=400, detail="Manual CMP must be a valid number.")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    temp_path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}.pdf")

    try:
        with open(temp_path, "wb") as out:
            shutil.copyfileobj(pdf_file.file, out)

        if report_type == "investment_banking":
            return generate_ib_summary(
                pdf_file_path=temp_path,
                company_name=company_name.strip(),
                ticker_symbol=clean_ticker,
                user_mandate=user_thesis.strip(),
                manual_cmp=parsed_cmp,
            )

        return generate_equity_summary(
            pdf_file_path=temp_path,
            company_name=company_name.strip(),
            ticker_symbol=clean_ticker,
            user_thesis=user_thesis.strip(),
            manual_cmp=parsed_cmp,
        )

    except HTTPException:
        raise
    except APIError as e:
        _handle_api_error(e)
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Analysis failed ({type(e).__name__}): {str(e)}")
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


@router.post("/analyze/in-depth")
def analyze_indepth(request: InDepthRequest):
    """
    Step 2 endpoint (Zero PDF re-upload):
    - equity_research    -> 12-Section Institutional Equity Research Monograph.
    - investment_banking -> 5-Page Institutional M&A Deal Memo.
    """
    try:
        if request.report_type == "equity_research":
            return generate_equity_indepth(
                report_id=request.report_id,
                force_refresh=request.force_refresh,
            )
        if request.report_type == "investment_banking":
            return generate_ib_indepth(
                report_id=request.report_id,
                force_refresh=request.force_refresh,
            )
        raise HTTPException(status_code=400, detail=f"Unsupported report_type: {request.report_type}")
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=410, detail=str(e))
    except HTTPException:
        raise
    except APIError as e:
        _handle_api_error(e)
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"In-depth generation failed ({type(e).__name__}): {str(e)}")


@router.post("/chat")
def chat_endpoint(request: ChatRequest):
    """Contextual AI Analyst chat routed to 500-RPD fast workhorses."""
    try:
        prompt = (
            "You are a senior institutional financial analyst. Answer concisely, accurately, "
            "and ground your answer in the active report context below.\n\n"
            f"ACTIVE REPORT CONTEXT:\n{request.context or 'None provided.'}\n\n"
            f"USER QUESTION:\n{request.message}"
        )
        answer = generate_text(prompt, temperature=0.2, tier="fast")
        return {"response": answer}
    except APIError as e:
        _handle_api_error(e)
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Chat failed ({type(e).__name__}): {str(e)}")