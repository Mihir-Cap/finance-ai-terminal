from typing import List, Optional
from pydantic import BaseModel, Field


class BrandColorSuggestion(BaseModel):
    primary_hex: str = Field(
        default="#182940",
        description="Official primary corporate brand color hex code (e.g. #1B365D for Titan, #005A9C for Infosys)."
    )
    secondary_hex: str = Field(
        default="#2A7B76",
        description="Official secondary corporate color hex code."
    )
    accent_hex: str = Field(
        default="#B07D2B",
        description="Official accent corporate color hex code."
    )


class ResolvedBrandTheme(BaseModel):
    name: str = "Institutional Slate"
    primary: str = "#182940"
    secondary: str = "#2A7B76"
    accent: str = "#B07D2B"
    surface_tint: str = "#F2F5F8"
    secondary_tint: str = "#EFF7F6"
    border: str = "#CBD5E1"
    muted_gray: str = "#8D99AE"
    positive: str = "#157F5E"
    danger: str = "#B83227"
    chart_palette: List[str] = Field(
        default_factory=lambda: ["#182940", "#2A7B76", "#B07D2B", "#64748B", "#94A3B8"]
    )


class ReturnPeriod(BaseModel):
    period: str = Field(description="e.g. 1D, 1W, 1M, 3M, 6M, 1Y, 3Y, 5Y")
    value: str = Field(description="Formatted percentage return, e.g. +44.9% or -3.2%")


class ShareholdingRow(BaseModel):
    period: str = Field(description="Quarter or fiscal year label, e.g. FY26 or Sep 2026")
    promoters_pct: str = "--"
    fii_pct: str = "--"
    dii_pct: str = "--"
    government_pct: str = "--"
    public_pct: str = "--"


class StockSnapshot(BaseModel):
    as_of_date: str = ""
    exchange_code: str = ""
    currency_symbol: str = "₹"
    cmp: str = "--"
    high_low_52w: str = "--"
    market_cap: str = "--"
    enterprise_value: str = "--"
    shares_outstanding: str = "--"
    dividend_yield: str = "--"
    net_debt_or_cash: str = "--"
    pe_ttm: str = "--"
    ev_ebitda_ttm: str = "--"
    pb_ratio: str = "--"
    absolute_returns: List[ReturnPeriod] = Field(default_factory=list)
    latest_shareholding: Optional[ShareholdingRow] = None


class CompactFinancialRow(BaseModel):
    particular: str = Field(
        description="e.g. Net Revenue, % Growth YoY, EBITDA, EBITDA %, PAT, EPS, ROE %, EV/EBITDA"
    )
    values: List[str] = Field(description="Values aligned to the summary table period columns")


class SignatureScore(BaseModel):
    score: int = Field(default=0, description="Integer score from 0 to 100")
    verdict_tag: str = Field(default="Moderate", description="Strong | Solid | Mixed | Weak")
    rationale: str = ""


class AuditCheckRow(BaseModel):
    item: str = Field(description="What figure or claim to verify")
    where_to_look: str = Field(description="Exact filing statement and PDF page number, e.g. Balance Sheet (p.372)")


class ChatRequest(BaseModel):
    message: str
    context: Optional[str] = ""