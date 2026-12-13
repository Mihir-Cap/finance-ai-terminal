from typing import List, Optional, Literal
from pydantic import BaseModel, Field
from app.schemas.common import (
    BrandColorSuggestion,
    ResolvedBrandTheme,
    StockSnapshot,
    CompactFinancialRow,
    SignatureScore,
)


class UpfrontVerdict(BaseModel):
    rating: Literal["BUY", "HOLD", "SELL", "N/A"] = "N/A"
    cmp: str = "--"
    base_target_price: str = "--"
    upside_downside_pct: str = "--"
    upside_label: Literal["UPSIDE", "DOWNSIDE", "N/A"] = "N/A"
    preferred_entry_price: str = Field(
        default="--",
        description="Buy-below price offering hurdle return; Python computes this."
    )
    prob_weighted_value: str = Field(
        default="--",
        description="25/50/25 Bull/Base/Bear weighted fair value; Python computes this."
    )
    investment_horizon: str = "12-18 Months"
    valuation_bridge_summary: str = Field(
        default="",
        description="Concise Python-computed SOTP/Valuation bridge."
    )


class CoreThesis(BaseModel):
    bull_case: str = Field(description="1 crisp sentence on primary upside driver.")
    bear_case: str = Field(description="1 crisp sentence on primary downside risk.")
    key_debate: str = Field(description="The single question deciding whether the stock re-rates or de-rates.")


class SOTPInputRow(BaseModel):
    segment: str = Field(description="Exact segment name from FACTS, or 'Consolidated'")
    basis: Literal["ebitda", "pbit", "revenue", "pat"]
    applied_multiple: float = Field(description="Plain numeric multiple anchored to sector comps, e.g. 25.0")
    rationale: str = ""
    implied_value: str = Field(default="", description="Leave empty. Python computes this.")


class EquitySummaryReport(BaseModel):
    # Metadata & Theme (populated/verified by Python)
    report_id: str = Field(default="", description="Cache key linking Step 1 to Step 2 In-Depth generation.")
    report_tier: Literal["summary"] = "summary"
    company_name: str
    ticker_symbol: str
    sector_and_industry: str
    report_date: str = ""
    brand_suggestion: BrandColorSuggestion = Field(default_factory=BrandColorSuggestion)
    brand_theme: Optional[ResolvedBrandTheme] = None

    # Top Decision Strip
    verdict: UpfrontVerdict

    # Left Column (Executive Brief)
    about_company: str = Field(
        description="1 crisp editorial paragraph: origin, flagship brands/segments, and core differentiation."
    )
    core_thesis: CoreThesis
    key_highlights: List[str] = Field(
        description="5 to 6 concise, strictly data-backed bullet points with (p.xx) page citations."
    )

    # Valuation Inputs (LLM proposes grounded multiples/growth; Python calculates Target, Scenarios & Buy-Below)
    sotp_inputs: List[SOTPInputRow] = Field(
        default_factory=list,
        description="Operating segments ONLY (never Net Cash/Net Debt). Use 'Consolidated' if no segment profit exists."
    )
    projected_eps_growth_pct: float = Field(
        default=15.0,
        description="Realistic annual normalized EBITDA/EPS growth assumption (%) grounded in filing & guidance."
    )
    forward_ebitda_1y: Optional[float] = Field(
        default=None,
        description="1-year forward (FY27E) consolidated EBITDA in target currency unit (e.g. INR Cr or USD M), matching compact financial table."
    )
    forward_eps_2y: Optional[float] = Field(
        default=None,
        description="2-year forward (FY28E) normalized EPS (excluding one-offs/demerger charges), matching compact financial table."
    )
    forward_ev_ebitda_multiple: float = Field(
        default=18.0,
        description="Justified 1-year forward EV/EBITDA peer multiple for consolidated cross-check."
    )
    forward_pe_multiple: float = Field(
        default=25.0,
        description="Justified 2-year forward P/E multiple anchored to sector peers and earnings growth."
    )

    # Right Sidebar (Verified/enriched by Python)
    stock_snapshot: StockSnapshot = Field(default_factory=StockSnapshot)
    compact_financial_periods: List[str] = Field(
        default_factory=list,
        description="Column headers for compact financial table, e.g. ['FY25', 'FY26', 'FY27E', 'FY28E']"
    )
    compact_financial_rows: List[CompactFinancialRow] = Field(default_factory=list)

    # Bottom Signature Scores
    earnings_quality_score: SignatureScore
    management_execution_score: SignatureScore
    governance_risk_premium: str = Field(
        default="0%",
        description="Governance/capital-allocation discount or premium, e.g. '0% (Clean Tata/Institutional Governance)' or '-5% (PSU Policy Risk)'"
    )
    disclaimer_footer: str = (
        "For educational and analytical purposes only. Not SEBI-registered investment advice. "
        "Verify key figures against audited filings before making capital allocation decisions."
    )