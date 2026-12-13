from typing import List, Optional, Literal
from pydantic import BaseModel, Field
from app.schemas.common import BrandColorSuggestion, ResolvedBrandTheme


class DealSnapshotBox(BaseModel):
    transaction_title: str = Field(
        description="e.g. Acquisition of 100% of [Illustrative Target Archetype] or Minority Carve-Out"
    )
    buyer_name: str
    deal_ev_display: str = Field(default="--", description="Python computes: e.g. ₹12,000 Cr ($1.38B) Est.")
    ev_revenue_multiple: str = Field(default="--", description="Python computes: e.g. 3.0x Est.")
    ev_ebitda_multiple: str = Field(default="--", description="Python computes: e.g. 15.0x Est.")
    funding_mix_label: str = Field(default="100% Cash", description="Python computes based on buyer liquidity")
    accretion_y1_y2: str = Field(default="--", description="Python computes: e.g. Y1: +1.4% | Y2: +3.1% Est.")
    irr_and_payback: str = Field(default="--", description="Python computes: e.g. 16.8% IRR | 4.9 yrs Est.")
    walk_away_price_display: str = Field(default="--", description="Python computes max EV where IRR = 12% hurdle")
    recommendation: Literal[
        "PROCEED", "PROCEED WITH CONDITIONS", "DO NOT PROCEED"
    ] = "PROCEED WITH CONDITIONS"


class BuyerCapacityCard(BaseModel):
    label: str
    value: str
    subtext: str = ""


class BuyerCapitalStructure(BaseModel):
    market_cap_display: str = "--"
    gross_debt_display: str = "--"
    cash_display: str = "--"
    net_debt_or_cash_display: str = "--"
    enterprise_value_display: str = "--"
    ev_ebitda_ttm: str = "--"
    nd_ebitda: str = "--"
    fcf_annual_display: str = "--"
    fx_stamp: str = ""


class RationalePoint(BaseModel):
    pillar: Literal["Strategic", "Financial", "Risk"]
    headline: str
    detail: str = Field(description="Concise, number-backed bullet with no empty adjectives.")


class TargetBlueprintInputs(BaseModel):
    """LLM proposes strategic target framing & sector; Python computes all exact target financials."""
    target_archetype_name: str = Field(
        description="Descriptive illustrative target archetype (NOT a real company unless user named one), e.g. 'Illustrative European Cloud-Native AI & Data Engineering Specialist'"
    )
    sector_bucket: Literal[
        "IT Services",
        "Conglomerate",
        "Pharma",
        "Banks & Financials",
        "Consumer & Retail",
        "Industrial & Auto",
        "Energy & Infrastructure",
        "General",
    ] = "General"
    geography: str = Field(default="Europe / Domestic", description="Target operating geography")
    strategic_fit_summary: str = Field(description="1-2 factual sentences on why this target fits buyer gaps.")
    is_cross_border: bool = Field(default=False, description="True if target is outside buyer's home country")
    suggested_rev_pct_of_buyer: float = Field(
        default=2.5,
        description="Target revenue as % of buyer revenue (typically 1.5% to 5.0% for bolt-on)."
    )
    suggested_target_ebitda_margin_pct: float = Field(
        default=18.0,
        description="Realistic sector target EBITDA margin (%)."
    )
    suggested_target_growth_pct: float = Field(
        default=16.0,
        description="Expected annual target revenue growth (%)."
    )
    suggested_entry_ev_ebitda: float = Field(
        default=14.0,
        description="Entry EV/EBITDA multiple anchored to sector precedents."
    )
    suggested_synergy_pct_of_target_rev: float = Field(
        default=6.0,
        description="Run-rate annual EBITDA synergies (cost + revenue) as % of target revenue (typically 4-8%)."
    )
    selected_deal_type: Literal[
        "Bolt-on Acquisition",
        "Larger Transformational M&A",
        "Minority Investment / JV",
        "Subsidiary Carve-Out / IPO",
        "Capital Return (Buyback / Dividend)",
        "Organic Build",
    ] = "Bolt-on Acquisition"


class IBSummaryReport(BaseModel):
    report_id: str = ""
    report_tier: Literal["summary"] = "summary"
    company_name: str
    ticker_symbol: str
    sector_and_industry: str
    report_date: str = ""
    fx_rate_label: str = ""
    brand_suggestion: BrandColorSuggestion = Field(default_factory=BrandColorSuggestion)
    brand_theme: Optional[ResolvedBrandTheme] = None

    # Page 1 Core Sections (Strict Banker Executive Summary — ZERO Equity Scorecards)
    deal_snapshot: DealSnapshotBox
    buyer_capacity_strip: List[BuyerCapacityCard] = Field(
        default_factory=list,
        description="4 Python-computed cards: Net Cash/Debt, Cash Used % of Net Cash, Deal EV % of MCap, Years of FCF."
    )
    capital_structure: BuyerCapitalStructure = Field(default_factory=BuyerCapitalStructure)
    three_bullet_rationale: List[RationalePoint] = Field(
        default_factory=list,
        description="Exactly 3 bullets: Strategic, Financial, Risk — each backed by concrete numbers."
    )
    target_blueprint: TargetBlueprintInputs
    validator_warnings: List[str] = Field(default_factory=list)
    disclaimer_footer: str = (
        "Illustrative analysis for educational purposes. Target is hypothetical unless explicitly specified. "
        "Not SEBI-registered investment banking or financial advice."
    )