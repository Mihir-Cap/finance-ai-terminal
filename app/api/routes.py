import os
import shutil
from typing import Optional, Union, List
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Query
from app.schemas.report import EquityResearchReport, InvestmentBankingReport, ChatRequest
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

@router.post("/analyze", response_model=Union[EquityResearchReport, InvestmentBankingReport])
async def analyze_company(
    company_name: str = Form(..., description="Full name of the company, e.g., IRCTC"),
    ticker_symbol: str = Form(..., description="Ticker symbol, e.g., IRCTC.NS"),
    user_thesis: Optional[str] = Form(None, description="Optional investment thesis or context to weight"),
    report_type: str = Form("equity_research", description="Type of report: equity_research or investment_banking"),
    pdf_file: UploadFile = File(..., description="Annual Report PDF file")
):
    """
    Receives company info, optional thesis, report type, and an annual report PDF.
    Runs live web search grounding and outputs the selected report framework.
    """
    if not pdf_file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    
    temp_file_path = os.path.join(UPLOAD_DIR, pdf_file.filename)
    try:
        with open(temp_file_path, "wb") as buffer:
            shutil.copyfileobj(pdf_file.file, buffer)
        
        live_data = search_market_data(company_name, ticker_symbol)
        
        if report_type == "investment_banking":
            report = generate_ib_report(
                pdf_file_path=temp_file_path,
                company_name=company_name,
                live_data=live_data,
                user_thesis=user_thesis or ""
            )
        else:
            report = generate_equity_report(
                pdf_file_path=temp_file_path,
                company_name=company_name,
                live_data=live_data,
                user_thesis=user_thesis or ""
            )
            
        return report
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")
        
    finally:
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)

@router.post("/chat")
async def chat_endpoint(request: ChatRequest):
    """Receives a chat message and current screen context, returns Gemini's answer."""
    try:
        answer = answer_finance_question(request.message, request.context)
        return {"response": answer}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Chat failed: {str(e)}")