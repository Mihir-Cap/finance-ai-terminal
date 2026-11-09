import os
import shutil
from typing import Optional, Union, List
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Query
from app.schemas.report import EquityResearchReport, InvestmentBankingReport, ChatRequest
from app.services import gemini_service
from app.services.gemini_service import search_market_data, generate_equity_report, generate_ib_report, answer_finance_question
from duckduckgo_search import DDGS

router = APIRouter()

UPLOAD_DIR = "temp_uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@router.get("/quick-news")
async def get_quick_news(company_name: str = Query(..., description="Company name to fetch live flashing news for")):
    """
    Lightweight, ultra-fast news fetcher that returns 8-12 live news snippets 
    in milliseconds to flash on screen while the heavier Gemini PDF pipeline executes.
    """
    try:
        results = []
        with DDGS() as ddgs:
            # Fast search across Indian and International business feeds
            search_query = f"{company_name} stock news business developments"
            raw_results = list(ddgs.text(search_query, max_results=10))
            
            for item in raw_results:
                results.append({
                    "title": item.get("title", ""),
                    "snippet": item.get("body", ""),
                    "source": item.get("href", "")
                })
                
        return {"news": results}
    except Exception as e:
        # Fallback news items if external search fails
        return {
            "news": [
                {"title": f"Parsing latest regulatory filings for {company_name}", "snippet": "Synthesizing income statement, cash flow metrics, and capital allocation."},
                {"title": f"Benchmarking {company_name} valuation multiples", "snippet": "Comparing sector EV/EBITDA, P/E, and Return on Capital Employed against peers."},
                {"title": f"Evaluating strategic growth vectors", "snippet": "Mapping segment-wise margin trajectories, unit economics, and macro catalysts."}
            ]
        }

@router.post("/analyze")
async def analyze_company(
    company_name: str = Form(...),
    ticker_symbol: str = Form(...),
    user_thesis: str = Form(""),
    report_type: str = Form(...),
    pdf_file: UploadFile = File(...)
):
    # 1. Save the uploaded PDF temporarily
    file_location = f"temp_{pdf_file.filename}"
    with open(file_location, "wb+") as file_object:
        file_object.write(pdf_file.file.read())

    try:
        # 2. Fetch live data AND the new raw math numbers from FMP
        live_data, raw_data = gemini_service.search_market_data(company_name, ticker_symbol)

        # 3. Route to the correct Python/AI engine
        if report_type == "equity_research":
            # Pass the raw_data into the equity report so Python can do the math
            report = gemini_service.generate_equity_report(file_location, company_name, live_data, raw_data, user_thesis)
        else:
            # IB report doesn't need the equity raw_data math yet
            report = gemini_service.generate_ib_report(file_location, company_name, live_data, user_thesis)
        
        return report
        
    finally:
        # 4. Clean up the server storage
        if os.path.exists(file_location):
            os.remove(file_location)

            
@router.post("/chat")
async def chat_endpoint(request: ChatRequest):
    """Receives a chat message and current screen context, returns Gemini's answer."""
    try:
        answer = answer_finance_question(request.message, request.context)
        return {"response": answer}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Chat failed: {str(e)}")