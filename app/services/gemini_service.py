import os
import time
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
import yfinance as yf
from google import genai
from google.genai import types
from google.genai.errors import APIError
from app.core.config import settings
from app.schemas.report import EquityResearchReport, InvestmentBankingReport
from duckduckgo_search import DDGS

client = genai.Client(api_key=settings.GEMINI_API_KEY)

# Helper decorator to automatically retry on 503 / overloaded errors
def retry_on_gemini_unavailable():
    return retry(
        reraise=True,
        stop=stop_after_attempt(5),  # Try up to 5 times
        wait=wait_exponential(multiplier=2, min=4, max=30),  # Wait 4s, 8s, 16s...
        retry=retry_if_exception_type((APIError, Exception)),
        before_sleep=lambda retry_state: print(f"Google AI servers busy (503). Retrying...")
    )

def fetch_financial_ratios(ticker_symbol: str) -> str:
    """
    Fetches market data via yfinance, verifying market cap,
    true borrowings, cash balances, and historical stock trends.
    """
    try:
        stock = yf.Ticker(ticker_symbol)
        info = stock.info
        
        is_indian_stock = ticker_symbol.upper().endswith(('.NS', '.BO'))
        currency_sym = "₹" if is_indian_stock else "$"
        
        current_price = info.get('currentPrice') or info.get('regularMarketPrice') or 0.0
        shares_out = info.get('sharesOutstanding') or 0
        market_cap_val = info.get('marketCap') or (current_price * shares_out if current_price and shares_out else 0)
        
        if is_indian_stock and market_cap_val:
            market_cap_str = f"₹{market_cap_val / 10_000_000:,.2f} Crore"
        elif market_cap_val:
            market_cap_str = f"${market_cap_val / 1_000_000_000:,.2f} Billion"
        else:
            market_cap_str = "N/A"
            
        cmp_str = f"{currency_sym}{current_price:,.2f}" if current_price else "N/A"

        pe_ratio = f"{info.get('trailingPE', 0):.2f}x" if info.get('trailingPE') else 'N/A'
        pb_ratio = f"{info.get('priceToBook', 0):.2f}x" if info.get('priceToBook') else 'N/A'
        roe = f"{info.get('returnOnEquity', 0) * 100:.2f}%" if info.get('returnOnEquity') else 'N/A'
        roce = f"{info.get('returnOnAssets', 0) * 100:.2f}%" if info.get('returnOnAssets') else 'N/A'
        operating_margin = f"{info.get('operatingMargins', 0) * 100:.2f}%" if info.get('operatingMargins') else 'N/A'
        net_margin = f"{info.get('profitMargins', 0) * 100:.2f}%" if info.get('profitMargins') else 'N/A'

        total_debt_val = info.get('totalDebt') or 0
        total_cash_val = info.get('totalCash') or 0
        
        if is_indian_stock:
            debt_str = f"₹{total_debt_val / 10_000_000:,.2f} Crore" if total_debt_val > 0 else "₹0 (Debt-Free)"
            cash_str = f"₹{total_cash_val / 10_000_000:,.2f} Crore" if total_cash_val else "N/A"
            ev_val = info.get('enterpriseValue') or (market_cap_val + total_debt_val - total_cash_val)
            ev_str = f"₹{ev_val / 10_000_000:,.2f} Crore" if ev_val else "N/A"
        else:
            debt_str = f"${total_debt_val / 1_000_000_000:,.2f} Billion" if total_debt_val > 0 else "$0 (Debt-Free)"
            cash_str = f"${total_cash_val / 1_000_000_000:,.2f} Billion" if total_cash_val else "N/A"
            ev_val = info.get('enterpriseValue') or (market_cap_val + total_debt_val - total_cash_val)
            ev_str = f"${ev_val / 1_000_000_000:,.2f} Billion" if ev_val else "N/A"

        debt_to_equity_val = info.get('debtToEquity')
        if total_debt_val == 0:
            debt_to_equity = "0.00x (Debt-Free)"
        elif debt_to_equity_val is not None:
            debt_to_equity = f"{debt_to_equity_val / 100:.2f}x" if debt_to_equity_val > 5 else f"{debt_to_equity_val:.2f}x"
        else:
            debt_to_equity = "N/A"

        hist = stock.history(period="2y")
        perf_text = "N/A"
        if not hist.empty:
            hist = hist.dropna(subset=['Close'])
        
        if len(hist) >= 2:
            current_close = float(hist['Close'].iloc[-1])
            def calc_perf(target_days):
                actual_days = min(target_days, len(hist) - 1)
                if actual_days > 0:
                    prev_val = float(hist['Close'].iloc[-(actual_days + 1)])
                    if prev_val > 0:
                        val = ((current_close - prev_val) / prev_val) * 100
                        direction = "▲ (Higher)" if val > 0 else ("▼ (Lower)" if val < 0 else "Flat")
                        return f"{val:+.2f}% {direction}"
                return "N/A"
            
            perf_text = f"""
            1 Year: {calc_perf(252)}
            6 Months: {calc_perf(126)}
            3 Months: {calc_perf(63)}
            1 Month: {calc_perf(21)}
            1 Week: {calc_perf(5)}
            Last Session: {calc_perf(1)}
            """

        ratios_text = f"""
        Current Market Price (CMP): {cmp_str}
        Market Capitalization: {market_cap_str}
        Enterprise Value (EV): {ev_str}
        Total Borrowings (Debt): {debt_str}
        Total Cash & Bank Balances: {cash_str}
        Debt to Equity: {debt_to_equity}
        Trailing P/E Ratio: {pe_ratio}
        Price to Book (P/B): {pb_ratio}
        ROE: {roe}
        ROCE: {roce}
        Operating Margin: {operating_margin}
        Net Profit Margin: {net_margin}
        
        --- EXACT STOCK PERFORMANCE ---
        {perf_text}
        """
        return ratios_text
    except Exception as e:
        return f"Could not fetch financial ratios: {e}"

def fetch_web_news(company_name: str) -> str:
    """Scrapes financial disclosures, earnings call transcripts, and investor presentations."""
    try:
        with DDGS() as ddgs:
            queries = [
                f"{company_name} quarterly earnings results EBITDA margins concall",
                f"{company_name} regulatory policy capex announcements",
                f"{company_name} segment revenue PBIT margins investor presentation"
            ]
            aggregated_results = []
            for q in queries:
                results = list(ddgs.text(q, max_results=4))
                for r in results:
                    aggregated_results.append(f"Title: {r.get('title', '')}\nSummary: {r.get('body', '')}")
            
            return "\n\n".join(aggregated_results)
    except Exception as e:
        return f"Could not fetch news: {e}"

@retry_on_gemini_unavailable()
def search_market_data(company_name: str, ticker_symbol: str) -> str:
    ratios_data = fetch_financial_ratios(ticker_symbol)
    news_data = fetch_web_news(company_name)
    
    prompt = f"""
    You are an institutional financial analyst. Synthesize the verified live metrics and disclosures for '{company_name}':
    
    --- VERIFIED MARKET METRICS ---
    {ratios_data}
    
    --- DISCLOSURES, EARNINGS CONCALLS & NEWS ---
    {news_data}
    
    Organize this data into:
    1. Exact valuation, CMP, Enterprise Value, and verified capital structure figures.
    2. Operational segment performance (Revenue, PBIT margins, and YoY growth).
    3. Management targets, unit economics, regulatory catalysts, and cost structures.
    """
    
    response = client.models.generate_content(
        model='gemini-3.6-flash',
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.1)
    )
    return response.text

@retry_on_gemini_unavailable()
def generate_equity_report(pdf_file_path: str, company_name: str, live_data: str, user_thesis: str = "") -> EquityResearchReport:
    uploaded_pdf = client.files.upload(file=pdf_file_path)
    
    prompt = f"""
    You are a Lead Buy-Side Equity Research Analyst at an institutional investment fund.
    Conduct a comprehensive, forward-looking Equity Research analysis on {company_name}.
    
    CRITICAL INSTITUTIONAL REQUIREMENTS:
    1. INVESTMENT VERDICT:
       - Clear Rating (Buy/Hold/Sell), CMP, 12-18m Target Price, Upside/Downside %.
       - 3-line thesis structuring the Bull Case, Bear Case, and Central Investment Debate.
       - Reverse DCF: Calculate what implied revenue/earnings CAGR the current P/E is pricing in.
    2. SIGNATURE SCORES:
       - Earnings Quality Score (0-100) assessing cash conversion vs. accounting gains.
       - Management Execution Score (0-100) tracking guidance vs. actual delivery.
       - Governance Risk Premium adjustment.
    3. SEGMENT ECONOMICS & UNIT ECONOMICS:
       - Break down each division by Revenue contribution AND PBIT margin (show where true profits originate).
       - Extract operational unit economics KPIs (e.g., ticket volume, revenue per unit, meal counts, capacity headroom).
    4. SOTP VALUATION & SCENARIOS:
       - Sum-of-the-Parts (SOTP) valuation assigning specific multiples per segment + Net Cash + Option Value.
       - Rigorous Bull, Base, and Bear scenarios with operating assumptions and target prices.
    5. EXPECTATION VS REALITY & CATALYSTS:
       - Compare recent earnings/margin delivery against consensus expectations.
       - Build a Catalyst Calendar across 0-3 Months, 3-12 Months, and 12-36 Months.
    
    --- AUDITED FILING (PDF) ---
    [Attached document]
    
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
        return response.parsed
    finally:
        client.files.delete(name=uploaded_pdf.name)

@retry_on_gemini_unavailable()
def generate_ib_report(pdf_file_path: str, company_name: str, live_data: str, user_thesis: str = "") -> InvestmentBankingReport:
    uploaded_pdf = client.files.upload(file=pdf_file_path)
    
    prompt = f"""
    You are a Managing Director in Investment Banking (M&A, Leveraged Finance, and Strategic Advisory).
    Prepare an institutional Strategic Advisory Tear-Sheet & Transaction Profile for {company_name}.
    
    CRITICAL INSTITUTIONAL REQUIREMENTS:
    1. STRATEGIC SITUATION & CAPITAL ALLOCATION:
       - Enterprise Value, leverage multiples, liquidity runway, and excess cash deployment evaluation (Dividends vs Buybacks vs Capex vs M&A).
    2. STRATEGIC ALTERNATIVES MATRIX:
       - Evaluate Whole-Co Buyout, Strategic Minority Stake, Subsidiary Carve-out/JV, and Asset Monetization with realistic feasibility scores.
    3. HYPOTHETICAL TRANSACTION MODEL:
       - Structure a high-feasibility transaction perimeter (e.g., 49% strategic minority stake in payment or hospitality subsidiary).
       - Specify logical buyer archetypes, strategic rationale, and proposed governance/ownership.
    4. SOURCES & USES, SYNERGY BRIDGE & RETURNS:
       - Detail Uses of funds (purchase, fees, capex) and Sources (equity, debt, rollover).
       - Detail Revenue synergies, Cost synergies, and Integration friction.
       - Model Accretion/Dilution or IRR / Payback metrics.
    5. REGULATORY & EXECUTION ROADMAP:
       - Map required regulatory approvals (e.g., CCI, DIPAM, RBI, SEBI, Ministry clearances).
       - Final Boardroom Advisory Recommendations.
    
    --- AUDITED FILING (PDF) ---
    [Attached document]
    
    --- VERIFIED LIVE METRICS & RECENT DISCLOSURES ---
    {live_data}
    
    --- USER MANDATE / M&A OVERLAY ---
    {user_thesis if user_thesis else "Evaluate high-feasibility strategic transactions and capital structure optimization."}
    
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
        return response.parsed
    finally:
        client.files.delete(name=uploaded_pdf.name)

def answer_finance_question(message: str, context: str = "") -> str:
    prompt = f"""
    You are an expert institutional financial analyst and investment banker.
    
    CURRENT TERMINAL CONTEXT:
    {context if context else "No company report is currently loaded."}
    
    USER QUESTION:
    {message}
    
    Provide a professional, precise, and well-reasoned institutional answer.
    """
    response = client.models.generate_content(
        model='gemini-3.6-flash',
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.2)
    )
    return response.text