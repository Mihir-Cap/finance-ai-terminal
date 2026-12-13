from typing import List, Optional, Literal
from pydantic import BaseModel, Field
from app.schemas.common import AuditCheckRow
from app.schemas.ib_summary import IBSummaryReport


# --- SECTION 2: TARGET PROFILE, VALUATION FOOTBALL FIELD & PRECEDENTS ---
class TargetProfileCard(BaseModel):
    archetype_name: str
    label_notice: str = "Illustrative target, not a real company"
    geography: str
    sector_playbook: str
    revenue_display: str = "--"
    ebitda_display: str = "--"
    ebitda_margin_pct: str = "--"
    revenue_growth_pct: str = "--"
    implied_ev_display: str = "--"
    ev_revenue: str = "--"
    ev_ebitda: str = "--"
    strategic_fit: str = ""


class IBValuationRangeBar(BaseModel):
    method: str = Field(description="e.g. Precedent Transactions, Trading Comps, Target DCF, Walk-Away Ceiling")
    low_val: float
    high_val: float
    mid_val: float


class PrecedentDealRow(BaseModel):
    date: str
    target: str
    acquirer: str
    ev_display: str
    ev_revenue: str = "--"
    ev_ebitda: str = "--"
    source_ref: str = Field(description="Exact PDF page citation from Business Combinations note, e.g. Note 34 (p.298)")


class TargetAndValuationSection(BaseModel):
    target_profile: TargetProfileCard
    football_field_bars: List[IBValuationRangeBar] = Field(default_factory=list)
    football_field_commentary: str = ""
    precedent_transactions: List[PrecedentDealRow] = Field(
        default_factory=list,
        description="ONLY real acquisitions disclosed in the uploaded annual report's Business Combinations/M&A notes with (p.xx) citations. Leave empty if none exist."
    )
    precedent_note: str = ""


# --- SECTION 3: SOURCES & USES, FINANCING ALTERNATIVES, ACCRETION BRIDGE & 7-YR IRR ---
class SourcesUsesLine(BaseModel):
    item: str
    amount_local: str
    amount_usd: str = ""
    pct_of_total: str = ""


class SourcesAndUsesTable(BaseModel):
    uses: List[SourcesUsesLine] = Field(default_factory=list)
    uses_total_local: str = "--"
    uses_total_usd: str = "--"
    sources: List[SourcesUsesLine] = Field(default_factory=list)
    sources_total_local: str = "--"
    sources_total_usd: str = "--"
    is_balanced: bool = True


class FinancingAlternativeRow(BaseModel):
    structure: Literal["100% Cash", "70% Cash / 30% Debt", "50% Cash / 50% Stock"]
    cash_used_display: str
    cash_remaining_display: str
    pro_forma_nd_ebitda: str
    y1_eps_impact_pct: str
    y2_eps_impact_pct: str
    banker_tradeoff: str


class AccretionBridgeRow(BaseModel):
    line_item: str
    year_1: str
    year_2: str
    year_3: str
    is_total: bool = False


class CashFlowYearRow(BaseModel):
    year_label: str = Field(description="Year 0, Year 1 ... Year 7")
    revenue: float = 0.0
    ebitda: float = 0.0
    synergies: float = 0.0
    unlevered_fcf: float = 0.0
    terminal_value: float = 0.0
    net_cash_flow: float = 0.0


class IBSensitivityRow(BaseModel):
    row_header: str
    values: List[str] = Field(default_factory=list)


class IBSensitivityGrid(BaseModel):
    title: str
    row_label: str
    col_label: str
    col_headers: List[str] = Field(default_factory=list)
    rows: List[IBSensitivityRow] = Field(default_factory=list)
    footnote: str = ""


class DealFinancialsSection(BaseModel):
    sources_and_uses: SourcesAndUsesTable = Field(default_factory=SourcesAndUsesTable)
    financing_alternatives: List[FinancingAlternativeRow] = Field(default_factory=list)
    accretion_bridge: List[AccretionBridgeRow] = Field(default_factory=list)
    accretion_commentary: str = ""
    cash_flow_schedule: List[CashFlowYearRow] = Field(default_factory=list)
    irr_pct_display: str = "--"
    npv_display: str = "--"
    payback_years_display: str = "--"
    hurdle_rate_pct: str = "12.0%"
    walk_away_ev_display: str = "--"
    walk_away_multiple_display: str = "--"
    irr_sensitivity_grid: Optional[IBSensitivityGrid] = None
    returns_commentary: str = ""


# --- SECTION 4: SCORED ALTERNATIVES MATRIX, RISK MATRIX & REGULATORY ROADMAP ---
class ScoredAlternativeRow(BaseModel):
    alternative: str
    value_created_display: str
    execution_time: str
    risk_level: Literal["Low", "Medium", "High"]
    value_score: int = Field(default=70, description="0-100 score")
    feasibility_score: int = Field(default=70, description="0-100 score")
    speed_score: int = Field(default=70, description="0-100 score")
    weighted_score: float = Field(default=0.0, description="Python computes: 40% Value + 30% Feasibility + 30% Speed (+20 mandate bonus)")
    is_selected: bool = False
    rationale: str = ""


class DealRiskRow(BaseModel):
    risk: str
    probability: Literal["Low", "Medium", "High"]
    impact: Literal["Low", "Medium", "High", "Very High"]
    mitigation: str


class RegulatoryStepRow(BaseModel):
    step: str
    authority: str
    trigger_or_condition: str
    indicative_timing: str = Field(description="e.g. T+0 to T+1M, T+2M to T+6M")


class AlternativesAndRegulatorySection(BaseModel):
    alternatives_matrix: List[ScoredAlternativeRow] = Field(default_factory=list)
    selection_explanation: str = ""
    risk_matrix: List[DealRiskRow] = Field(default_factory=list)
    regulatory_roadmap: List[RegulatoryStepRow] = Field(default_factory=list)
    regulatory_notes: str = ""


# --- SECTION 5: DEAL TERMS, DILIGENCE, WALK-AWAY VERDICT & AUDIT TRAIL ---
class DealTermItem(BaseModel):
    term: str = Field(description="e.g. Transaction Structure, Earn-Out, Management Retention Pool, Escrow & Indemnity, Conditions Precedent")
    proposed_clause: str


class RecommendationBox(BaseModel):
    verdict_badge: Literal["PROCEED", "PROCEED WITH CONDITIONS", "DO NOT PROCEED"] = "PROCEED WITH CONDITIONS"
    headline_directive: str = Field(
        default="",
        description="Explicit deal, offer price range, and Python-computed walk-away EV/multiple ceiling."
    )
    three_key_conditions: List[str] = Field(default_factory=list)


class DealTermsAndVerdictSection(BaseModel):
    key_deal_terms: List[DealTermItem] = Field(default_factory=list)
    top_five_diligence_items: List[str] = Field(default_factory=list)
    recommendation_box: RecommendationBox = Field(default_factory=RecommendationBox)
    how_to_check_my_work: List[AuditCheckRow] = Field(default_factory=list)
    data_limits: List[str] = Field(default_factory=list)
    model_version: str = "IB Deal Engine v2.0 (Deterministic Python Math)"


# --- MASTER STEP-2 IB CONTAINER ---
class IBInDepthReport(BaseModel):
    report_tier: Literal["in_depth"] = "in_depth"
    summary: IBSummaryReport
    target_and_valuation: TargetAndValuationSection
    deal_financials: DealFinancialsSection
    alternatives_and_regulatory: AlternativesAndRegulatorySection
    deal_terms_and_verdict: DealTermsAndVerdictSection