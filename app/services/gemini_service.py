import os
import time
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

# --- 1. VALIDATION EXCEPTION ---
class MathValidationError(Exception):
    """Triggered when LLM numbers don't balance. Caught by Tenacity for automatic retry."""
    pass

def retry_on_gemini_unavailable():
    return retry(
        reraise=True,
        stop=stop_after_attempt(3),  # 1 initial attempt + 2 retries on math failure
        wait=wait_exponential(multiplier=2, min=4, max=30),
        retry=retry_if_exception_type((APIError, MathValidationError, Exception)),
        before_sleep=lambda retry_state: print(f"Validation/API Error. Retrying (Attempt {retry_state.attempt_number})...")
    )

def extract_float(text) -> float:
    if not text: return 0.0
    match = re.search(r'[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', str(text).replace(',', ''))
    return float(match.group()) if match else 0.0

# --- 2. PYTHON MATH ENGINE ---
def validate_and_compute_equity(report: EquityResearchReport, raw_data: dict) -> EquityResearchReport:
    cmp = raw_data.get("cmp", 0.0)
    shares = raw_data.get("shares_out", 0.0)
    net_debt = raw_data.get("net_debt", 0.0)
    is_indian = raw_data.get("is_indian", False)
    
    # 1. Safety fallback for Currency Symbol (In case user didn't type .NS)
    gemini_cmp_str = str(report.investment_verdict.current_market_price)
    if "₹" in gemini_cmp_str or "Rs" in gemini_cmp_str:
        is_indian = True
    sym = "₹" if is_indian else "$"
    
    # 2. Safety fallback for CMP
    if cmp == 0.0:
        cmp = extract_float(gemini_cmp_str)
        
    # 3. Sum up SOTP Enterprise Value
    sotp_ev = sum(extract_float(item.implied_value) for item in report.sotp_valuation)
    
    if sotp_ev == 0:
        raise MathValidationError("AI hallucinated or failed to provide raw numbers for SOTP.")

    # 4. Compute Core Math
    equity_val = sotp_ev - net_debt
    conglomerate_discount = 0.04
    
    # 5. Share count guardrail (The $581 Billion Target Bug Fix)
    if shares == 0.0 or shares == 1.0:
        # Safely abort per-share target calculation if we don't know the exact share count
        report.investment_verdict.rating = "N/A"
        report.investment_verdict.target_price = "Missing Data"
        report.investment_verdict.upside_downside = "--"
        
        if is_indian:
            bridge = f"**Python SOTP Bridge:** EV ₹{sotp_ev/10000000:,.0f} Cr − Net Debt ₹{net_debt/10000000:,.0f} Cr = Total Equity Value ₹{equity_val/10000000:,.0f} Cr. *(Unable to compute per-share Target Price: Missing exact Share Count. Please ensure Ticker ends with .NS)*. "
        else:
            bridge = f"**Python SOTP Bridge:** EV ${sotp_ev/1000000000:,.2f}B − Net Debt ${net_debt/1000000000:,.2f}B = Total Equity Value ${equity_val/1000000000:,.2f}B. *(Unable to compute per-share Target Price: Missing exact Share Count).* "
            
        report.investment_verdict.implied_growth_expectation = bridge + report.investment_verdict.implied_growth_expectation
        
        # Format SOTP strings safely
        for item in report.sotp_valuation:
            val = extract_float(item.implied_value)
            item.implied_value = f"₹{val / 10000000:,.0f} Cr" if is_indian else f"${val / 1000000000:,.2f} B"
            
        return report

    # 6. Normal Per-Share Calculation (When shares are valid)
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
    report.investment_verdict.target_price = f"{sym}{target:,.2f}"
    report.investment_verdict.upside_downside = f"{upside*100:+.2f}%"

    # Format SOTP strings cleanly for the UI table
    for item in report.sotp_valuation:
        val = extract_float(item.implied_value)
        if is_indian:
            item.implied_value = f"₹{val / 10000000:,.0f} Cr"
        else:
            item.implied_value = f"${val / 1000000000:,.2f} B"
            
    # Inject Narrative Bridge
    if is_indian:
        bridge = f"**Python SOTP Bridge:** EV ₹{sotp_ev/10000000:,.0f} Cr − Net Debt ₹{net_debt/10000000:,.0f} Cr = Equity ₹{equity_val/10000000:,.0f} Cr → ÷ {shares/10000000:,.1f} Cr shares ≈ ₹{fair_value_ps:,.0f}/sh → 4% Conglomerate Discount → Target ₹{target:,.0f}. "
    else:
        bridge = f"**Python SOTP Bridge:** EV ${sotp_ev/1000000000:,.2f}B − Net Debt ${net_debt/1000000000:,.2f}B = Equity ${equity_val/1000000000:,.2f}B → ÷ {shares/1000000000:,.2f}B shares ≈ ${fair_value_ps:,.2f}/sh → 4% Conglomerate Discount → Target ${target:,.2f}. "
        
    report.investment_verdict.implied_growth_expectation = bridge + report.investment_verdict.implied_growth_expectation
    
    return report

def validate_and_compute_ib(report: InvestmentBankingReport) -> InvestmentBankingReport:
    uses_total = sum(extract_float(u) for u in report.sources_and_uses.uses_of_funds)
    sources_total = sum(extract_float(s) for s in report.sources_and_uses.sources_of_funds)
    
    if uses_total > 0 and sources_total > 0:
        if abs(uses_total - sources_total) / uses_total > 0.05:
            raise MathValidationError(f"Sources ({sources_total}) & Uses ({uses_total}) not balanced. Rerunning extraction.")
    return report

# --- 3. DATA FETCHING ---
def fetch_financial_ratios(ticker_symbol: str) -> tuple[str, dict]:
    try:
        base_url = "https://financialmodelingprep.com/api/v3"
        
        # 1. AUTO-CORRECT TICKER (If user forgets .NS)
        profile_resp = requests.get(f"{base_url}/profile/{ticker_symbol}?apikey={FMP_API_KEY}").json()
        if (not profile_resp or "Error" in profile_resp) and not ticker_symbol.endswith(('.NS', '.BO', '.US')):
            ticker_symbol = f"{ticker_symbol}.NS"
            profile_resp = requests.get(f"{base_url}/profile/{ticker_symbol}?apikey={FMP_API_KEY}").json()
            
        profile = profile_resp[0] if isinstance(profile_resp, list) and len(profile_resp) > 0 else {}
        
        metrics_resp = requests.get(f"{base_url}/key-metrics-ttm/{ticker_symbol}?apikey={FMP_API_KEY}").json()
        metrics = metrics_resp[0] if isinstance(metrics_resp, list) and len(metrics_resp) > 0 else {}
        
        bs_resp = requests.get(f"{base_url}/balance-sheet-statement/{ticker_symbol}?limit=1&apikey={FMP_API_KEY}").json()
        bs = bs_resp[0] if isinstance(bs_resp, list) and len(bs_resp) > 0 else {}
        
        inc_resp = requests.get(f"{base_url}/income-statement/{ticker_symbol}?limit=1&apikey={FMP_API_KEY}").json()
        inc = inc_resp[0] if isinstance(inc_resp, list) and len(inc_resp) > 0 else {}
        
        hist_resp = requests.get(f"{base_url}/historical-price-full/{ticker_symbol}?timeseries=260&apikey={FMP_API_KEY}").json()
        hist_data = hist_resp.get('historical', []) if isinstance(hist_resp, dict) else []
        
        # 2. EXTRACT RAW NUMBERS
        current_price = float(profile.get('price', 0.0))
        market_cap_val = float(profile.get('mktCap', 0.0))
        
        # Guard against zero-division for shares
        shares_out = float(market_cap_val / current_price) if current_price > 0 else 0.0
        
        total_debt_val = float(bs.get('totalDebt', 0.0))
        total_cash_val = float(bs.get('cashAndCashEquivalents', 0.0))
        net_debt = total_debt_val - total_cash_val
        is_indian_stock = ticker_symbol.upper().endswith(('.NS', '.BO'))
        
        raw_data = {
            "cmp": current_price,
            "shares_out": shares_out,
            "net_debt": net_debt,
            "is_indian": is_indian_stock
        }

        # 3. FORMAT TEXT FOR LLM
        currency_sym = "₹" if is_indian_stock else "$"
        if is_indian_stock and market_cap_val > 0:
            market_cap_str = f"₹{market_cap_val / 10_000_000:,.2f} Crore"
            debt_str = f"₹{total_debt_val / 10_000_000:,.2f} Crore" if total_debt_val > 0 else "₹0"
            cash_str = f"₹{total_cash_val / 10_000_000:,.2f} Crore" if total_cash_val else "N/A"
            ev_str = f"₹{(market_cap_val + net_debt) / 10_000_000:,.2f} Crore"
        elif market_cap_val > 0:
            market_cap_str = f"${market_cap_val / 1_000_000_000:,.2f} Billion"
            debt_str = f"${total_debt_val / 1_000_000_000:,.2f} Billion" if total_debt_val > 0 else "$0"
            cash_str = f"${total_cash_val / 1_000_000_000:,.2f} Billion" if total_cash_val else "N/A"
            ev_str = f"${(market_cap_val + net_debt) / 1_000_000_000:,.2f} Billion"
        else:
            market_cap_str = debt_str = cash_str = ev_str = "N/A"

        cmp_str = f"{currency_sym}{current_price:,.2f}" if current_price else "N/A"
        pe_ratio = f"{metrics.get('peRatioTTM', 0):.2f}x" if metrics.get('peRatioTTM') else 'N/A'
        pb_ratio = f"{metrics.get('pbRatioTTM', 0):.2f}x" if metrics.get('pbRatioTTM') else 'N/A'
        roe = f"{metrics.get('roeTTM', 0) * 100:.2f}%" if metrics.get('roeTTM') else 'N/A'
        roce = f"{metrics.get('roicTTM', 0) * 100:.2f}%" if metrics.get('roicTTM') else 'N/A'
        operating_margin = f"{inc.get('operatingIncomeRatio', 0) * 100:.2f}%" if inc.get('operatingIncomeRatio') else 'N/A'
        net_margin = f"{inc.get('netIncomeRatio', 0) * 100:.2f}%" if inc.get('netIncomeRatio') else 'N/A'

        perf_text = "N/A"
        if hist_data and len(hist_data) >= 2:
            current_close = float(hist_data[0].get('close', current_price))
            def calc_perf(target_days):
                actual_days = min(target_days, len(hist_data) - 1)
                if actual_days > 0:
                    prev_val = float(hist_data[actual_days].get('close', 0))
                    if prev_val > 0:
                        val = ((current_close - prev_val) / prev_val) * 100
                        direction = "▲" if val > 0 else ("▼" if val < 0 else "-")
                        return f"{val:+.2f}% {direction}"
                return "N/A"
            perf_text = f"1Y: {calc_perf(252)} | 6M: {calc_perf(126)} | 3M: {calc_perf(63)}"

        ratios_text = f'''
        CMP: {cmp_str}
        Market Cap: {market_cap_str}
        Enterprise Value: {ev_str}
        Debt: {debt_str}
        Cash: {cash_str}
        P/E: {pe_ratio} | P/B: {pb_ratio} | ROE: {roe} | ROCE: {roce}
        Op Margin: {operating_margin} | Net Margin: {net_margin}
        Performance: {perf_text}
        '''
        return ratios_text, raw_data
    except Exception as e:
        print(f"Error in fetch_financial_ratios: {e}")
        return "Could not fetch financial ratios due to an error.", {}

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
    
    prompt = f"""
    Synthesize the verified live metrics and disclosures for '{company_name}':
    --- METRICS ---
    {ratios_data}
    --- NEWS ---
    {news_data}
    """
    response = client.models.generate_content(
        model='gemini-3.6-flash',
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.1)
    )
    return response.text, raw_data

# --- 4. GENERATION PIPELINE ---
@retry_on_gemini_unavailable()
def generate_equity_report(pdf_file_path: str, company_name: str, live_data: str, raw_data: dict, user_thesis: str = "") -> EquityResearchReport:
    uploaded_pdf = client.files.upload(file=pdf_file_path)
    
    prompt = f"""
    You are a Lead Buy-Side Equity Research Analyst. Conduct an Equity Research analysis on {company_name}.
    
    CRITICAL PYTHON MATH INSTRUCTIONS:
    1. DO NOT compute the final Target Price, Upside %, or Rating. The Python backend will do this. Leave them blank or output "0".
    2. For the SOTP Valuation `implied_value`, output the EXACT RAW NUMBER (e.g. 5000000000). DO NOT format it as '5B' or '5,000 Cr'. 
    
    --- VERIFIED LIVE METRICS & RECENT DISCLOSURES ---
    {live_data}
    
    --- USER THESIS / MANDATE ---
    {user_thesis if user_thesis else "Perform an objective standalone institutional equity analysis."}
    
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
    
    CRITICAL PYTHON MATH INSTRUCTIONS:
    - For Sources & Uses of Funds, output the monetary values as EXACT RAW NUMBERS (e.g., 150000000) inside the text bullets so our Python Engine can validate if the deal balances.
    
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
    prompt = f"""
    CURRENT TERMINAL CONTEXT:
    {context if context else "No company report is currently loaded."}
    
    USER QUESTION:
    {message}
    """
    response = client.models.generate_content(
        model='gemini-3.6-flash',
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.2)
    )
    return response.text