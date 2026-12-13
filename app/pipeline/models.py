from pydantic import BaseModel, Field
from typing import Optional, Literal, List

# ==========================================
# 1. THE ATOMIC FACT OBJECTS
# ==========================================
class Fact(BaseModel):
    v: Optional[float] = Field(default=None, description="Numeric value. Null if not found.")
    unit: str = Field(default="INR_crore", description="INR_crore | percent | count | x | text")
    page: Optional[int] = Field(default=None, description="PDF page number where found")
    quote: Optional[str] = Field(default=None, description="Exact short text copied from that page containing the number")
    period: str = Field(default="FY26", description="FY26, FY25, Q4FY26...")
    status: Literal["reported", "derived", "missing"] = "reported"

class TextFact(BaseModel):
    text: Optional[str] = None
    page: Optional[int] = None
    quote: Optional[str] = None

# ==========================================
# 2. SECTION SCHEMAS (For targeted extraction)
# ==========================================
class Income(BaseModel):
    revenue: Fact
    operating_profit: Fact  # <-- ADD THIS LINE
    ebitda: Fact
    depreciation: Fact
    finance_cost: Fact
    pbt: Fact
    pat: Fact
    cash_profit: Fact
    eps: Fact
    revenue_prev: Fact  # Prior year, for Actual vs PY
    ebitda_prev: Fact
    pat_prev: Fact

class Balance(BaseModel):
    gross_debt: Fact
    cash_and_investments: Fact
    net_worth: Fact
    total_assets: Fact
    shares_outstanding_cr: Fact = Field(default_factory=lambda: Fact(unit="count_crore"))

class Cashflow(BaseModel):
    cfo: Fact
    capex: Fact
    dividend_paid: Fact

class SegmentRow(BaseModel):
    name: str
    revenue: Fact
    ebitda: Fact
    pbit: Fact

class Segments(BaseModel):
    rows: List[SegmentRow]
    inter_segment_elimination: Fact

class KPI(BaseModel):
    name: str
    value: str
    page: Optional[int]
    quote: Optional[str]

class Governance(BaseModel):
    promoter_holding_pct: Fact
    promoter_pledge_pct: Fact
    related_party_total: Fact
    auditor_opinion: TextFact
    key_audit_matters: List[TextFact]
    contingent_liabilities: Fact

class Outlook(BaseModel):
    guidance_and_targets: List[TextFact] # capacity, commissioning dates, IPO plans, etc.
    risks_stated: List[TextFact]
    capex_plan: List[TextFact]

# ==========================================
# 3. THE MASTER FACTS SHEET
# ==========================================
class MasterFacts(BaseModel):
    income: Optional[Income] = None
    balance: Optional[Balance] = None
    cashflow: Optional[Cashflow] = None
    segments: Optional[Segments] = None
    kpis: Optional[List[KPI]] = None
    governance: Optional[Governance] = None
    outlook: Optional[Outlook] = None