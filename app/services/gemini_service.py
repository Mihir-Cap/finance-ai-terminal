import os
import requests
import warnings
import re
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from google import genai
from google.genai import types
from google.genai.errors import APIError
from app.core.config import settings
from app.schemas.report import EquityResearchReport, InvestmentBankingReport
from duckduckgo_search import DDGS

warnings.filterwarnings("ignore", category=RuntimeWarning, module="duckduckgo_search")

client = genai.Client(api_key=settings.GEMINI_API_KEY)
FMP_API_KEY = settings.FMP_API_KEY

class MathValidationError(Exception):
    pass

def retry_on_gemini_unavailable():
    return retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=4, max=30),
        retry=retry_if_exception_type((APIError, MathValidationError, Exception)),
        before_sleep=lambda retry_state: print(f"API/Math Error. Retrying (Attempt {retry_state.attempt_number})...")
    )

def extract_float(text) -> float:
    if not text: return 0.0
    match = re.search(r'[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', str(text).replace(',', ''))
    return float(match.group()) if match else 0.0

# --- SILENT CRASH PROTECTOR ---
def safe_float(val, default=0.0) -> float:
    try:
        if val is None: return default
        return float(val)
    except (ValueError, TypeError):
        return default

# --- 1. STRICT CURRENCY & MATH ENGINE ---
def validate_and_compute_equity(report: EquityResearchReport, raw_data: dict) -> EquityResearchReport:
    cmp = raw_data.get("cmp", 0.0)
    shares = raw_data.get("shares_out", 0.0)
    net_debt = raw_data.get("net_debt", 0.0)
    is_indian = raw_data.get("is_indian", False)
    
    gemini_cmp_str = str(report.investment_verdict.current_market_price)
    if "₹" in gemini_cmp_str or "Rs" in gemini_cmp_str:
        is_indian = True
        
    if cmp == 0.0:
        cmp = extract_float(gemini_cmp_str)
        
    # 1. Calculate SOTP Enterprise Value
    sotp_ev = 0.0
    for item in report.sotp_valuation:
        val = extract_float(item.implied_value)
        # Scale Auto-Correction (e.g. Gemini writes 500 instead of 5,000,000,000)
        if val > 0 and val < 1000000:
            val = val * (10000000 if is_indian else 1000000000)
        sotp_ev += val
        
    if sotp_ev == 0.0:
        sotp_ev = raw_data.get("ev", 0.0)

    # 2. Core Equity Math
    equity_val = sotp_ev - net_debt
    conglomerate_discount = 0.04
    
    # 3. Mathematical Guardrail
    if shares == 0.0 or shares == 1.0:
        report.investment_verdict.rating = "N/A"
        report.investment_verdict.target_price = "N/A"
        report.investment_verdict.upside_downside = "--"
        report.investment_verdict.implied_growth_expectation = "Unable to calculate exact Target Price: Missing valid outstanding share count from market data. Ensure FMP API is returning data."
        return report

    # 4. Target & Rating Execution
    fair_value_ps = equity_val / shares
    target = fair_value_ps * (1 - conglomerate_discount)
    
    upside = (target / cmp) - 1 if cmp > 0 else 0
    if upside > 0.15:
        rating = "BUY"
    elif upside < -0.05:
        rating = "SELL"
    else:
        rating = "HOLD"

    report.investment_verdict.rating = rating
    report.investment_verdict.upside_downside = f"{upside*100:+.2f}%"

    # 5. Build Pristine UI Formatting & Boardroom Narrative Bridge
    if is_indian:
        report.investment_verdict.current_market_price = f"₹{cmp:,.2f}"
        report.investment_verdict.target_price = f"₹{target:,.2f}"
        
        for item in report.sotp_valuation:
            val = extract_float(item.implied_value)
            if val > 0 and val < 1000000: val *= 10000000
            item.implied_value = f"₹{val / 10000000:,.2f} Cr"
            
        bridge = (
            f"Valuation Bridge: The total implied Enterprise Value stands at ₹{sotp_ev/10000000:,.0f} Cr. "
            f"Subtracting net debt of ₹{net_debt/10000000:,.0f} Cr yields a total Equity Value of ₹{equity_val/10000000:,.0f} Cr. "
            f"Dividing this by the ~{shares/10000000:,.2f} Crore shares outstanding equates to a fair value of ₹{fair_value_ps:,.0f} per share. "
            f"Applying a standard 4% governance and conglomerate discount results in our final Target Price of ₹{target:,.0f}."
        )
    else:
        report.investment_verdict.current_market_price = f"${cmp:,.2f}"
        report.investment_verdict.target_price = f"${target:,.2f}"
        
        for item in report.sotp_valuation:
            val = extract_float(item.implied_value)
            if val > 0 and val < 1000000: val *= 1000000000
            item.implied_value = f"${val / 1000000000:,.2f} B"
            
        bridge = (
            f"Valuation Bridge: The total implied Enterprise Value stands at ${sotp_ev/1000000000:,.2f} Billion. "
            f"Subtracting net debt of ${net_debt/1000000000:,.2f} Billion yields a total Equity Value of ${equity_val/1000000000:,.2f} Billion. "
            f"Dividing this by the ~{shares/1000000000:,.2f} Billion shares outstanding equates to a fair value of ${fair_value_ps:,.2f} per share. "
            f"Applying a standard 4% governance and conglomerate discount results in our final Target Price of ${target:,.2f}."
        )

    report.investment_verdict.implied_growth_expectation = bridge
    return report

def validate_and_compute_ib(report: InvestmentBankingReport) -> InvestmentBankingReport:
    return report

# --- 2. DATA INGESTION & FOREX ROUTING ---
def fetch_financial_ratios(ticker_symbol: str) -> tuple[str, dict]:
    try:
        base_url = "https://financialmodelingprep.com/api/v3"
        
        # 1. Fetch Live Exchange Rate
        usd_inr_rate = 84.0
        try:
            fx_resp = requests.get(f"{base_url}/quote/USDINR?apikey={FMP_API_KEY}").json()
            if fx_resp and isinstance(fx_resp, list) and len(fx_resp) > 0:
                usd_inr_rate = safe_float(fx_resp[0].get("price", 84.0), 84.0)
        except Exception:
            pass

        # 2. Ticker Auto-Correction
        profile_resp = requests.get(f"{base_url}/profile/{ticker_symbol}?apikey={FMP_API_KEY}").json()
        if (not profile_resp or "Error" in profile_resp) and not ticker_symbol.endswith(('.NS', '.BO', '.US')):
            ticker_symbol = f"{ticker_symbol}.NS"
            profile_resp = requests.get(f"{base_url}/profile/{ticker_symbol}?apikey={FMP_API_KEY}").json()
            
        profile = profile_resp[0] if isinstance(profile_resp, list) and len(profile_resp) > 0 else {}
        
        # NEW: Fetch Real-Time Quote Endpoint for Tier 1 Accuracy
        quote_resp = requests.get(f"{base_url}/quote/{ticker_symbol}?apikey={FMP_API_KEY}").json()
        quote = quote_resp[0] if isinstance(quote_resp, list) and len(quote_resp) > 0 else {}
        
        metrics_resp = requests.get(f"{base_url}/key-metrics-ttm/{ticker_symbol}?apikey={FMP_API_KEY}").json()
        metrics = metrics_resp[0] if isinstance(metrics_resp, list) and len(metrics_resp) > 0 else {}
        bs_resp = requests.get(f"{base_url}/balance-sheet-statement/{ticker_symbol}?limit=1&apikey={FMP_API_KEY}").json()
        bs = bs_resp[0] if isinstance(bs_resp, list) and len(bs_resp) > 0 else {}
        inc_resp = requests.get(f"{base_url}/income-statement/{ticker_symbol}?limit=1&apikey={FMP_API_KEY}").json()
        inc = inc_resp[0] if isinstance(inc_resp, list) and len(inc_resp) > 0 else {}
        
        currency = profile.get("currency", "")
        is_indian_stock = ticker_symbol.upper().endswith(('.NS', '.BO'))
        
        # 3. TIERED EXTRACTION (No Web Scraping Required)
        current_price = safe_float(quote.get('price', profile.get('price')))
        
        # Tier 1: Live Quote Data
        market_cap_val = safe_float(quote.get('marketCap', profile.get('mktCap')))
        shares_out = safe_float(quote.get('sharesOutstanding'))
        
        # Tier 2: Triangulate from Market Cap & Price
        if shares_out == 0.0 and current_price > 0 and market_cap_val > 0:
            shares_out = market_cap_val / current_price
            
        # Tier 3: Fallback to Audited Income Statement (Safest Backup)
        if shares_out == 0.0:
            shares_out = safe_float(inc.get('weightedAverageShsOutDil', inc.get('weightedAverageShsOut')))
            
        # Recalculate Live Market Cap if it was missing but we now have shares
        if market_cap_val == 0.0 and shares_out > 0 and current_price > 0:
            market_cap_val = shares_out * current_price

        total_debt_val = safe_float(bs.get('totalDebt'))
        total_cash_val = safe_float(bs.get('cashAndCashEquivalents'))

        # 4. Strict Live Forex Conversion Guardrail
        if is_indian_stock and currency == "USD":
            current_price *= usd_inr_rate
            market_cap_val *= usd_inr_rate
            total_debt_val *= usd_inr_rate
            total_cash_val *= usd_inr_rate
        elif not is_indian_stock and currency == "INR":
            current_price /= usd_inr_rate
            market_cap_val /= usd_inr_rate
            total_debt_val /= usd_inr_rate
            total_cash_val /= usd_inr_rate

        net_debt = total_debt_val - total_cash_val
        ev_val = market_cap_val + net_debt
        
        raw_data = {
            "cmp": current_price,
            "shares_out": shares_out,
            "net_debt": net_debt,
            "ev": ev_val,
            "is_indian": is_indian_stock
        }

        # 5. Formatting text strictly based on region
        currency_sym = "₹" if is_indian_stock else "$"
        if is_indian_stock:
            market_cap_str = f"₹{market_cap_val / 10_000_000:,.2f} Crore" if market_cap_val > 0 else "N/A"
            debt_str = f"₹{total_debt_val / 10_000_000:,.2f} Crore" if total_debt_val > 0 else "₹0"
            cash_str = f"₹{total_cash_val / 10_000_000:,.2f} Crore" if total_cash_val > 0 else "N/A"
            ev_str = f"₹{ev_val / 10_000_000:,.2f} Crore" if ev_val > 0 else "N/A"
        else:
            market_cap_str = f"${market_cap_val / 1_000_000_000:,.2f} Billion" if market_cap_val > 0 else "N/A"
            debt_str = f"${total_debt_val / 1_000_000_000:,.2f} Billion" if total_debt_val > 0 else "$0"
            cash_str = f"${total_cash_val / 1_000_000_000:,.2f} Billion" if total_cash_val > 0 else "N/A"
            ev_str = f"${ev_val / 1_000_000_000:,.2f} Billion" if ev_val > 0 else "N/A"

        cmp_str = f"{currency_sym}{current_price:,.2f}" if current_price else "N/A"
        pe_ratio = f"{metrics.get('peRatioTTM', 0):.2f}x" if metrics.get('peRatioTTM') else 'N/A'
        pb_ratio = f"{metrics.get('pbRatioTTM', 0):.2f}x" if metrics.get('pbRatioTTM') else 'N/A'
        roe = f"{metrics.get('roeTTM', 0) * 100:.2f}%" if metrics.get('roeTTM') else 'N/A'
        roce = f"{metrics.get('roicTTM', 0) * 100:.2f}%" if metrics.get('roicTTM') else 'N/A'

        ratios_text = f'''
        CMP: {cmp_str}
        Market Cap: {market_cap_str}
        Enterprise Value: {ev_str}
        Debt: {debt_str}
        Cash: {cash_str}
        P/E: {pe_ratio} | P/B: {pb_ratio} | ROE: {roe} | ROCE: {roce}
        '''
        return ratios_text, raw_data
    except Exception as e:
        print(f"Error in fetch_financial_ratios: {e}")
        return "Could not fetch financial ratios.", {}

def fetch_web_news(company_name: str) -> str:
    try:
        with DDGS() as ddgs:
            queries = [
                f"{company_name} quarterly earnings results EBITDA margins concall",
                f"{company_name} segment revenue PBIT margins investor presentation"
            ]
            aggregated_results = []
            for q in queries:
                for r in list(ddgs.text(q, max_results=3)):
                    aggregated_results.append(f"Title: {r.get('title', '')}\nSummary: {r.get('body', '')}")
            return "\\n\\n".join(aggregated_results)
    except Exception as e:
        return f"Could not fetch news: {e}"

def search_market_data(company_name: str, ticker_symbol: str) -> tuple[str, dict]:
    ratios_data, raw_data = fetch_financial_ratios(ticker_symbol)
    news_data = fetch_web_news(company_name)
    prompt = f"Synthesize metrics for '{company_name}':\n--- METRICS ---\n{ratios_data}\n--- NEWS ---\n{news_data}"
    response = client.models.generate_content(
        model='gemini-3.6-flash',
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.1)
    )
    return response.text, raw_data

@retry_on_gemini_unavailable()
def generate_equity_report(pdf_file_path: str, company_name: str, live_data: str, raw_data: dict, user_thesis: str = "") -> EquityResearchReport:
    uploaded_pdf = client.files.upload(file=pdf_file_path)
    
    prompt = f"""
    You are a Lead Buy-Side Equity Research Analyst. Conduct an Equity Research analysis on {company_name}.
    
    CRITICAL INSTRUCTIONS:
    1. For SOTP Valuation `implied_value`, output EXACT RAW UNFORMATTED NUMBERS (e.g. 50000000000). 
    2. Do NOT use Currency Symbols ($ or ₹) in the SOTP implied_value output. The Python backend will format them.
    3. Do NOT compute the final Target Price. Leave it blank or 0. Python will do the math.
    
    --- VERIFIED LIVE METRICS & RECENT DISCLOSURES ---
    {live_data}
    
    Output strictly conforming to the EquityResearchReport schema.
    """
    
    try:
        response = client.models.generate_content(
            model='gemini-3.6-flash',
            contents=[prompt, uploaded_pdf],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=EquityResearchReport,
                temperature=0.1,
            )
        )
        return validate_and_compute_equity(response.parsed, raw_data)
    finally:
        client.files.delete(name=uploaded_pdf.name)

@retry_on_gemini_unavailable()
def generate_ib_report(pdf_file_path: str, company_name: str, live_data: str, user_thesis: str = "") -> InvestmentBankingReport:
    uploaded_pdf = client.files.upload(file=pdf_file_path)
    
    prompt = f"""
    You are a Managing Director in M&A. Prepare a Strategic Advisory Profile for {company_name}.
    --- VERIFIED LIVE METRICS & RECENT DISCLOSURES ---
    {live_data}
    Output strictly conforming to the InvestmentBankingReport schema.
    """
    
    try:
        response = client.models.generate_content(
            model='gemini-3.6-flash',
            contents=[prompt, uploaded_pdf],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=InvestmentBankingReport,
                temperature=0.1,
            )
        )
        return validate_and_compute_ib(response.parsed)
    finally:
        client.files.delete(name=uploaded_pdf.name)

def answer_finance_question(message: str, context: str = "") -> str:
    prompt = f"CURRENT TERMINAL CONTEXT:\n{context}\n\nUSER QUESTION:\n{message}"
    response = client.models.generate_content(
        model='gemini-3.6-flash',
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.2)
    )
    return response.text