import json
import os
import shutil
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.math.ib_math import compute_ib_indepth_math, compute_ib_summary_math
from app.pipeline.cache_store import (
    load_run_context,
    save_run_context,
    update_run_context,
)
from app.schemas.ib_indepth import (
    AlternativesAndRegulatorySection,
    DealFinancialsSection,
    DealTermsAndVerdictSection,
    IBInDepthReport,
    PrecedentDealRow,
    TargetAndValuationSection,
    TargetProfileCard,
)
from app.schemas.ib_summary import IBSummaryReport
from app.services.llm_client import client, generate_structured
from app.services.market_data import (
    fetch_live_usd_inr,
    fetch_market_bundle,
    sanitize_ticker,
)

PDF_CACHE_DIR = os.path.join("cache", "pdfs")
os.makedirs(PDF_CACHE_DIR, exist_ok=True)


# =========================================================
# INTERNAL EXTRACTION WRAPPERS (Structured LLM I/O)
# =========================================================
class IBExtractedFact(BaseModel):
    v: Optional[float] = Field(
        default=None,
        description="Numeric value in target unit (INR Cr for Indian stocks, USD M for US stocks)",
    )
    page: Optional[int] = Field(
        default=None,
        description="Exact PDF page number where this figure appears",
    )


class IBBuyerIncome(BaseModel):
    revenue: IBExtractedFact = Field(default_factory=IBExtractedFact)
    ebitda: IBExtractedFact = Field(default_factory=IBExtractedFact)
    pat: IBExtractedFact = Field(default_factory=IBExtractedFact)
    eps: IBExtractedFact = Field(default_factory=IBExtractedFact)


class IBBuyerBalance(BaseModel):
    gross_debt: IBExtractedFact = Field(
        default_factory=IBExtractedFact,
        description="Total debt INCLUDING non-current borrowings, current borrowings, lease liabilities, and operational/gold debt",
    )
    cash_and_investments: IBExtractedFact = Field(
        default_factory=IBExtractedFact,
        description="Cash, bank balances, and current/liquid marketable investments",
    )
    shares_outstanding_cr: IBExtractedFact = Field(
        default_factory=IBExtractedFact,
        description="Diluted shares in CRORES (Indian) or MILLIONS (US/Global)",
    )
    equity: IBExtractedFact = Field(default_factory=IBExtractedFact)


class IBBuyerCashFlow(BaseModel):
    cfo: IBExtractedFact = Field(
        default_factory=IBExtractedFact,
        description="Net Cash Generated from Operating Activities (latest FY)",
    )
    capex: IBExtractedFact = Field(
        default_factory=IBExtractedFact,
        description="Capital expenditure / purchase of PPE and intangibles (positive number)",
    )


class IBCoreFacts(BaseModel):
    fiscal_year: str = Field(default="FY26")
    currency: str = Field(default="INR_crore", description="INR_crore or USD_million")
    income: IBBuyerIncome = Field(default_factory=IBBuyerIncome)
    balance: IBBuyerBalance = Field(default_factory=IBBuyerBalance)
    cashflow: IBBuyerCashFlow = Field(default_factory=IBBuyerCashFlow)


class IBStep1Payload(BaseModel):
    core_facts: IBCoreFacts
    summary: IBSummaryReport


class IBStep2NarrativePayload(BaseModel):
    """Lean Step 2 LLM payload — Python populates all numerical financial tables deterministically."""
    football_field_commentary: str = Field(
        default="",
        description="Concise 2-sentence interpretation of offer EV vs. walk-away ceiling.",
    )
    precedent_transactions: List[PrecedentDealRow] = Field(
        default_factory=list,
        description="ONLY real acquisitions disclosed in the PDF's Business Combinations / M&A notes with exact (p.xx) citations. Leave empty if none exist.",
    )
    precedent_note: str = Field(
        default="",
        description="Source note stating whether precedents came from filing Business Combinations notes or if no recent M&A disclosures exist in the filing.",
    )
    accretion_commentary: str = Field(
        default="",
        description="Concise banker commentary explaining the Python-computed Y1-Y3 EPS accretion/dilution drivers (especially foregone cash interest vs. synergy ramp).",
    )
    returns_commentary: str = Field(
        default="",
        description="Concise banker commentary interpreting the Python-computed 7-year IRR, NPV, payback, and walk-away EV.",
    )
    alternatives_and_regulatory: AlternativesAndRegulatorySection
    deal_terms_and_verdict: DealTermsAndVerdictSection


# =========================================================
# PDF UPLOAD HELPER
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
# STEP 1: PAGE 1 IB EXECUTIVE DEAL TEAR-SHEET
# =========================================================
def generate_ib_summary(
    pdf_file_path: str,
    company_name: str,
    ticker_symbol: str,
    user_mandate: str = "",
    manual_cmp: Optional[float] = None,
) -> IBSummaryReport:
    """
    Step 1 (IB): Extracts audited buyer financials + proposes a sector-appropriate target archetype,
    runs deterministic Python M&A math (True EV, Live Unified FX, Accretion, 7-Yr IRR, Walk-Away EV),
    applies the company's dynamic brand palette, and caches state for Step 2.
    """
    clean_ticker = sanitize_ticker(ticker_symbol)
    is_indian = clean_ticker.endswith((".NS", ".BO"))
    unit_rule = (
        "ALL monetary figures MUST be in INR Crores (₹ Cr) and shares_outstanding_cr in CRORES. Never use USD ($) for an Indian company."
        if is_indian
        else "ALL monetary figures MUST be in USD Millions ($M) and shares_outstanding_cr in MILLIONS. Never use INR (₹) for a non-Indian company."
    )

    live_text, raw_data = fetch_market_bundle(
        company_name=company_name,
        ticker_symbol=clean_ticker,
        manual_cmp=manual_cmp,
    )
    usd_inr, fx_label = fetch_live_usd_inr()

    report_id = uuid.uuid4().hex[:12]
    os.makedirs(PDF_CACHE_DIR, exist_ok=True)
    cached_pdf_path = os.path.join(PDF_CACHE_DIR, f"{report_id}.pdf")
    shutil.copy2(pdf_file_path, cached_pdf_path)

    prompt = f"""
You are a Managing Director in Investment Banking (M&A Advisory) preparing PAGE 1 (Executive Deal Tear-Sheet) for {company_name} ({clean_ticker}).

STRICT BANKER & GROUNDING RULES:
1. UNIT CONSISTENCY: {unit_rule}
2. AUDITED BUYER FACTS (`core_facts`): Extract exact latest-FY consolidated Revenue, EBITDA, PAT, EPS, Total Gross Debt (include bank borrowings + lease liabilities + operational/gold debt), Cash & Liquid Investments, Diluted Shares, Shareholders Equity, Operating Cash Flow (`cfo`), and Capex (`capex`) directly from the PDF with exact page numbers.
3. ZERO LLM MATH: Do NOT calculate Enterprise Value, Offer EV, Accretion, IRR, Payback, or Walk-Away Price. Leave `deal_snapshot` numeric fields as '--' and `buyer_capacity_strip` empty — Python calculates every single deal number deterministically.
4. SECTOR-PLAYBOOK TARGET ARCHETYPE (`summary.target_blueprint`):
   - Propose a realistic, strategically grounded hypothetical target archetype (unless the user named a specific target in their mandate) clearly labeled with "Illustrative ..." so it is never confused with a real company.
   - Pick the exact `sector_bucket` matching {company_name}.
   - Provide realistic bolt-on sizing (`suggested_rev_pct_of_buyer`: typically 1.5%–4.5%), `suggested_target_ebitda_margin_pct`, `suggested_target_growth_pct`, `suggested_entry_ev_ebitda`, and `suggested_synergy_pct_of_target_rev` (4%–8%).
   - Set `is_cross_border=True` if the target operates outside {company_name}'s home country.
5. THREE-BULLET RATIONALE (`summary.three_bullet_rationale`):
   - Provide EXACTLY 3 bullets with pillars: `Strategic`, `Financial`, and `Risk`.
   - Every bullet MUST cite concrete filing numbers with `(p.xx)` where sourced from the PDF.
   - ZERO empty promotional adjectives (NEVER use "pristine", "robust", "exceptional", "world-class", or "demonstrated execution excellence").
6. CORPORATE STRUCTURE CLARITY: If {company_name} recently demerged a legacy business (e.g., Textiles/Real Estate), state that explicitly in `sector_and_industry`.
7. BRAND THEME (`summary.brand_suggestion`): Provide {company_name}'s official corporate primary, secondary, and accent hex colors.

--- LIVE MARKET SNAPSHOT & UNIFIED FX ({fx_label}: ₹{usd_inr:.2f}/$) ---
{live_text}

--- CLIENT / USER M&A MANDATE ---
{user_mandate if user_mandate else "Propose the highest-value, balance-sheet-appropriate strategic M&A transaction for this company."}
"""

    uploaded_pdf = _upload_pdf_and_wait(cached_pdf_path)
    try:
        payload: IBStep1Payload = generate_structured(
            contents=[prompt, uploaded_pdf],
            schema=IBStep1Payload,
            tier="heavy",
        )
    finally:
        _safe_delete_remote_file(uploaded_pdf)

    facts_dict: Dict[str, Any] = {
        "meta": {
            "company": company_name,
            "ticker": clean_ticker,
            "fy": payload.core_facts.fiscal_year,
            "currency": "INR_crore" if is_indian else "USD_million",
        },
        "income": payload.core_facts.income.model_dump(),
        "balance": payload.core_facts.balance.model_dump(),
        "cashflow": payload.core_facts.cashflow.model_dump(),
    }

    summary = payload.summary
    summary.report_id = report_id
    summary.company_name = company_name
    summary.ticker_symbol = clean_ticker
    summary.report_date = raw_data.get("as_of_date") or datetime.now().strftime("%d %b %Y")

    # Run deterministic Python IB Math Engine + Brand Palette
    summary, derived_ledger = compute_ib_summary_math(
        report=summary,
        facts=facts_dict,
        raw_data=raw_data,
        usd_inr=usd_inr,
        fx_label=fx_label,
    )

    save_run_context(
        {
            "report_type": "investment_banking",
            "company_name": company_name,
            "ticker_symbol": clean_ticker,
            "user_mandate": user_mandate,
            "pdf_path": cached_pdf_path,
            "live_text": live_text,
            "raw_data": raw_data,
            "usd_inr": usd_inr,
            "fx_label": fx_label,
            "facts": facts_dict,
            "derived": derived_ledger,
            "summary": summary.model_dump(),
            "in_depth": None,
        },
        report_id=report_id,
    )
    return summary


# =========================================================
# STEP 2: FULL 5-PAGE INSTITUTIONAL M&A DEAL MEMO
# =========================================================
def generate_ib_indepth(report_id: str, force_refresh: bool = False) -> IBInDepthReport:
    """
    Step 2 (IB): Loads cached Step 1 buyer ledger, deal math, and PDF by report_id,
    synthesizes the institutional 5-page M&A memo narrative + filing precedents + regulatory roadmap,
    and locks all tables strictly in Python.
    """
    ctx = load_run_context(report_id)
    if not ctx:
        raise ValueError(f"IB session '{report_id}' not found. Please run Page 1 first.")

    if ctx.get("in_depth") and not force_refresh:
        return IBInDepthReport.model_validate(ctx["in_depth"])

    company_name = ctx["company_name"]
    ticker_symbol = ctx["ticker_symbol"]
    pdf_path = ctx["pdf_path"]
    if not os.path.exists(pdf_path):
        raise FileNotFoundError("Cached PDF filing is no longer available. Please re-run Step 1.")

    facts = ctx["facts"]
    derived = ctx["derived"]
    live_text = ctx["live_text"]
    user_mandate = ctx.get("user_mandate", "")
    summary_obj = IBSummaryReport.model_validate(ctx["summary"])

    sym = derived["currency_symbol"]
    unit = derived["unit"]
    is_indian = sym == "₹"
    is_cross_border = summary_obj.target_blueprint.is_cross_border
    yrs = derived["selected_accretion"]["years"]

    frozen_deal_ledger = json.dumps(
        {
            "company": company_name,
            "ticker": ticker_symbol,
            "fx": f"{derived['fx_label']}: ₹{derived['usd_inr']:.2f}/$",
            "buyer_core": derived["buyer"],
            "target_archetype": summary_obj.target_blueprint.model_dump(),
            "python_target_financials": derived["target"],
            "python_deal_outputs": {
                "offer_ev": summary_obj.deal_snapshot.deal_ev_display,
                "funding_mix": derived["deal"]["funding_label"],
                "cash_used": derived["deal"]["cash_used"],
                "new_debt": derived["deal"]["new_debt"],
                "total_uses": derived["deal"]["total_uses"],
                "y1_eps_impact_pct": f"{yrs[0]['eps_pct']:+.2f}%",
                "y2_eps_impact_pct": f"{yrs[1]['eps_pct']:+.2f}%",
                "y3_eps_impact_pct": f"{yrs[2]['eps_pct']:+.2f}%",
                "irr_pct": f"{derived['deal']['irr_pct']:.1f}%",
                "npv": derived["deal"]["npv"],
                "payback_yrs": derived["deal"]["payback_yrs"],
                "walk_away_ev": summary_obj.deal_snapshot.walk_away_price_display,
                "recommendation": derived["deal"]["recommendation"],
            },
        },
        indent=2,
    )

    regulatory_guidance = (
        f"Buyer is an INDIAN company ({ticker_symbol}). "
        + (
            "Because this is an OUTBOUND CROSS-BORDER acquisition: "
            "(a) Use Overseas Direct Investment (ODI) under FEMA reported via RBI (NEVER call it 'FDI Clearance'), "
            "(b) Include target-country FDI / national-security screening (e.g., UK NSIA, Germany AWV, EU FDI Screening, or US CFIUS depending on geography), "
            "(c) List Competition Commission of India (CCI) strictly as CONDITIONAL ('Required only if India turnover/asset thresholds under Competition Act are met'), "
            "(d) Include Board / SEBI LODR Regulation 30 disclosure and foreign antitrust clearances as applicable."
            if is_cross_border
            else "For a DOMESTIC Indian transaction: "
            "(a) List Competition Commission of India (CCI) strictly as CONDITIONAL ('Required only if India turnover/asset thresholds under Competition Act are met'), "
            "(b) Include Board approval, SEBI LODR Reg. 30 disclosure, and NCLT/sector-specific approvals only where legally triggered."
        )
        if is_indian
        else "Include exact home-country and target-country antitrust (HSR / EC / CMA) and national-security / FDI screenings with conditional thresholds."
    )

    prompt = f"""
You are a Managing Director in M&A Advisory preparing the IN-DEPTH 5-PAGE INSTITUTIONAL DEAL MEMO for {company_name} ({ticker_symbol}).

STRICT BANKER & ZERO-HALLUCINATION RULES:
1. NEVER CONTRADICT THE FROZEN PYTHON DEAL LEDGER BELOW. Cite only numbers that match the ledger or audited PDF pages `(p.xx)`. Tag estimated deal numbers as `[Est.]`.
2. ZERO EMPTY ADJECTIVES: Never write "pristine", "robust", "exceptional", "world-class", or "demonstrated execution excellence". Write tight, factual banker prose.
3. PRECEDENT TRANSACTIONS (`precedent_transactions`):
   - Extract ONLY real acquisitions / business combinations disclosed inside the uploaded annual report's Business Combinations / M&A notes (with exact `source_ref` like `Note 34 (p.298)`).
   - NEVER invent external market comps or fake dates/multiples. If the PDF has no recent acquisitions, return an empty list `[]` and state that honestly in `precedent_note`.
4. ACCRETION & RETURNS COMMENTARY (`accretion_commentary`, `returns_commentary`):
   - Reference the exact Python numbers: Y1 ({yrs[0]['eps_pct']:+.2f}%), Y2 ({yrs[1]['eps_pct']:+.2f}%), Y3 ({yrs[2]['eps_pct']:+.2f}%), IRR ({derived['deal']['irr_pct']:.1f}%), Walk-Away ({summary_obj.deal_snapshot.walk_away_price_display}).
   - Explain why Year 1 is accretive or dilutive (foregone cash yield + amortization + integration costs vs. phased synergies).
5. SCORED ALTERNATIVES MATRIX (`alternatives_and_regulatory.alternatives_matrix`):
   - Include ALL 6 canonical rows:
     1) Bolt-on Acquisition ({summary_obj.target_blueprint.target_archetype_name})
     2) Larger Transformational M&A
     3) Raising Payout (Special Dividend / Buyback)
     4) Minority Investment / Strategic JV
     5) Organic Investment (Internal Build)
     6) Do Nothing (Status Quo)
   - Assign honest 0–100 integer scores for `value_score`, `feasibility_score`, and `speed_score`. Python computes weighted scores (`40% Value + 30% Feasibility + 30% Speed`) and selects the winning maneuver.
6. RISK MATRIX (`alternatives_and_regulatory.risk_matrix`):
   - 5 concrete deal risks (e.g., Client Concentration, Key-Talent Attrition, Delivery/Operational Integration, FX Volatility, Regulatory/Closing Delay) with Probability, Impact, and actionable Mitigation.
7. REGULATORY ROADMAP (`alternatives_and_regulatory.regulatory_roadmap`):
   - {regulatory_guidance}
   - Give every step a clear `indicative_timing` across `T+0` to `T+12M`.
8. DEAL TERMS, DILIGENCE & WALK-AWAY VERDICT (`deal_terms_and_verdict`):
   - `key_deal_terms`: 5 banker terms (Transaction Structure / Share Purchase, Earn-Out %, Management Retention Pool, Escrow & Indemnity Cap, Conditions Precedent).
   - `top_five_diligence_items`: Exactly 5 sharp commercial/financial/legal diligence priorities.
   - `recommendation_box`: Give 3 concrete, measurable `three_key_conditions` tied to diligence, earn-out protection, and the Python walk-away ceiling ({summary_obj.deal_snapshot.walk_away_price_display}).
   - `data_limits`: State honestly that the target profile is an illustrative archetype built from sector rules and note any filing data limits.

--- FROZEN PYTHON DEAL LEDGER (DO NOT CONTRADICT) ---
{frozen_deal_ledger}

--- LIVE MARKET CONTEXT ---
{live_text}

--- USER MANDATE ---
{user_mandate or "Objective boardroom M&A advisory analysis."}
"""

    uploaded_pdf = _upload_pdf_and_wait(pdf_path)
    try:
        narrative: IBStep2NarrativePayload = generate_structured(
            contents=[prompt, uploaded_pdf],
            schema=IBStep2NarrativePayload,
            tier="heavy",
        )
    finally:
        _safe_delete_remote_file(uploaded_pdf)

    indepth = IBInDepthReport(
        summary=summary_obj,
        target_and_valuation=TargetAndValuationSection(
            target_profile=TargetProfileCard(
                archetype_name=summary_obj.target_blueprint.target_archetype_name,
                geography=summary_obj.target_blueprint.geography,
                sector_playbook=summary_obj.target_blueprint.sector_bucket,
            ),
            football_field_commentary=narrative.football_field_commentary,
            precedent_transactions=narrative.precedent_transactions,
            precedent_note=narrative.precedent_note,
        ),
        deal_financials=DealFinancialsSection(
            accretion_commentary=narrative.accretion_commentary,
            returns_commentary=narrative.returns_commentary,
        ),
        alternatives_and_regulatory=narrative.alternatives_and_regulatory,
        deal_terms_and_verdict=narrative.deal_terms_and_verdict,
    )

    # Lock EVERY numerical table, weighted score, walk-away directive, and audit trail in Python
    indepth = compute_ib_indepth_math(
        indepth=indepth,
        facts=facts,
        derived=derived,
        user_mandate=user_mandate,
    )

    update_run_context(
        report_id,
        {
            "summary": indepth.summary.model_dump(),
            "in_depth": indepth.model_dump(),
        },
    )
    return indepth