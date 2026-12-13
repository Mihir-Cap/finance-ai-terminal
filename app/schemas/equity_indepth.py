from typing import List, Optional, Literal
from pydantic import BaseModel, Field
from app.schemas.common import ShareholdingRow, AuditCheckRow
from app.schemas.equity_summary import EquitySummaryReport, SOTPInputRow


# --- SECTION 2: Business Model, Segment Mix & Unit Economics ---
class SegmentEconomicsRow(BaseModel):
    segment: str
    revenue: str
    revenue_share_pct: str
    segment_profit: str = Field(description="PBIT or EBITDA")
    margin_pct: str
    profit_contribution_pct: str = Field(description="Share of total operating profit to contrast with revenue share")
    revenue_numeric: Optional[float] = Field(default=None, description="Raw numeric revenue for bar chart")


class ProductBrandRow(BaseModel):
    business_line: str
    what_it_sells: str
    key_brands_or_offerings: str


class UnitEconomicsRow(BaseModel):
    metric: str = Field(description="e.g. Store Count, Avg Ticket Size, Utilization, ARPU, Volume")
    current_value: str
    prior_value: str = "--"
    trend_or_implication: str
    page_ref: str = ""


class BusinessOverviewSection(BaseModel):
    business_description: str
    company_snapshot_bullets: List[str] = Field(
        description="Ownership, scale, sourcing/moat mechanics, international footprint."
    )
    segment_table: List[SegmentEconomicsRow] = Field(default_factory=list)
    segment_mix_takeaway: str
    products_and_brands: List[ProductBrandRow] = Field(default_factory=list)
    key_revenue_drivers: List[str] = Field(default_factory=list)
    unit_economics: List[UnitEconomicsRow] = Field(default_factory=list)


# --- SECTION 3: Cost Structure, Momentum & Capital Allocation ---
class ExpenseDriverRow(BaseModel):
    cost_line: str
    prior_year_val: str
    current_year_val: str
    pct_of_revenue: str
    key_driver: str


class CostAndCapitalSection(BaseModel):
    expense_table: List[ExpenseDriverRow] = Field(default_factory=list)
    cogs_sensitivity_callout: str = Field(
        default="",
        description="Impact of a 100 bps (1%) shift in COGS/raw-material ratio on EBITDA; Python computes when data exists."
    )
    leadership_and_strategy_bullets: List[str] = Field(default_factory=list)
    recent_operating_momentum: List[str] = Field(default_factory=list)
    capital_allocation_bullets: List[str] = Field(description="M&A, Capex, Dividends, Debt/Fundraising")


# --- SECTION 4: Industry, Macro Transmission & Competition ---
class MacroTransmissionRow(BaseModel):
    indicator: str = Field(description="e.g. Domestic GDP, Inflation, Policy Rate, FX, Key Commodity/Duty")
    latest_data: str
    company_read_through: str = Field(description="Direct impact on revenue, margin, or valuation multiple")


class CompetitorPositionRow(BaseModel):
    player: str
    positioning_and_edge: str


class IndustryAndMacroSection(BaseModel):
    industry_overview: str
    tam_chart_labels: List[str] = Field(default_factory=list)
    tam_chart_values: List[float] = Field(default_factory=list)
    tam_chart_unit: str = ""
    macro_transmission_table: List[MacroTransmissionRow] = Field(default_factory=list)
    competitive_positioning: List[CompetitorPositionRow] = Field(default_factory=list)
    analyst_competition_view: str


# --- SECTION 5: SWOT, Porter's Five Forces & Unified Moat Scorecard ---
class SWOTMatrix(BaseModel):
    strengths: List[str]
    weaknesses: List[str]
    opportunities: List[str]
    threats: List[str]


class PorterForceRow(BaseModel):
    force: Literal[
        "Competitive Rivalry",
        "Threat of New Entrants",
        "Buyer Power",
        "Supplier Power",
        "Threat of Substitutes",
    ]
    pressure: Literal["Low", "Low-Medium", "Medium", "Medium-High", "High"]
    why_for_company: str


class MoatFactorRow(BaseModel):
    moat_source: str = Field(
        description="e.g. Brand & Trust, Scale & Reach, Sourcing, Switching Costs, Pricing Power, Capital Efficiency"
    )
    score_out_of_5: float = Field(description="Score from 1.0 to 5.0")
    strength_tag: Literal["Strong", "Moderate", "Weak"]
    evidence: str


class StrategicMoatSection(BaseModel):
    swot: SWOTMatrix
    porters_five_forces: List[PorterForceRow] = Field(default_factory=list)
    porters_overall_read: str
    moat_scorecard: List[MoatFactorRow] = Field(default_factory=list)
    moat_limits_takeaway: str = Field(
        description="Distinguish what the moat protects (share vs. margin) and whether price already reflects it."
    )


# --- SECTION 6: Quarterly Results, One-Offs Bridge & Actual vs Prior Year ---
class QuarterlyResultRow(BaseModel):
    period: str
    revenue: str
    ebitda: str = "n/a"
    ebitda_margin_pct: str = "n/a"
    pbt: str = "n/a"
    pat: str
    net_margin_pct: str = "n/a"


class OneOffItemRow(BaseModel):
    item: str
    period: str
    pre_tax_amount: str
    impact_direction: Literal["Inflates Profit", "Depresses Profit"]


class ActualVsPriorYearRow(BaseModel):
    metric: str = Field(description="Revenue, EBITDA, PAT, EPS, Net Debt/EBITDA")
    prior_year: str
    actual_current: str
    yoy_change_pct: str


class QuarterlyAndYoYSection(BaseModel):
    quarterly_results: List[QuarterlyResultRow] = Field(default_factory=list)
    one_offs_bridge: List[OneOffItemRow] = Field(default_factory=list)
    underlying_profit_read: str = Field(description="Reported vs. normalized recurring profit commentary.")
    actual_vs_prior_year: List[ActualVsPriorYearRow] = Field(
        description="MANDATORY 5 rows: Revenue, EBITDA, PAT, EPS, Net Debt/EBITDA."
    )


# --- SECTION 7: Multi-Year Financial Model & Charts ---
class AnnualFinancialYear(BaseModel):
    period: str = Field(description="e.g. FY22, FY23, FY24, FY25, FY26, FY27E, FY28E")
    is_estimate: bool = False
    revenue: Optional[float] = None
    revenue_growth_pct: Optional[float] = None
    ebitda: Optional[float] = None
    ebitda_margin_pct: Optional[float] = None
    depreciation: Optional[float] = None
    ebit: Optional[float] = None
    interest: Optional[float] = None
    other_income: Optional[float] = None
    pbt: Optional[float] = None
    tax: Optional[float] = None
    pat: Optional[float] = None
    net_margin_pct: Optional[float] = None
    eps: Optional[float] = None


class FinancialPerformanceSection(BaseModel):
    currency_unit: str = "INR Cr"
    annual_model: List[AnnualFinancialYear] = Field(default_factory=list)
    key_observations: List[str] = Field(default_factory=list)
    analyst_financial_read: str


# --- SECTION 8: DuPont ROE, True Debt Stack & Cash Flow Quality ---
class DuPontYearRow(BaseModel):
    period: str
    net_margin_pct: Optional[float] = None
    asset_turnover_x: Optional[float] = None
    equity_multiplier_x: Optional[float] = None
    roe_pct: Optional[float] = None
    roa_pct: Optional[float] = None


class DebtStackRow(BaseModel):
    component: str = Field(
        description="e.g. Bank Borrowings, Operational/Gold Debt, Lease Liabilities, Total Debt, Equity, Inventory"
    )
    prior_year_val: Optional[float] = None
    current_year_val: Optional[float] = None
    yoy_change: str = "--"


class CashConversionYear(BaseModel):
    period: str
    ebitda: Optional[float] = None
    cfo: Optional[float] = None


class ReturnsAndBalanceSheetSection(BaseModel):
    dupont_table: List[DuPontYearRow] = Field(default_factory=list)
    dupont_interpretation: str
    debt_stack_table: List[DebtStackRow] = Field(default_factory=list)
    debt_and_working_capital_note: str
    cash_conversion_series: List[CashConversionYear] = Field(default_factory=list)
    cash_flow_takeaway: str


# --- SECTION 9: Ratio Analysis & 6-Factor Earnings Quality ---
class RatioHistoryRow(BaseModel):
    ratio_name: str
    values: List[str] = Field(description="Aligned to ratio_periods")


class EarningsQualityFactor(BaseModel):
    check_name: Literal[
        "Revenue Quality",
        "Profit Quality",
        "Cash Conversion",
        "Receivables",
        "Leverage",
        "Interest Burden",
    ]
    finding: str
    verdict: Literal["Strong", "Acceptable", "Mixed", "Weak"]


class RatiosAndQualitySection(BaseModel):
    ratio_periods: List[str] = Field(default_factory=list)
    ratio_table: List[RatioHistoryRow] = Field(default_factory=list)
    ratio_takeaways: List[str] = Field(default_factory=list)
    earnings_quality_factors: List[EarningsQualityFactor] = Field(default_factory=list)
    earnings_quality_bottom_line: str


# --- SECTION 10: Management, Governance & Shareholding Flows ---
class LeadershipMember(BaseModel):
    name: str
    role: str
    tenure_and_background: str


class GovernanceCheckRow(BaseModel):
    check: str = Field(
        description="Promoter Holding, Pledged Shares, MD Pay Ratio, KMP Pay, Board Attendance, Leadership Turnover, Auditor"
    )
    finding: str
    read: Literal["Clean", "Stable", "Good", "In Range", "Watch", "High", "Flag"]


class PricePoint(BaseModel):
    date_label: str
    price: float


class GovernanceAndOwnershipSection(BaseModel):
    leadership_roster: List[LeadershipMember] = Field(default_factory=list)
    governance_checks: List[GovernanceCheckRow] = Field(default_factory=list)
    governance_view: str
    governance_risk_premium_note: str
    price_history_points: List[PricePoint] = Field(default_factory=list)
    price_performance_commentary: str
    shareholding_history: List[ShareholdingRow] = Field(default_factory=list)
    shareholding_flow_read: List[str] = Field(default_factory=list)


# --- SECTION 11: Valuation Triangulation (Python-Computed) ---
class CurrentMultipleRow(BaseModel):
    measure: str
    value: str
    what_it_means: str


class ValuationScenarioRow(BaseModel):
    scenario: Literal["Bear", "Base", "Bull"]
    probability_pct: int
    what_has_to_happen: str
    forward_eps: float
    target_multiple: float
    implied_price: float = 0.0
    vs_cmp_pct: str = "--"


class SensitivityGridRow(BaseModel):
    row_header: str
    values: List[str] = Field(default_factory=list)


class SensitivityGrid(BaseModel):
    title: str
    row_label: str
    col_label: str
    col_headers: List[str] = Field(default_factory=list)
    rows: List[SensitivityGridRow] = Field(default_factory=list)
    footnote: str = ""


class PeerCompRow(BaseModel):
    company: str
    price: str = "--"
    market_cap: str = "--"
    pe: str = "--"
    ebitda_margin: str = "--"
    roce: str = "--"
    roe: str = "--"
    debt_equity: str = "--"


class BrokerTargetRow(BaseModel):
    date: str
    house: str
    rating: str
    target_price: str


class FootballFieldBar(BaseModel):
    method: str
    value: float


class ValuationSection(BaseModel):
    methodology_rationale: str
    current_multiples: List[CurrentMultipleRow] = Field(default_factory=list)
    sotp_table: List[SOTPInputRow] = Field(default_factory=list)
    sotp_bridge_text: str = ""
    scenarios: List[ValuationScenarioRow] = Field(default_factory=list)
    probability_weighted_price: float = 0.0
    multiple_eps_sensitivity: Optional[SensitivityGrid] = None
    reverse_dcf_grid: Optional[SensitivityGrid] = None
    reverse_dcf_interpretation: str = ""
    peer_comparison: List[PeerCompRow] = Field(default_factory=list)
    peer_comparison_note: str = ""
    broker_targets: List[BrokerTargetRow] = Field(default_factory=list)
    football_field_bars: List[FootballFieldBar] = Field(default_factory=list)


# --- SECTION 12: Risks, Catalysts, Triggers & Audit Trail ---
class RiskItemRow(BaseModel):
    risk: str
    what_could_happen: str
    impact: Literal["Low", "Medium", "High", "Very High"]
    likelihood: Literal["Low", "Medium", "High"]


class CatalystCalendarRow(BaseModel):
    timeframe: Literal["0-3 Months", "3-12 Months", "12-36 Months"]
    catalyst_event: str
    page_reference: str = "Filing"
    expected_impact: str


class WatchTriggerRow(BaseModel):
    trigger: str
    what_to_see: str
    action_change: str


class RisksAndAuditSection(BaseModel):
    downside_risks: List[RiskItemRow] = Field(default_factory=list)
    upside_risks: List[RiskItemRow] = Field(default_factory=list)
    policy_and_regulatory_deep_dive: str
    catalyst_calendar: List[CatalystCalendarRow] = Field(default_factory=list)
    triggers_to_watch: List[WatchTriggerRow] = Field(default_factory=list)
    asymmetry_summary: str
    final_conclusion: str
    epistemic_transparency_note: str = (
        "Numbers tied to audited filings are extracted from the uploaded annual report and verified in Python. "
        "Forward multiples, scenarios, and target prices represent analytical judgement, not certainty. "
        "This AI terminal has no SEBI registration; use this report to sharpen due diligence rather than replace it."
    )
    how_to_check_my_work: List[AuditCheckRow] = Field(default_factory=list)
    data_limits: List[str] = Field(default_factory=list)


# --- MASTER STEP-2 CONTAINER ---
class EquityInDepthReport(BaseModel):
    report_tier: Literal["in_depth"] = "in_depth"
    summary: EquitySummaryReport
    business_overview: BusinessOverviewSection
    cost_and_capital: CostAndCapitalSection
    industry_and_macro: IndustryAndMacroSection
    strategic_moat: StrategicMoatSection
    quarterly_and_yoy: QuarterlyAndYoYSection
    financial_performance: FinancialPerformanceSection
    returns_and_balance_sheet: ReturnsAndBalanceSheetSection
    ratios_and_quality: RatiosAndQualitySection
    governance_and_ownership: GovernanceAndOwnershipSection
    valuation: ValuationSection
    risks_and_audit: RisksAndAuditSection