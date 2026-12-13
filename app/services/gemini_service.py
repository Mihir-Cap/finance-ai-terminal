import os
import requests
import difflib
import warnings
import re
import json  # <-- ADD THIS
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from google import genai
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type, retry_if_exception
from google.genai import types
from google.genai.errors import APIError
from app.core.config import settings
from app.schemas.report import EquityResearchReport, InvestmentBankingReport
from ddgs import DDGS # type: ignore
from app.pipeline.build_facts import build_facts  # <-- ADD THIS

client = genai.Client(api_key=settings.GEMINI_API_KEY)
FMP_API_KEY = settings.FMP_API_KEY

class MathValidationError(Exception):
    pass

# ==========================================
# TRANSIENT RETRY LOGIC (BLOCK 1)
# ==========================================
TRANSIENT_CODES = (429, 500, 503, 504)

def _is_transient(exc) -> bool:
    return isinstance(exc, APIError) and getattr(exc, "code", None) in TRANSIENT_CODES

def _log_retry(retry_state):
    exc = retry_state.outcome.exception()
    print(f"[retry] attempt {retry_state.attempt_number} failed: "
          f"{type(exc).__name__} code={getattr(exc, 'code', None)}: {exc}")

def retry_on_gemini_unavailable():
    return retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=4, max=30),
        retry=retry_if_exception(_is_transient),
        before_sleep=_log_retry,
    )

@retry_on_gemini_unavailable()
def _generate_structured(prompt: str, schema):
    response = client.models.generate_content(
        model="gemini-3.6-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.1,
        ),
    )
    return response.parsed

def extract_float(text) -> float:
    if not text: return 0.0
    match = re.search(r'[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', str(text).replace(',', ''))
    return float(match.group()) if match else 0.0

def safe_float(val, default=0.0) -> float:
    try:
        if val is None: return default
        return float(val)
    except (ValueError, TypeError):
        return default

def fmp_get(url: str) -> list | dict:
    try:
        r = requests.get(url, timeout=15)
        if r.status_code != 200:
            return []
            
        try:
            data = r.json()
        except ValueError:
            # Silently catch FMP returning blank HTML instead of JSON
            return []
            
        if isinstance(data, dict) and ("Error Message" in data or "message" in data or "Error" in data):
            return []
            
        return data
    except Exception:
        return []

# --- 1. STRICT CURRENCY & MATH ENGINE ---
def _legacy_validate_and_compute_equity(report: EquityResearchReport, raw_data: dict) -> EquityResearchReport:
    cmp = raw_data.get("cmp", 0.0)
    shares = raw_data.get("shares_out", 0.0)
    net_debt = raw_data.get("net_debt", 0.0)
    is_indian = raw_data.get("is_indian", False)
    
    gemini_cmp_str = str(report.investment_verdict.current_market_price)
    if "₹" in gemini_cmp_str or "Rs" in gemini_cmp_str:
        is_indian = True
        
    if cmp == 0.0:
        cmp = extract_float(gemini_cmp_str)
        
    # 1. Sum up SOTP Enterprise Value AND FORMAT UI FIRST
    sotp_ev = 0.0
    for item in report.sotp_valuation:
        val = extract_float(item.implied_value)
        # Safety net scale correction
        if val > 0 and val < 1000000:
            val = val * (10000000 if is_indian else 1000000000)
        sotp_ev += val
        
        # Format for UI regardless of math failure
        if is_indian:
            item.implied_value = f"₹{val / 10000000:,.2f} Cr"
        else:
            item.implied_value = f"${val / 1000000000:,.2f} B"
            
    if sotp_ev == 0.0:
        sotp_ev = raw_data.get("ev", 0.0)

    # 2. Core Equity Math
    equity_val = sotp_ev - net_debt
    conglomerate_discount = 0.04
    
    # 3. Early Return Guardrail
    if shares == 0.0 or shares == 1.0:
        report.investment_verdict.rating = "N/A"
        report.investment_verdict.target_price = "N/A"
        report.investment_verdict.upside_downside = "--"
        report.investment_verdict.implied_growth_expectation = "Unable to calculate exact Target Price: Missing valid outstanding share count. Check backend logs for API failures."
        return report

    # 4. Target Execution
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

    if is_indian:
        report.investment_verdict.current_market_price = f"₹{cmp:,.2f}"
        report.investment_verdict.target_price = f"₹{target:,.2f}"
        bridge = (
            f"Valuation Bridge: The total implied Operating Enterprise Value stands at ₹{sotp_ev/10000000:,.0f} Cr. "
            f"Subtracting net debt of ₹{net_debt/10000000:,.0f} Cr yields a total Equity Value of ₹{equity_val/10000000:,.0f} Cr. "
            f"Dividing this by the ~{shares/10000000:,.2f} Crore shares outstanding equates to a fair value of ₹{fair_value_ps:,.0f} per share. "
            f"Applying a 4% conglomerate discount results in a final Target Price of ₹{target:,.0f}."
        )
    else:
        report.investment_verdict.current_market_price = f"${cmp:,.2f}"
        report.investment_verdict.target_price = f"${target:,.2f}"
        bridge = (
            f"Valuation Bridge: The total implied Operating Enterprise Value stands at ${sotp_ev/1000000000:,.2f} Billion. "
            f"Subtracting net debt of ${net_debt/1000000000:,.2f} Billion yields a total Equity Value of ${equity_val/1000000000:,.2f} Billion. "
            f"Dividing this by the ~{shares/1000000000:,.2f} Billion shares outstanding equates to a fair value of ${fair_value_ps:,.2f} per share. "
            f"Applying a 4% conglomerate discount results in a final Target Price of ${target:,.2f}."
        )

    report.investment_verdict.implied_growth_expectation = bridge
    return report

# ==========================================
# BLOCK 3 - DETERMINISTIC VALUATION MATH
# ==========================================
CRORE = 10_000_000

def _v(fact):
    return fact.get("v") if isinstance(fact, dict) else None

def _find_metric(facts: dict, segment_name: str, basis: str):
    """Returns the metric in INR crore from facts.json, or None."""
    name = segment_name.strip().lower()
    if name in ("consolidated", "company", "group", "total"):
        key = {"ebitda": "ebitda", "revenue": "revenue", "pat": "pat"}.get(basis)
        return _v((facts.get("income") or {}).get(key, {})) if key else None
    
    rows = (facts.get("segments") or {}).get("rows", [])
    by_name = {r["name"].lower(): r for r in rows}
    match = difflib.get_close_matches(name, list(by_name), n=1, cutoff=0.6)
    return _v(by_name[match[0]].get(basis)) if match else None


def compute_equity_valuation(report, facts: dict, raw_data: dict):
    if not raw_data.get("is_indian", False):
        return _legacy_validate_and_compute_equity(report, raw_data)   # USD filings: old path

    notes = []
    cmp_ = raw_data.get("cmp", 0.0)
    verdict = report.investment_verdict

    # ---- shares (in crore): prefer the filing, cross-check with the market feed ----
    bal = facts.get("balance") or {}
    rep_shares = _v(bal.get("shares_outstanding_cr"))
    mkt_shares = raw_data.get("shares_out", 0.0) / CRORE
    if rep_shares and mkt_shares and abs(rep_shares / mkt_shares - 1) > 0.05:
        notes.append(f"Share count in filing ({rep_shares:,.2f} Cr) differs >5% from market data "
                     f"({mkt_shares:,.2f} Cr); market data used.")
        shares_cr = mkt_shares
    else:
        shares_cr = rep_shares or mkt_shares

    # ---- net debt (crore) from the filing ----
    gross, cash = _v(bal.get("gross_debt")), _v(bal.get("cash_and_investments"))
    if cash is not None:
        net_debt_cr = (gross or 0.0) - cash
        if gross is None:
            notes.append("No borrowings found in filing; treated as zero (lease liabilities not included).")
    else:
        net_debt_cr = raw_data.get("net_debt", 0.0) / CRORE
        notes.append("Net debt taken from market-data API because the filing value was not extracted.")

    # ---- SOTP: python multiplies, the LLM only chose segment, basis and multiple ----
    ev_cr = eq_cr = 0.0
    kept = []
    for item in report.sotp_valuation:
        metric = _find_metric(facts, item.segment, item.basis)
        if metric is None:
            notes.append(f"Dropped SOTP row '{item.segment}': no {item.basis} value in facts.")
            continue
        value = metric * item.applied_multiple
        item.implied_value = f"₹{value:,.0f} Cr"
        if item.basis == "pat":
            eq_cr += value          # P/E gives EQUITY value directly: no net-debt deduction
        else:
            ev_cr += value          # EV multiples give enterprise value
        kept.append(item)
    report.sotp_valuation = kept

    if not kept or not shares_cr:
        verdict.rating, verdict.target_price, verdict.upside_downside = "N/A", "N/A", "--"
        verdict.implied_growth_expectation = ("Target price not computed: missing "
                                              + ("valuation inputs. " if not kept else "share count. ")
                                              + " ".join(notes))
        return report

    equity_cr = ev_cr - net_debt_cr + eq_cr
    discount = 0.04 if len(kept) >= 3 else 0.0       # conglomerate discount only for multi-segment groups
    fair_ps = equity_cr / shares_cr                  # crore / crore = rupees per share
    target = fair_ps * (1 - discount)

    mcap_cr = cmp_ * shares_cr
    if mcap_cr and not (0.2 <= equity_cr / mcap_cr <= 5):
        notes.append("SOTP equity value is more than 5x away from market cap: check multiples and units.")

    if cmp_ > 0:
        upside = target / cmp_ - 1
        verdict.rating = "BUY" if upside > 0.15 else "SELL" if upside < -0.05 else "HOLD"
        verdict.upside_downside = f"{upside * 100:+.2f}%"
        verdict.current_market_price = f"₹{cmp_:,.2f}"
    else:
        verdict.rating, verdict.upside_downside = "N/A", "--"
        notes.append("No market price available, so rating and upside are not computed.")
    verdict.target_price = f"₹{target:,.2f}"

    verdict.implied_growth_expectation = (
        f"Valuation bridge: enterprise value from EV-based rows ₹{ev_cr:,.0f} Cr"
        f" + equity value from P/E rows ₹{eq_cr:,.0f} Cr"
        f" − net debt ₹{net_debt_cr:,.0f} Cr = equity value ₹{equity_cr:,.0f} Cr."
        f" ÷ {shares_cr:,.2f} Cr shares = ₹{fair_ps:,.2f} per share."
        f" Conglomerate discount {discount * 100:.0f}% → target ₹{target:,.2f}."
        + ((" Data notes: " + " ".join(notes)) if notes else "")
    )
    return report


def validate_and_compute_ib(report: InvestmentBankingReport) -> InvestmentBankingReport:
    return report

# --- 2. DATA INGESTION (HYBRID FMP + YFINANCE) ---
def fetch_financial_ratios(ticker_symbol: str) -> tuple[str, dict]:
    try:
        base_url = "https://financialmodelingprep.com/stable"
        
        usd_inr_rate = 84.0
        fx_resp = fmp_get(f"{base_url}/quote?symbol=USDINR&apikey={FMP_API_KEY}")
        if fx_resp and isinstance(fx_resp, list):
            usd_inr_rate = safe_float(fx_resp[0].get("price", 84.0), 84.0)

        # Removed the blind .NS auto-correction trap
        profile_resp = fmp_get(f"{base_url}/profile?symbol={ticker_symbol}&apikey={FMP_API_KEY}")
        profile = profile_resp[0] if isinstance(profile_resp, list) and len(profile_resp) > 0 else {}
        
        quote_resp = fmp_get(f"{base_url}/quote?symbol={ticker_symbol}&apikey={FMP_API_KEY}")
        quote = quote_resp[0] if isinstance(quote_resp, list) and len(quote_resp) > 0 else {}
        
        metrics_resp = fmp_get(f"{base_url}/key-metrics-ttm?symbol={ticker_symbol}&apikey={FMP_API_KEY}")
        metrics = metrics_resp[0] if isinstance(metrics_resp, list) and len(metrics_resp) > 0 else {}
        
        # New Ratios-TTM endpoint
        ratios_resp = fmp_get(f"{base_url}/ratios-ttm?symbol={ticker_symbol}&apikey={FMP_API_KEY}")
        ratios = ratios_resp[0] if isinstance(ratios_resp, list) and len(ratios_resp) > 0 else {}
        
        bs_resp = fmp_get(f"{base_url}/balance-sheet-statement?symbol={ticker_symbol}&limit=1&apikey={FMP_API_KEY}")
        bs = bs_resp[0] if isinstance(bs_resp, list) and len(bs_resp) > 0 else {}
        
        inc_resp = fmp_get(f"{base_url}/income-statement?symbol={ticker_symbol}&limit=1&apikey={FMP_API_KEY}")
        inc = inc_resp[0] if isinstance(inc_resp, list) and len(inc_resp) > 0 else {}
        
        print(f"--- FMP /STABLE/ DIAGNOSTICS FOR {ticker_symbol} ---")
        print("PROFILE LOADED:", "Yes" if profile else "No")
        print("QUOTE LOADED:", "Yes" if quote else "No")
        
        currency = profile.get("currency", "")
        is_indian_stock = ticker_symbol.upper().endswith(('.NS', '.BO'))
        
        current_price = safe_float(quote.get('price', profile.get('price')))
        # Renamed to marketCap
        market_cap_val = safe_float(quote.get('marketCap', profile.get('marketCap')))
        shares_out = safe_float(quote.get('sharesOutstanding'))
        
        if shares_out == 0.0 and current_price > 0 and market_cap_val > 0:
            shares_out = market_cap_val / current_price
        if shares_out == 0.0:
            shares_out = safe_float(inc.get('weightedAverageShsOutDil', inc.get('weightedAverageShsOut')))
        if market_cap_val == 0.0 and shares_out > 0 and current_price > 0:
            market_cap_val = shares_out * current_price
            
        # THE YFINANCE FALLBACK (Saves Indian Tickers)
        if shares_out == 0.0 or current_price == 0.0:
            print(f"FMP failed for {ticker_symbol}, triggering yfinance fallback...")
            try:
                import yfinance as yf
                yf_ticker = yf.Ticker(ticker_symbol)
                fast_info = yf_ticker.fast_info
                
                if current_price == 0.0:
                    current_price = safe_float(getattr(fast_info, 'last_price', 0.0))
                if shares_out == 0.0:
                    shares_out = safe_float(getattr(fast_info, 'shares', 0.0))
                if market_cap_val == 0.0 and shares_out > 0 and current_price > 0:
                    market_cap_val = shares_out * current_price
            except Exception as e:
                print(f"yfinance fallback failed: {e}")

        print("FINAL SHARES:", shares_out, "PRICE:", current_price)

        total_debt_val = safe_float(bs.get('totalDebt'))
        total_cash_val = safe_float(bs.get('cashAndCashEquivalents'))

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
        
        # Updated specific JSON Keys for the /stable/ endpoints
        pe_ratio = f"{ratios.get('priceToEarningsRatioTTM', 0):.2f}x" if ratios.get('priceToEarningsRatioTTM') else 'N/A'
        pb_ratio = f"{ratios.get('priceToBookRatioTTM', 0):.2f}x" if ratios.get('priceToBookRatioTTM') else 'N/A'
        roe = f"{metrics.get('returnOnEquityTTM', 0) * 100:.2f}%" if metrics.get('returnOnEquityTTM') else 'N/A'
        roce = f"{metrics.get('returnOnInvestedCapitalTTM', 0) * 100:.2f}%" if metrics.get('returnOnInvestedCapitalTTM') else 'N/A'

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
            # Fixed double backslash newline error
            return "\n\n".join(aggregated_results)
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

# ==========================================
# BLOCK 2 - THE REPORT GENERATORS
# ==========================================
def _compact_facts(node):
    """Drops quotes/units to save tokens; keeps value + page + status."""
    if isinstance(node, dict):
        if "v" in node and "page" in node:
            return {"v": node["v"], "page": node["page"], "status": node.get("status")}
        return {k: _compact_facts(v) for k, v in node.items() if k != "data_quality"}
    if isinstance(node, list):
        return [_compact_facts(x) for x in node]
    return node


def generate_equity_report(facts_dict: dict, company_name: str, live_data: str,
                           raw_data: dict, user_thesis: str = ""):
    facts_json_str = json.dumps(_compact_facts(facts_dict), indent=1)
    prompt = f"""
    You are a Lead Buy-Side Equity Research Analyst. Conduct an Equity Research analysis on {company_name}.

    CRITICAL INSTRUCTIONS:
    1. SINGLE SOURCE OF TRUTH: use ONLY the numbers in the FACTS JSON. Never invent a number.
    2. Do NOT compute the target price, rating, upside, or any SOTP implied value. Python does that.
    3. SOTP TABLE: each row needs `segment` (must match a segment name in FACTS, or 'Consolidated'),
       `basis` (ebitda | pbit | revenue | pat; only a metric that exists in FACTS for that row),
       `applied_multiple` (a plain number, anchored to the live P/E or EV/EBITDA in METRICS) and
       `rationale`. Leave `implied_value` empty.
       If the company has no business segments with reported profit (for example IT services that
       report by geography), return ONE row: segment='Consolidated', basis='pat',
       applied_multiple=<live P/E>.
    4. ACTUAL VS PRIOR YEAR: exactly 5 rows: "Revenue", "EBITDA", "PAT", "EPS", "Net Debt/EBITDA".
       Use "N/A" if missing.
    5. POLICY & GOVERNANCE RISK: tailor strictly to the company's country and sector.
    6. USER THESIS (optional; shape the narrative with it, but it never overrides FACTS): {user_thesis or "None"}

    --- LIVE METRICS (market data, not from the filing) ---
    {live_data}

    --- FACTS JSON (SINGLE SOURCE OF TRUTH) ---
    {facts_json_str}
    """
    report = _generate_structured(prompt, EquityResearchReport)
    return compute_equity_valuation(report, facts_dict, raw_data)


def generate_ib_report(facts_dict: dict, company_name: str, live_data: str, user_thesis: str = ""):
    facts_json_str = json.dumps(_compact_facts(facts_dict), indent=1)
    prompt = f"""
    You are a Managing Director in M&A. Prepare a Strategic Advisory Profile for {company_name}.

    CRITICAL INSTRUCTIONS:
    1. SINGLE SOURCE OF TRUTH: use ONLY the numbers in the FACTS JSON. Never invent a number.
    2. STRATEGIC MANDATE from the user (the hypothetical transaction MUST follow it if given): {user_thesis or "None given. Choose the most feasible transaction yourself."}
    3. Label buyer names as illustrative archetypes, not facts.

    --- LIVE METRICS (market data, not from the filing) ---
    {live_data}

    --- FACTS JSON (SINGLE SOURCE OF TRUTH) ---
    {facts_json_str}
    """
    return validate_and_compute_ib(_generate_structured(prompt, InvestmentBankingReport))

def answer_finance_question(message: str, context: str = "") -> str:
    prompt = f"CURRENT TERMINAL CONTEXT:\n{context}\n\nUSER QUESTION:\n{message}"
    response = client.models.generate_content(
        model='gemini-3.6-flash',
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.2)
    )
    return response.text

