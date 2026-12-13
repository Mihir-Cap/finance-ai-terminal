from pydantic import BaseModel, Field
from typing import List
from typing import List, Literal
# ==========================================
# 1. THE SINGLE SOURCE OF TRUTH (FACTS)
# ==========================================
class FactMetric(BaseModel):
    value: float = Field(description="Numerical value only")
    page: int = Field(description="Exact page number in the PDF")

class IncomeFacts(BaseModel):
    revenue: FactMetric
    ebitda: FactMetric
    pat: FactMetric
    cash_profit: FactMetric

class BalanceFacts(BaseModel):
    gross_debt: FactMetric
    cash: FactMetric
    equity: FactMetric
    shares_outstanding_cr: FactMetric

class CashflowFacts(BaseModel):
    cfo: FactMetric
    capex: FactMetric
    dividend: FactMetric

class SegmentFact(BaseModel):
    name: str
    revenue: FactMetric
    ebitda: FactMetric
    pbit: FactMetric

class KPIFact(BaseModel):
    name: str
    value: str
    page: int

class RiskFact(BaseModel):
    text: str
    page: int

class CompanyFacts(BaseModel):
    company: str
    ticker: str
    fy: str = Field(description="e.g. FY2025-26")
    currency: str = Field(description="e.g. INR crore, USD million")
    income: IncomeFacts
    balance: BalanceFacts
    cashflow: CashflowFacts
    segments: List[SegmentFact]
    kpis: List[KPIFact]
    promoter_pct: float
    risks_stated: List[RiskFact]
    related_party_remarks: str
    auditor_remarks: str
    contingent_liabilities: str

# ==========================================
# 2. SUB-MODULES FOR REPORTS
# ==========================================
class InvestmentVerdict(BaseModel):
    rating: str = Field(description="Leave blank, Python computes this")
    current_market_price: str = Field(description="Leave blank, Python fetches this")
    target_price: str = Field(description="Leave blank, Python computes this")
    upside_downside: str = Field(description="Leave blank, Python computes this")
    investment_horizon: str
    key_thesis: str
    primary_risk: str
    implied_growth_expectation: str

class SignatureScores(BaseModel):
    earnings_quality_score: int
    earnings_quality_rationale: str
    management_execution_score: int
    management_execution_rationale: str
    governance_risk_premium: str

class SegmentEconomics(BaseModel):
    segment_name: str
    revenue_contribution: str
    pbit_margin: str
    profit_contribution: str

class UnitEconomics(BaseModel):
    kpi_name: str
    current_value: str
    analysis_insight: str

class Moat(BaseModel):
    category: str
    score: str
    evidence: str

class SOTP(BaseModel):
    segment: str = Field(description="Exact segment name from FACTS, or 'Consolidated'")
    basis: Literal["ebitda", "pbit", "revenue", "pat"]
    applied_multiple: float = Field(description="Plain number, e.g. 7.5")
    rationale: str = ""
    implied_value: str = Field(default="", description="Leave empty. Python computes it.")

# FIX: Replaced Fabricated Expectations with Audited YoY Performance
class ActualVsPriorYear(BaseModel):
    metric: str = Field(description="e.g., Revenue, EBITDA, PAT, EPS, Net Debt/EBITDA")
    prior_year: str
    actual_current: str
    yoy_change_pct: str

class Scenario(BaseModel):
    scenario_name: str
    assumptions: str
    target_price: str = Field(default="0") # Python computes

class Catalyst(BaseModel):
    timeframe: str
    catalyst_event: str
    impact: str
    page_reference: int = Field(description="Exact page number from PDF where this catalyst timeline is stated")

# ==========================================
# 3. MAIN REPORT SCHEMAS
# ==========================================
class EquityResearchReport(BaseModel):
    company_name: str
    ticker_symbol: str
    investment_verdict: InvestmentVerdict
    signature_scores: SignatureScores
    segment_economics: List[SegmentEconomics]
    unit_economics_kpis: List[UnitEconomics]
    economic_moat: List[Moat]
    sotp_valuation: List[SOTP]
    actual_vs_prior_year: List[ActualVsPriorYear]  # Updated mapping
    scenario_analysis: List[Scenario]
    catalyst_calendar: List[Catalyst]
    policy_and_governance_risk: str

# --- Investment Banking Schema ---
class CapitalAllocation(BaseModel):
    excess_cash_strategy: str

class HypotheticalTransaction(BaseModel):
    target_asset: str
    buyer_archetype: str
    proposed_ownership: str
    strategic_rationale: str

class SourcesAndUses(BaseModel):
    uses_of_funds: List[str] = Field(description="Monetary values MUST be EXACT RAW NUMBERS")
    sources_of_funds: List[str] = Field(description="Monetary values MUST be EXACT RAW NUMBERS")

class SynergyAnalysis(BaseModel):
    revenue_synergies: str
    cost_synergies: str
    integration_costs: str

class DealReturns(BaseModel):
    accretion_dilution: str
    irr_and_payback: str

class StrategicAlternative(BaseModel):
    alternative_type: str
    feasibility: str
    rationale: str

class RegulatoryExecution(BaseModel):
    step: str
    description: str

class InvestmentBankingReport(BaseModel):
    company_name: str
    ticker_symbol: str
    strategic_situation_overview: str
    capital_structure_metrics: str
    capital_allocation: CapitalAllocation
    signature_scores: SignatureScores
    hypothetical_transaction: HypotheticalTransaction
    sources_and_uses: SourcesAndUses
    synergy_analysis: SynergyAnalysis
    deal_returns: DealReturns
    strategic_alternatives: List[StrategicAlternative]
    regulatory_execution_map: List[RegulatoryExecution]
    strategic_advisory_verdict: str

class ChatRequest(BaseModel):
    message: str
    context: str = ""