from typing import List, Optional
from pydantic import BaseModel, Field

# ==========================================
# 1. SHARED INSTITUTIONAL SCORECARDS
# ==========================================
class SignatureScores(BaseModel):
    earnings_quality_score: str = Field(description="Score 0-100 based on cash conversion, recurring rev, and one-offs")
    earnings_quality_rationale: str = Field(description="1-sentence explanation of the score")
    management_execution_score: str = Field(description="Score 0-100 based on promised vs delivered targets")
    management_execution_rationale: str = Field(description="1-sentence explanation of the score")
    governance_risk_premium: str = Field(description="Adjustment to fair value (e.g., -5%) based on ownership and capital allocation discipline")

# ==========================================
# 2. EQUITY RESEARCH SCHEMAS (Public Markets)
# ==========================================
class InvestmentVerdict(BaseModel):
    rating: str = Field(description="Buy, Hold, or Sell")
    current_market_price: str = Field(description="CMP (e.g., ₹XXX or $XXX)")
    target_price: str = Field(description="12-18 month price target")
    upside_downside: str = Field(description="Percentage upside/downside")
    investment_horizon: str = Field(description="e.g., 12-18 months")
    key_thesis: str = Field(description="3-line core thesis summary (Bull case, Bear case, and Key debate)")
    primary_risk: str = Field(description="Top 1-2 risks that could break the thesis")
    implied_growth_expectation: str = Field(description="Reverse DCF: What CAGR is the current P/E pricing in?")

class SegmentEconomics(BaseModel):
    segment_name: str = Field(description="Name of the business vertical")
    revenue_contribution: str = Field(description="Revenue amount and % of total")
    pbit_margin: str = Field(description="PBIT or EBITDA margin for this specific segment")
    profit_contribution: str = Field(description="How much this segment actually contributes to total profit (%)")

class UnitEconomics(BaseModel):
    kpi_name: str = Field(description="e.g., Tickets/day, Revenue/ticket, Capacity Headroom")
    current_value: str = Field(description="The latest recorded metric")
    analysis_insight: str = Field(description="Why this operating KPI matters financially")

class MoatScorecard(BaseModel):
    category: str = Field(description="e.g., Regulatory exclusivity, Network effect, Pricing power")
    score: str = Field(description="Score out of 5")
    evidence: str = Field(description="Brief evidence for the score")

class SOTPValuation(BaseModel):
    segment: str = Field(description="Business unit or asset (e.g., Internet Ticketing, Net Cash, iPay Option Value)")
    applied_multiple: str = Field(description="The specific multiple applied (e.g., 35x P/E, 15x EV/EBITDA)")
    implied_value: str = Field(description="Calculated value for this segment")

class ExpectationVsReality(BaseModel):
    metric: str = Field(description="e.g., Revenue, EBITDA Margin, Ticket Volume")
    expectation: str = Field(description="Market or Management expectation")
    actual: str = Field(description="The actual reported figure")
    surprise: str = Field(description="Positive (+), Negative (-), or Neutral")

class ScenarioAnalysis(BaseModel):
    scenario_name: str = Field(description="Bull, Base, or Bear")
    assumptions: str = Field(description="Key operating assumptions for this scenario")
    target_price: str = Field(description="Price target under this scenario")

class CatalystCalendar(BaseModel):
    timeframe: str = Field(description="e.g., 0-3 Months, 3-12 Months, 12-36 Months")
    catalyst_event: str = Field(description="The specific event (e.g., RBI licensing, Q2 earnings)")
    impact: str = Field(description="Expected impact on the stock")

class EquityResearchReport(BaseModel):
    company_name: str = Field(description="Official name of the company")
    ticker_symbol: Optional[str] = Field(description="Stock exchange ticker symbol")
    
    investment_verdict: InvestmentVerdict
    signature_scores: SignatureScores
    
    segment_economics: List[SegmentEconomics] = Field(description="Revenue AND PBIT margin breakdown per segment")
    unit_economics_kpis: List[UnitEconomics] = Field(description="Operating KPIs bridged to Financial KPIs")
    economic_moat: List[MoatScorecard] = Field(description="Decomposed economic moat scorecard")
    
    sotp_valuation: List[SOTPValuation] = Field(description="Sum-of-the-parts breakdown")
    expectation_vs_reality: List[ExpectationVsReality] = Field(description="Recent earnings surprises vs expectations")
    scenario_analysis: List[ScenarioAnalysis] = Field(description="Bull, Base, and Bear cases")
    
    catalyst_calendar: List[CatalystCalendar]
    policy_and_governance_risk: str = Field(description="Quantified risk regarding government policy, regulation, and capital allocation")


# ==========================================
# 3. INVESTMENT BANKING SCHEMAS (M&A / Deals)
# ==========================================
class StrategicAlternative(BaseModel):
    alternative_type: str = Field(description="e.g., Whole-Co Buyout, Minority Stake, Subsidiary JV, Carve-out")
    feasibility: str = Field(description="High, Medium, or Low")
    rationale: str = Field(description="Why this makes sense or is structurally blocked")

class HypotheticalTransaction(BaseModel):
    target_asset: str = Field(description="Transaction perimeter (e.g., 49% of Payment Subsidiary)")
    buyer_archetype: str = Field(description="Who is the logical buyer?")
    proposed_ownership: str = Field(description="Deal structure (e.g., 49% Strategic Stake)")
    strategic_rationale: str = Field(description="Why the buyer is doing this (e.g., access to ecosystem, cross-sell)")
    
class SourcesAndUses(BaseModel):
    uses_of_funds: List[str] = Field(description="Breakdown: Equity Purchase, Transaction Expenses, Capex")
    sources_of_funds: List[str] = Field(description="Breakdown: Buyer Cash, Debt, Seller Rollover")

class SynergyBridge(BaseModel):
    revenue_synergies: str = Field(description="e.g., Cross-selling into buyer's ecosystem")
    cost_synergies: str = Field(description="e.g., Tech stack consolidation, SG&A reduction")
    integration_costs: str = Field(description="Estimated friction/costs to integrate")

class DealReturns(BaseModel):
    accretion_dilution: str = Field(description="EPS pro forma vs EPS standalone")
    irr_and_payback: str = Field(description="Estimated IRR, MOIC, or Payback Period")

class RegulatoryExecutionMap(BaseModel):
    step: str = Field(description="e.g., CCI Approval, DIPAM, RBI Licensing")
    description: str = Field(description="What needs to happen at this step")

class CapitalAllocationAnalysis(BaseModel):
    excess_cash_strategy: str = Field(description="Evaluation of Dividends vs Buybacks vs Capex vs M&A")

class InvestmentBankingReport(BaseModel):
    company_name: str = Field(description="Official name of the company")
    ticker_symbol: Optional[str] = Field(description="Stock exchange ticker symbol")
    
    strategic_situation_overview: str = Field(description="Executive summary of the company's standalone strategic readiness")
    capital_structure_metrics: str = Field(description="Summary of EV, Net Debt, Cash, and Leverage")
    
    signature_scores: SignatureScores
    capital_allocation: CapitalAllocationAnalysis
    
    strategic_alternatives: List[StrategicAlternative] = Field(description="Matrix of all possible strategic maneuvers")
    hypothetical_transaction: HypotheticalTransaction
    sources_and_uses: SourcesAndUses
    synergy_analysis: SynergyBridge
    deal_returns: DealReturns
    
    regulatory_execution_map: List[RegulatoryExecutionMap] = Field(description="Step-by-step regulatory approvals needed")
    strategic_advisory_verdict: str = Field(description="Final boardroom recommendation on next steps")

# ==========================================
# 4. UTILITY SCHEMAS
# ==========================================
class ChatRequest(BaseModel):
    message: str
    context: Optional[str] = ""