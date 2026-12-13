import json
import os
import shutil
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from app.services.llm_client import generate_structured

from app.schemas.common import ReturnPeriod
from app.schemas.equity_summary import EquitySummaryReport
from app.schemas.equity_indepth import (
    EquityInDepthReport,
    BusinessOverviewSection,
    CostAndCapitalSection,
    IndustryAndMacroSection,
    StrategicMoatSection,
    QuarterlyAndYoYSection,
    FinancialPerformanceSection,
    ReturnsAndBalanceSheetSection,
    RatiosAndQualitySection,
    GovernanceAndOwnershipSection,
    ValuationSection,
    RisksAndAuditSection,
    PricePoint,
)
from app.math.equity_math import (
    compute_equity_summary_math,
    compute_equity_indepth_math,
)
from app.pipeline.cache_store import (
    save_run_context,
    load_run_context,
    update_run_context,
)
from app.services.llm_client import client, generate_structured
from app.services.market_data import fetch_market_bundle, sanitize_ticker

PDF_CACHE_DIR = os.path.join("cache", "pdfs")
os.makedirs(PDF_CACHE_DIR, exist_ok=True)


# =========================================================
# INTERNAL EXTRACTION WRAPPERS (Structured LLM I/O)
# =========================================================
class ExtractedFact(BaseModel):
    v: Optional[float] = Field(default=None, description="Numeric value in target unit (INR Cr for Indian, USD M for US)")
    page: Optional[int] = Field(default=None, description="Exact PDF page number where figure appears")


class ExtractedIncome(BaseModel):
    revenue: ExtractedFact = Field(default_factory=ExtractedFact)
    ebitda: ExtractedFact = Field(default_factory=ExtractedFact)
    ebit: ExtractedFact = Field(default_factory=ExtractedFact)
    pat: ExtractedFact = Field(default_factory=ExtractedFact)
    eps: ExtractedFact = Field(default_factory=ExtractedFact)


class ExtractedBalance(BaseModel):
    gross_debt: ExtractedFact = Field(
        default_factory=ExtractedFact,
        description="Total debt INCLUDING bank borrowings, lease liabilities, and operational/gold-on-loan debt"
    )
    cash_and_investments: ExtractedFact = Field(default_factory=ExtractedFact)
    shares_outstanding_cr: ExtractedFact = Field(
        default_factory=ExtractedFact,
        description="Shares outstanding in CRORES (for Indian) or MILLIONS (for US/Global)"
    )
    equity: ExtractedFact = Field(default_factory=ExtractedFact, description="Total shareholders equity / net worth")


class ExtractedSegment(BaseModel):
    name: str
    revenue: ExtractedFact = Field(default_factory=ExtractedFact)
    ebitda: ExtractedFact = Field(default_factory=ExtractedFact)
    pbit: ExtractedFact = Field(default_factory=ExtractedFact)


class ExtractedCoreFacts(BaseModel):
    fiscal_year: str = Field(default="FY26", description="Latest audited fiscal year in the filing")
    currency: str = Field(default="INR_crore", description="INR_crore or USD_million")
    income: ExtractedIncome = Field(default_factory=ExtractedIncome)
    balance: ExtractedBalance = Field(default_factory=ExtractedBalance)
    segments: List[ExtractedSegment] = Field(default_factory=list)


class EquityStep1Payload(BaseModel):
    core_facts: ExtractedCoreFacts
    summary: EquitySummaryReport


class InDepthPartA(BaseModel):
    business_overview: BusinessOverviewSection
    cost_and_capital: CostAndCapitalSection
    industry_and_macro: IndustryAndMacroSection
    strategic_moat: StrategicMoatSection
    quarterly_and_yoy: QuarterlyAndYoYSection


class InDepthPartB(BaseModel):
    financial_performance: FinancialPerformanceSection
    returns_and_balance_sheet: ReturnsAndBalanceSheetSection
    ratios_and_quality: RatiosAndQualitySection
    governance_and_ownership: GovernanceAndOwnershipSection
    valuation: ValuationSection
    risks_and_audit: RisksAndAuditSection


# =========================================================
# PDF UPLOAD HELPER (Waits cleanly until ACTIVE)
# =========================================================
def _upload_pdf_and_wait(pdf_path: str):
    uploaded = client.files.upload(file=pdf_path)
    for _ in range(20):
        state = getattr(uploaded, "state", None)
        state_name = getattr(state, "name", str(state)) if state else "ACTIVE"
        if "ACTIVE" in state_name.upper():
            return uploaded
        if "FAILED" in state_name.upper():
            raise RuntimeError("Gemini File API failed to process the uploaded PDF.")
        time.sleep(1.5)
        uploaded = client.files.get(name=uploaded.name)
    return uploaded


def _safe_delete_remote_file(uploaded):
    if uploaded is not None:
        try:
            client.files.delete(name=uploaded.name)
        except Exception:
            pass


# =========================================================
# STEP 1: PAGE 1 NORMAL EXECUTIVE REPORT
# =========================================================
def generate_equity_summary(
    pdf_file_path: str,
    company_name: str,
    ticker_symbol: str,
    user_thesis: str = "",
    manual_cmp: Optional[float] = None,
) -> EquitySummaryReport:
    """
    Step 1: Extracts audited facts + builds the concise Page 1 Executive Brief,
    runs deterministic Python math, applies company brand theme, and caches state for Step 2.
    """
    clean_ticker = sanitize_ticker(ticker_symbol)
    is_indian = clean_ticker.endswith((".NS", ".BO"))
    unit_rule = (
        "ALL monetary figures MUST be in INR Crores (₹ Cr) and shares_outstanding_cr in CRORES (e.g. 88.78 for 88.78 Cr shares). Never use USD ($) for an Indian stock."
        if is_indian
        else "ALL monetary figures MUST be in USD Millions ($M) and shares_outstanding_cr in MILLIONS (e.g. 15200 for 15.2B shares). Never use INR (₹) for a non-Indian stock."
    )

    # 1. Fetch live market bundle (CMP, 52W, 1D-5Y returns, chart points, web disclosures)
    live_text, raw_data = fetch_market_bundle(
        company_name=company_name,
        ticker_symbol=clean_ticker,
        manual_cmp=manual_cmp,
    )

    # 2. Persist a clean copy of the PDF locally for Step 2 (so user never re-uploads)
    report_id = uuid.uuid4().hex[:12]
    os.makedirs(PDF_CACHE_DIR, exist_ok=True)
    cached_pdf_path = os.path.join(PDF_CACHE_DIR, f"{report_id}.pdf")
    shutil.copy2(pdf_file_path, cached_pdf_path)

    prompt = f"""
You are a Lead Buy-Side Equity Research Analyst preparing PAGE 1 (Executive Brief) for {company_name} ({clean_ticker}).

STRICT RULES:
1. UNIT CONSISTENCY: {unit_rule}
2. AUDITED FACTS (`core_facts`): Extract exact latest-FY consolidated Revenue, EBITDA, EBIT, PAT, EPS, Total Debt (include bank borrowings + lease liabilities + gold-on-loan/operational debt), Cash & Investments, Diluted Shares, Shareholders Equity, and Operating Segments directly from the PDF with exact page numbers.
3. SOTP INPUTS (`summary.sotp_inputs`): List ONLY operating segments matching `core_facts.segments` (or 'Consolidated' if no segment profit exists). NEVER add Net Cash or Net Debt rows. Choose `basis='ebitda'` whenever possible (Python automatically converts segment PBIT to 1Y Forward EBITDA if the filing only reports PBIT). Leave `implied_value` empty.
4. FORWARD VALUATION INPUTS (CRITICAL FOR CONSISTENCY):
   - Populate `summary.forward_ebitda_1y` (FY+1 EBITDA), `summary.forward_eps_2y` (FY+2 normalized continuing EPS, excluding one-off demerger charges), `summary.forward_ev_ebitda_multiple`, and `summary.forward_pe_multiple` so they EXACTLY match the forward numbers in your `compact_financial_rows` table.
   - Leave `verdict.base_target_price`, `verdict.upside_downside_pct`, `verdict.preferred_entry_price`, and `verdict.prob_weighted_value` as '--' — Python computes them strictly.
5. PAGE 1 QUALITY & CORPORATE STRUCTURE CLARITY:
   - If the company recently underwent a major demerger/spin-off (e.g., spinning off a famous legacy division like Textiles or Real Estate into a separate listed entity), explicitly state that inside `sector_and_industry` (e.g., "Precision Engineering & Aerospace — Post-Demerger Parent; Legacy Textiles spun off into Raymond Lifestyle") AND in the first sentence of `about_company`.
   - `about_company`: 1 crisp editorial paragraph covering heritage, current continuing divisions, flagship brands, and competitive edge.
   - `core_thesis`: Sharp 1-sentence Bull Case, 1-sentence Bear Case, and the single Key Debate driving valuation.
   - `key_highlights`: 5 to 6 concise, data-backed bullets with `(p.xx)` citations where sourced from the filing.
   - `compact_financial_periods` & `compact_financial_rows`: 4 columns (last 2 audited FYs + 2 forward estimate years) covering Net Revenue, % Growth YoY, EBITDA, EBITDA %, PAT, EPS, ROE %, EV/EBITDA.
   - `brand_suggestion`: Provide the company's official corporate primary, secondary, and accent hex colors.

--- LIVE MARKET SNAPSHOT & RECENT DISCLOSURES ---
{live_text}

--- USER THESIS / FOCUS ---
{user_thesis if user_thesis else "Conduct an objective, institutional standalone equity analysis."}
"""

    uploaded_pdf = _upload_pdf_and_wait(cached_pdf_path)
    try:
        payload: EquityStep1Payload = generate_structured(
        contents=prompt,
        schema=EquityStep1Payload,
        tier="heavy",
        pdf_path=cached_pdf_path,
    )
    finally:
        _safe_delete_remote_file(uploaded_pdf)

    # Convert core_facts to standard ledger dict for equity_math.py
    facts_dict: Dict[str, Any] = {
        "meta": {
            "company": company_name,
            "ticker": clean_ticker,
            "fy": payload.core_facts.fiscal_year,
            "currency": "INR_crore" if is_indian else "USD_million",
        },
        "income": payload.core_facts.income.model_dump(),
        "balance": payload.core_facts.balance.model_dump(),
        "segments": [s.model_dump() for s in payload.core_facts.segments],
    }

    summary = payload.summary
    summary.report_id = report_id
    summary.company_name = company_name
    summary.ticker_symbol = clean_ticker
    summary.report_date = raw_data.get("as_of_date") or datetime.now().strftime("%d %b %Y")

    # Inject verified live market data into Stock Snapshot before math engine
    summary.stock_snapshot.as_of_date = summary.report_date
    if raw_data.get("high_low_52w") and raw_data["high_low_52w"] != "--":
        summary.stock_snapshot.high_low_52w = raw_data["high_low_52w"]
    if raw_data.get("dividend_yield") and raw_data["dividend_yield"] != "--":
        summary.stock_snapshot.dividend_yield = raw_data["dividend_yield"]
    if raw_data.get("returns"):
        summary.stock_snapshot.absolute_returns = [
            ReturnPeriod(period=r["period"], value=r["value"]) for r in raw_data["returns"]
        ]

    # Run deterministic Python Math Engine + Dynamic Company Color Theme
    summary, derived_ledger = compute_equity_summary_math(summary, facts_dict, raw_data)

    # Cache everything so Step 2 (In-Depth) reuses exact numbers & PDF
    save_run_context(
        {
            "report_type": "equity_research",
            "company_name": company_name,
            "ticker_symbol": clean_ticker,
            "user_thesis": user_thesis,
            "pdf_path": cached_pdf_path,
            "live_text": live_text,
            "raw_data": raw_data,
            "facts": facts_dict,
            "derived": derived_ledger,
            "summary": summary.model_dump(),
            "in_depth": None,
        },
        report_id=report_id,
    )
    return summary


# =========================================================
# STEP 2: FULL 12-SECTION IN-DEPTH INSTITUTIONAL REPORT
# =========================================================
def generate_equity_indepth(report_id: str, force_refresh: bool = False) -> EquityInDepthReport:
    """
    Step 2: Loads cached Step 1 ledger + PDF by report_id, generates the 11 in-depth
    sections in two focused Gemini passes, locks all math via Python, and caches output.
    """
    ctx = load_run_context(report_id)
    if not ctx:
        raise ValueError(f"Session '{report_id}' not found. Please run the Page 1 report first.")

    if ctx.get("in_depth") and not force_refresh:
        return EquityInDepthReport.model_validate(ctx["in_depth"])

    company_name = ctx["company_name"]
    ticker_symbol = ctx["ticker_symbol"]
    pdf_path = ctx["pdf_path"]
    if not os.path.exists(pdf_path):
        raise FileNotFoundError("Cached PDF filing is no longer available. Please re-run Step 1.")

    facts = ctx["facts"]
    derived = ctx["derived"]
    raw_data = ctx["raw_data"]
    live_text = ctx["live_text"]
    user_thesis = ctx.get("user_thesis", "")
    summary_obj = EquitySummaryReport.model_validate(ctx["summary"])

    sym = derived["currency_symbol"]
    unit = derived["unit"]
    frozen_ledger = json.dumps(
        {
            "facts": facts,
            "python_derived_valuation": {
                "cmp": derived["core"]["cmp"],
                "base_target": derived["base_target"],
                "bear_px": derived["bear_px"],
                "bull_px": derived["bull_px"],
                "prob_weighted_px": derived["prob_weighted_px"],
                "buy_below_px": derived["buy_below_px"],
                "rating": summary_obj.verdict.rating,
                "bridge": derived["bridge_text"],
            },
        },
        indent=2,
    )

    uploaded_pdf = _upload_pdf_and_wait(pdf_path)
    try:
        # --- PASS A: Sections 2 to 6 (Business, Costs, Macro, Moat/SWOT/Porter, Quarterly/One-Offs/YoY) ---
        prompt_a = f"""
You are a Lead Buy-Side Equity Research Analyst writing PART 1 (Sections 2–6) of an institutional In-Depth Equity Research Report for {company_name} ({ticker_symbol}).

CRITICAL GROUNDING RULES:
- Use ONLY figures consistent with the FROZEN LEDGER below and the uploaded annual report PDF.
- Currency & Units: Strictly use `{sym}` and `{unit}`. Never contradict the frozen ledger.
- Cite PDF page numbers as `(p.xx)` wherever figures come from the filing.
- Do NOT write generic macro essays. For `industry_and_macro.macro_transmission_table`, connect each macro indicator (GDP, Inflation, Rates, FX, Key Commodity/Policy) directly to this company's P&L and valuation multiple.
- For `business_overview.segment_table`, explicitly show BOTH `revenue_share_pct` AND `profit_contribution_pct` so the reader sees where true profits originate, plus `unit_economics` KPIs.
- For `strategic_moat`, populate SWOT, all 5 Porter forces, AND the Moat Scorecard (both `score_out_of_5` and `strength_tag`) with a sharp `moat_limits_takeaway` (what the moat protects vs. what it doesn't).
- For `quarterly_and_yoy`, include recent quarterly results, any `one_offs_bridge` items separating reported vs. underlying profit, AND the mandatory 5 rows in `actual_vs_prior_year` (Revenue, EBITDA, PAT, EPS, Net Debt/EBITDA).

--- FROZEN VERIFIED LEDGER (DO NOT CONTRADICT) ---
{frozen_ledger}

--- LIVE MARKET & RECENT DISCLOSURES ---
{live_text}

--- USER THESIS ---
{user_thesis or "Objective institutional equity analysis."}
"""
        part_a: InDepthPartA = generate_structured(
            contents=[prompt_a, uploaded_pdf],
            schema=InDepthPartA,
            temperature=0.1,
        )

        # --- PASS B: Sections 7 to 12 (Multi-Year Model, DuPont/Debt/CFO, Ratios/EQ, Governance/Flows, Valuation Narrative, Risks/Triggers/Audit) ---
        prompt_b = f"""
You are a Lead Buy-Side Equity Research Analyst writing PART 2 (Sections 7–12) of an institutional In-Depth Equity Research Report for {company_name} ({ticker_symbol}).

CRITICAL GROUNDING RULES:
- Match EVERY headline number, target price, rating ({summary_obj.verdict.rating}), base target ({summary_obj.verdict.base_target_price}), and buy-below entry ({summary_obj.verdict.preferred_entry_price}) to the FROZEN LEDGER below.
- Currency & Units: Strictly use `{sym}` and `{unit}`.
- `financial_performance.annual_model`: Provide 4–5 historical audited years (from comparative statements / multi-year highlights in the PDF) + 2 forward estimate years (`is_estimate=True`).
- `returns_and_balance_sheet`:
  * `dupont_table`: Net Margin %, Asset Turnover (x), Equity Multiplier (x), ROE %, ROA % across available years (Python verifies the identity).
  * `debt_stack_table`: Decompose total debt (Bank borrowings + Operational/Gold-on-loan debt + Lease liabilities = Total Debt, plus Equity & Inventory) for Prior vs. Current FY so hidden/operational debt is transparent.
  * `cash_conversion_series`: Multi-year EBITDA vs. Operating Cash Flow (CFO).
- `ratios_and_quality`: Provide multi-year ratio table AND all 6 `earnings_quality_factors` (Revenue Quality, Profit Quality, Cash Conversion, Receivables, Leverage, Interest Burden).
- `governance_and_ownership`: Extract real KMP leadership roster, Governance Checks (Promoter %, Pledge %, MD/KMP pay vs. median, Board attendance, Leadership turnover, Auditor), and multi-year shareholding pattern (Promoters, FII, DII, Public).
- `valuation`: Explain methodology, fill `current_multiples`, write Bear/Base/Bull `what_has_to_happen` narratives (Python overwrites all numeric scenario targets, sensitivity grids, Reverse DCF, and football field bars). Only include `peer_comparison` or `broker_targets` if grounded in provided disclosures; leave empty rather than guessing.
- `risks_and_audit`: Populate ranked `downside_risks`, `upside_risks`, `policy_and_regulatory_deep_dive`, `catalyst_calendar` (0–3M, 3–12M, 12–36M), `triggers_to_watch` (explicit upgrade/downgrade levels), `final_conclusion`, `how_to_check_my_work` (exact statement + page numbers), and honest `data_limits`.

--- FROZEN VERIFIED LEDGER (DO NOT CONTRADICT) ---
{frozen_ledger}

--- LIVE MARKET & RECENT DISCLOSURES ---
{live_text}

--- USER THESIS ---
{user_thesis or "Objective institutional equity analysis."}
"""
        part_b: InDepthPartB = generate_structured(
            contents=[prompt_b, uploaded_pdf],
            schema=InDepthPartB,
            temperature=0.1,
        )
    finally:
        _safe_delete_remote_file(uploaded_pdf)

    # Inject verified Python historical price points into Governance & Shareholding chart
    if raw_data.get("price_points"):
        part_b.governance_and_ownership.price_history_points = [
            PricePoint(date_label=p["date_label"], price=p["price"])
            for p in raw_data["price_points"]
        ]

    # Assemble full 12-section report
    indepth = EquityInDepthReport(
        summary=summary_obj,
        business_overview=part_a.business_overview,
        cost_and_capital=part_a.cost_and_capital,
        industry_and_macro=part_a.industry_and_macro,
        strategic_moat=part_a.strategic_moat,
        quarterly_and_yoy=part_a.quarterly_and_yoy,
        financial_performance=part_b.financial_performance,
        returns_and_balance_sheet=part_b.returns_and_balance_sheet,
        ratios_and_quality=part_b.ratios_and_quality,
        governance_and_ownership=part_b.governance_and_ownership,
        valuation=part_b.valuation,
        risks_and_audit=part_b.risks_and_audit,
    )

    # Lock all Step 2 math deterministically in Python
    indepth = compute_equity_indepth_math(indepth, facts, derived)

    # Save completed Step 2 report in cache
    update_run_context(
        report_id,
        {
            "summary": indepth.summary.model_dump(),
            "in_depth": indepth.model_dump(),
        },
    )
    return indepth