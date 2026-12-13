import re
from typing import Any, Dict, List, Optional, Tuple
from app.schemas.common import AuditCheckRow, ResolvedBrandTheme
from app.schemas.equity_summary import EquitySummaryReport
from app.schemas.equity_indepth import (
    EquityInDepthReport,
    ValuationScenarioRow,
    SensitivityGrid,
    SensitivityGridRow,
    FootballFieldBar,
)
from app.services.brand_theme import resolve_company_theme


# =========================================================
# 1. SAFE EXTRACTION & FORMATTING HELPERS
# =========================================================
def safe_div(num: Optional[float], den: Optional[float], default: float = 0.0) -> float:
    if num is None or den is None or den == 0:
        return default
    return num / den


def extract_fact_val(node: Any, default: float = 0.0) -> float:
    """Reads either a {v, page, status} fact dict or a plain number."""
    if isinstance(node, dict):
        val = node.get("v")
        if val is None:
            return default
        try:
            return float(val)
        except (TypeError, ValueError):
            return default
    if isinstance(node, (int, float)):
        return float(node)
    if isinstance(node, str):
        cleaned = re.sub(r"[^0-9.\-]", "", node)
        try:
            return float(cleaned) if cleaned else default
        except ValueError:
            return default
    return default


def extract_fact_page(node: Any) -> Optional[int]:
    if isinstance(node, dict) and node.get("page"):
        try:
            return int(node["page"])
        except (TypeError, ValueError):
            return None
    return None


def detect_currency(ticker: str, facts: Dict[str, Any]) -> Tuple[str, str]:
    """Returns (symbol, unit_label), e.g. ('₹', 'Cr') or ('$', 'M')."""
    t = (ticker or "").upper()
    meta_curr = str(facts.get("meta", {}).get("currency", "")).upper()
    if t.endswith(".NS") or t.endswith(".BO") or "INR" in meta_curr:
        return "₹", "Cr"
    return "$", "M"


def fmt_money(val: float, sym: str = "₹", decimals: int = 0) -> str:
    if decimals == 0:
        return f"{sym}{val:,.0f}"
    return f"{sym}{val:,.{decimals}f}"


def _extract_core_numbers(facts: Dict[str, Any], raw_data: Dict[str, Any]) -> Dict[str, float]:
    """Unifies filing facts (primary) with live market metrics (CMP/price)."""
    income = facts.get("income", {})
    balance = facts.get("balance", {})

    revenue = extract_fact_val(income.get("revenue") or income.get("net_revenue"), 0.0)
    ebitda = extract_fact_val(income.get("ebitda"), 0.0)
    ebit = extract_fact_val(income.get("ebit") or income.get("pbit"), 0.0)
    pat = extract_fact_val(income.get("pat") or income.get("net_profit"), 0.0)
    eps_filing = extract_fact_val(income.get("eps"), 0.0)

    gross_debt = extract_fact_val(balance.get("gross_debt") or balance.get("total_debt"), 0.0)
    cash = extract_fact_val(balance.get("cash_and_investments") or balance.get("cash"), 0.0)
    shares_cr = extract_fact_val(balance.get("shares_outstanding_cr") or balance.get("shares"), 0.0)
    equity_book = extract_fact_val(balance.get("equity") or balance.get("net_worth"), 0.0)

    cmp_val = float(raw_data.get("cmp") or raw_data.get("price") or 0.0)

    if shares_cr <= 0 and raw_data.get("shares_cr"):
        shares_cr = float(raw_data["shares_cr"])
    elif shares_cr <= 0 and cmp_val > 0 and raw_data.get("market_cap_cr"):
        shares_cr = safe_div(float(raw_data["market_cap_cr"]), cmp_val, 0.0)

    net_debt = gross_debt - cash
    eps = eps_filing if eps_filing > 0 else safe_div(pat, shares_cr, 0.0)
    mcap = cmp_val * shares_cr if (cmp_val > 0 and shares_cr > 0) else float(raw_data.get("market_cap_cr") or 0.0)
    ev = (mcap + net_debt) if mcap > 0 else 0.0

    # Consolidated EBITDA-to-EBIT uplift factor (capped safely for PBIT -> EBITDA conversion)
    ebitda_to_ebit = 1.0
    if ebitda > 0 and ebit > 0 and ebitda >= ebit:
        ebitda_to_ebit = min(2.2, max(1.0, ebitda / ebit))

    return {
        "revenue": revenue,
        "ebitda": ebitda,
        "ebit": ebit,
        "ebitda_to_ebit": ebitda_to_ebit,
        "pat": pat,
        "eps": eps,
        "gross_debt": gross_debt,
        "cash": cash,
        "net_debt": net_debt,
        "shares_cr": shares_cr,
        "equity_book": equity_book,
        "cmp": cmp_val,
        "mcap": mcap,
        "ev": ev,
    }


def _find_segment_metric(facts: Dict[str, Any], seg_name: str, basis: str) -> Tuple[float, str]:
    """
    Finds segment metric from facts.json. Returns (value, actual_basis_found).
    If 'ebitda' is requested on a segment that only reports 'pbit', returns (pbit_val, 'pbit_fallback').
    """
    if seg_name.strip().lower() == "consolidated":
        inc = facts.get("income", {})
        lookup = {
            "ebitda": inc.get("ebitda"),
            "pbit": inc.get("ebit") or inc.get("pbit") or inc.get("ebitda"),
            "revenue": inc.get("revenue") or inc.get("net_revenue"),
            "pat": inc.get("pat") or inc.get("net_profit"),
        }
        return extract_fact_val(lookup.get(basis), 0.0), basis

    segments = facts.get("segments", [])
    if isinstance(segments, dict):
        segments = segments.get("rows", [])

    target_lower = seg_name.strip().lower()
    for seg in segments:
        name = str(seg.get("name") or seg.get("segment") or "").strip().lower()
        if name == target_lower or target_lower in name or name in target_lower:
            val = extract_fact_val(seg.get(basis), 0.0)
            if val > 0:
                return val, basis
            if basis == "ebitda":
                pbit_val = extract_fact_val(seg.get("pbit") or seg.get("ebit") or seg.get("profit"), 0.0)
                if pbit_val > 0:
                    return pbit_val, "pbit_fallback"
            if basis == "pbit":
                alt = extract_fact_val(seg.get("ebit") or seg.get("profit"), 0.0)
                if alt > 0:
                    return alt, "pbit"
    return 0.0, basis


# =========================================================
# 2. EARNINGS-BASED REVERSE DCF & SENSITIVITY CALCULATORS
# =========================================================
def compute_earnings_dcf_price(
    eps_y1: float,
    eps_y2: float,
    eps_growth_long: float,
    exit_pe: float,
    cost_of_equity: float = 0.125,
    payout_ratio: float = 0.20,
    horizon_years: int = 9,
) -> float:
    """
    Anchored to normalized Y1 & Y2 forward EPS (like institutional equity models),
    then compounds Y3..Y9 at eps_growth_long and exits at exit_pe in Year 9.
    """
    if eps_y2 <= 0:
        return 0.0
    if eps_y1 <= 0:
        eps_y1 = eps_y2 / (1.0 + max(0.05, eps_growth_long))

    pv_divs = 0.0
    eps = eps_y1
    for yr in range(1, horizon_years + 1):
        if yr == 1:
            eps = eps_y1
        elif yr == 2:
            eps = eps_y2
        else:
            eps = eps * (1.0 + eps_growth_long)
        pv_divs += (eps * payout_ratio) / ((1.0 + cost_of_equity) ** yr)

    terminal_val = eps * exit_pe
    pv_terminal = terminal_val / ((1.0 + cost_of_equity) ** horizon_years)
    return round(pv_divs + pv_terminal, 2)


def solve_implied_cagr(
    cmp_val: float,
    eps_y1: float,
    eps_y2: float,
    exit_pe: float,
    cost_of_equity: float = 0.125,
    payout_ratio: float = 0.20,
    horizon_years: int = 9,
) -> Optional[float]:
    """Binary search for the Year 3-9 annual EPS CAGR required to justify today's CMP."""
    if cmp_val <= 0 or eps_y2 <= 0:
        return None
    low, high = -0.10, 0.55
    for _ in range(40):
        mid = (low + high) / 2.0
        val = compute_earnings_dcf_price(
            eps_y1, eps_y2, mid, exit_pe, cost_of_equity, payout_ratio, horizon_years
        )
        if val < cmp_val:
            low = mid
        else:
            high = mid
    return round(((low + high) / 2.0) * 100.0, 1)


def build_multiple_eps_grid(base_eps_2y: float, base_mult: float, sym: str) -> SensitivityGrid:
    """Builds a 4x5 Forward P/E Multiple vs. 2Y Forward EPS sensitivity matrix."""
    mult_factors = [0.75, 0.90, 1.00, 1.12]
    eps_factors = [0.88, 0.94, 1.00, 1.06, 1.12]

    mults = [round(max(5.0, base_mult * f), 1) for f in mult_factors]
    eps_cols = [round(base_eps_2y * f, 1) for f in eps_factors]

    rows: List[SensitivityGridRow] = []
    for m in mults:
        vals = [fmt_money(m * e, sym, 0) for e in eps_cols]
        rows.append(SensitivityGridRow(row_header=f"{m:.1f}x", values=vals))

    return SensitivityGrid(
        title="Sensitivity: 12-Month Target Price by Forward P/E & 2Y Normalized EPS",
        row_label="Forward P/E Multiple",
        col_label="2Y Normalized EPS",
        col_headers=[f"{sym}{e:,.1f}" for e in eps_cols],
        rows=rows,
        footnote=f"Python sensitivity matrix: Target = Forward P/E × 2Y Forward EPS (Base: {base_mult:.1f}x × {sym}{base_eps_2y:,.1f}).",
    )


def build_reverse_dcf_grid(
    eps_y1: float,
    eps_y2: float,
    base_mult: float,
    cmp_val: float,
    sym: str,
    cost_of_equity: float = 0.125,
) -> Tuple[SensitivityGrid, str]:
    """Builds a 3x5 Earnings-DCF cross-check grid + Implied CAGR warning text."""
    mid_exit = round(min(30.0, max(18.0, base_mult * 0.65)), 0)
    exit_multiples = [max(12.0, mid_exit - 5.0), mid_exit, mid_exit + 5.0]
    growth_rates = [0.10, 0.12, 0.15, 0.18, 0.20]

    rows: List[SensitivityGridRow] = []
    for ex_pe in exit_multiples:
        vals = []
        for g in growth_rates:
            px = compute_earnings_dcf_price(
                eps_y1=eps_y1,
                eps_y2=eps_y2,
                eps_growth_long=g,
                exit_pe=ex_pe,
                cost_of_equity=cost_of_equity,
            )
            vals.append(fmt_money(px, sym, 0))
        rows.append(SensitivityGridRow(row_header=f"{int(ex_pe)}x", values=vals))

    implied_mid = solve_implied_cagr(cmp_val, eps_y1, eps_y2, mid_exit, cost_of_equity)
    implied_high = solve_implied_cagr(cmp_val, eps_y1, eps_y2, mid_exit + 5.0, cost_of_equity)

    if cmp_val > 0 and implied_mid is not None:
        interp = (
            f"At {fmt_money(cmp_val, sym, 0)}, earning a {cost_of_equity * 100:.1f}% annual return requires "
            f"normalized EPS (from 2Y Forward {sym}{eps_y2:,.1f}) to compound at ~{implied_mid:.1f}%/year through Year 9 "
            f"at a {int(mid_exit)}x exit P/E (or ~{implied_high:.1f}%/year at a {int(mid_exit + 5)}x exit multiple)."
        )
    else:
        interp = (
            f"Earnings-based DCF cross-check anchored to normalized 2Y EPS ({sym}{eps_y2:,.1f}), "
            f"discounted at {cost_of_equity * 100:.1f}% cost of equity with 20% payout."
        )

    grid = SensitivityGrid(
        title="Cross-Check: Earnings-Based Reverse DCF (What Long-Term Growth Does Price Demand?)",
        row_label="Exit P/E (Year 9)",
        col_label="Annual EPS Growth (Years 3-9)",
        col_headers=[f"{int(g * 100)}%" for g in growth_rates],
        rows=rows,
        footnote=f"Anchored to Y1 EPS {sym}{eps_y1:,.1f} & Y2 EPS {sym}{eps_y2:,.1f}; Cost of Equity {cost_of_equity * 100:.1f}%, 20% payout.",
    )
    return grid, interp


# =========================================================
# 3. STEP 1 COMPUTATION: PAGE 1 EXECUTIVE SUMMARY
# =========================================================
def compute_equity_summary_math(
    report: EquitySummaryReport,
    facts: Dict[str, Any],
    raw_data: Dict[str, Any],
    hurdle_rate: float = 0.14,
) -> Tuple[EquitySummaryReport, Dict[str, Any]]:
    """
    Deterministically computes Forward-Rolled SOTP, Forward EV/EBITDA & P/E Cross-Checks,
    Buy-Below Entry, Prob-Weighted Scenarios, Rating, and Company Brand Theme.
    """
    sym, unit = detect_currency(report.ticker_symbol, facts)
    core = _extract_core_numbers(facts, raw_data)

    # 1. Resolve Company-Specific Brand Color Palette
    theme_dict = resolve_company_theme(
        company_name=report.company_name,
        ticker=report.ticker_symbol,
        sector=report.sector_and_industry,
        suggested_primary=report.brand_suggestion.primary_hex,
        suggested_secondary=report.brand_suggestion.secondary_hex,
        suggested_accent=report.brand_suggestion.accent_hex,
    )
    report.brand_theme = ResolvedBrandTheme(**theme_dict)

    # 2. Forward Earnings Normalization (fixes distorted trailing one-off EPS / PBIT traps)
    growth_dec = max(-0.10, min(0.35, (report.projected_eps_growth_pct or 15.0) / 100.0))

    # 1Y Forward EBITDA scale factor for rolling SOTP forward 12 months
    if report.forward_ebitda_1y and report.forward_ebitda_1y > 0 and core["ebitda"] > 0:
        ebitda_1y = float(report.forward_ebitda_1y)
        fwd_roll_factor = min(1.50, max(0.85, ebitda_1y / core["ebitda"]))
    else:
        fwd_roll_factor = 1.0 + growth_dec
        ebitda_1y = core["ebitda"] * fwd_roll_factor if core["ebitda"] > 0 else 0.0

    # Normalized 2Y Forward EPS (prefer explicit schema value matching compact table over distorted trailing EPS)
    if report.forward_eps_2y and report.forward_eps_2y > 0:
        eps_2y = float(report.forward_eps_2y)
        eps_1y = round(eps_2y / (1.0 + max(0.08, growth_dec)), 2)
    elif core["eps"] > 0:
        eps_1y = round(core["eps"] * (1.0 + growth_dec), 2)
        eps_2y = round(core["eps"] * ((1.0 + growth_dec) ** 2), 2)
    else:
        eps_1y = eps_2y = 0.0

    fwd_pe = report.forward_pe_multiple if (report.forward_pe_multiple and report.forward_pe_multiple > 0) else 25.0
    fwd_ev_ebitda = (
        report.forward_ev_ebitda_multiple
        if (report.forward_ev_ebitda_multiple and report.forward_ev_ebitda_multiple > 0)
        else 18.0
    )

    # 3. Compute Forward-Rolled SOTP strictly in Python
    ev_from_segments = 0.0
    eq_from_pe_rows = 0.0
    valid_rows = 0
    used_pbit_to_ebitda_uplift = False

    for row in report.sotp_inputs:
        metric_val, found_basis = _find_segment_metric(facts, row.segment, row.basis)
        if metric_val > 0 and row.applied_multiple > 0:
            # Convert segment PBIT -> estimated segment EBITDA if EV/EBITDA multiple is applied to PBIT
            adjusted_metric = metric_val
            if row.basis in ("ebitda", "pbit") and (found_basis == "pbit_fallback" or row.basis == "pbit"):
                if core["ebitda_to_ebit"] > 1.05:
                    adjusted_metric = metric_val * core["ebitda_to_ebit"]
                    used_pbit_to_ebitda_uplift = True

            # Roll forward 1 year to align with a 12-Month Target Price
            fwd_metric = adjusted_metric * fwd_roll_factor
            implied = fwd_metric * row.applied_multiple
            row.implied_value = f"{fmt_money(implied, sym, 0)} {unit}"
            valid_rows += 1
            if row.basis == "pat":
                eq_from_pe_rows += implied
            else:
                ev_from_segments += implied
        else:
            row.implied_value = "N/A (Missing in filing)"

    cong_discount = 0.04 if valid_rows >= 3 else 0.0

    sotp_target = 0.0
    bridge_text = ""
    if (ev_from_segments > 0 or eq_from_pe_rows > 0) and core["shares_cr"] > 0:
        equity_val = (ev_from_segments - core["net_debt"]) + eq_from_pe_rows
        fair_ps = safe_div(equity_val, core["shares_cr"], 0.0)
        sotp_target = fair_ps * (1.0 - cong_discount)
        nd_label = "Net Debt" if core["net_debt"] >= 0 else "Net Cash"
        nd_sign = "−" if core["net_debt"] >= 0 else "+"
        uplift_note = (
            f" (segment PBIT normalized to Est. 1Y Fwd EBITDA via {core['ebitda_to_ebit']:.2f}x EBITDA/EBIT & {fwd_roll_factor:.2f}x 1Y roll)"
            if used_pbit_to_ebitda_uplift
            else f" (1Y Forward basis, {fwd_roll_factor:.2f}x roll)"
        )
        bridge_text = (
            f"Forward SOTP Bridge{uplift_note}: Operating EV {fmt_money(ev_from_segments, sym, 0)} {unit}"
            + (f" + P/E Equity {fmt_money(eq_from_pe_rows, sym, 0)} {unit}" if eq_from_pe_rows > 0 else "")
            + f" {nd_sign} {nd_label} {fmt_money(abs(core['net_debt']), sym, 0)} {unit}"
            + f" = Equity Value {fmt_money(equity_val, sym, 0)} {unit}"
            + f" ÷ {core['shares_cr']:,.2f} {unit} shares = {fmt_money(fair_ps, sym, 1)}/sh"
            + (f" → {int(cong_discount * 100)}% conglomerate discount = {fmt_money(sotp_target, sym, 0)}" if cong_discount > 0 else "")
        )

    # Consolidated Forward EV/EBITDA & Forward P/E Cross-Checks
    ev_ebitda_target = 0.0
    if ebitda_1y > 0 and core["shares_cr"] > 0:
        ev_cons = ebitda_1y * fwd_ev_ebitda
        ev_ebitda_target = safe_div(ev_cons - core["net_debt"], core["shares_cr"], 0.0)

    pe_target = eps_2y * fwd_pe if eps_2y > 0 else 0.0
    base_target = sotp_target if sotp_target > 0 else (ev_ebitda_target if ev_ebitda_target > 0 else pe_target)

    # Keep Forward P/E effective multiple aligned with Base Target so Scenario Table & 2D Grid never contradict Page 1
    implied_pe_at_target = safe_div(base_target, eps_2y, fwd_pe) if (base_target > 0 and eps_2y > 0) else fwd_pe
    grid_pe = round(min(max(implied_pe_at_target, fwd_pe * 0.65), fwd_pe * 1.45), 1)

    # 4. Probability-Weighted Scenarios (Bear 25% / Base 50% / Bull 25%)
    bear_eps = round(eps_2y * 0.88, 1) if eps_2y > 0 else 0.0
    bull_eps = round(eps_2y * 1.10, 1) if eps_2y > 0 else 0.0
    bear_mult = round(max(8.0, grid_pe * 0.78), 1)
    bull_mult = round(grid_pe * 1.12, 1)

    if base_target > 0:
        bear_px = round(base_target * 0.74, 0)
        bull_px = round(base_target * 1.18, 0)
        prob_weighted_px = round((0.25 * bear_px) + (0.50 * base_target) + (0.25 * bull_px), 0)
        buy_below_px = round(prob_weighted_px / (1.0 + hurdle_rate), 0)
    else:
        bear_px = bull_px = prob_weighted_px = buy_below_px = 0.0

    # 5. Rating & Upside (strictly rule-based, hidden if CMP missing)
    cmp_val = core["cmp"]
    if cmp_val > 0 and base_target > 0:
        upside = (base_target / cmp_val) - 1.0
        rating = "BUY" if upside > 0.15 else ("SELL" if upside < -0.05 else "HOLD")
        report.verdict.rating = rating
        report.verdict.cmp = fmt_money(cmp_val, sym, 2)
        report.verdict.base_target_price = fmt_money(base_target, sym, 0)
        report.verdict.upside_downside_pct = f"{upside * 100:+.1f}%"
        report.verdict.upside_label = "UPSIDE" if upside >= 0 else "DOWNSIDE"
        report.verdict.prob_weighted_value = fmt_money(prob_weighted_px, sym, 0)
        report.verdict.preferred_entry_price = f"Below {fmt_money(buy_below_px, sym, 0)}"
    else:
        report.verdict.rating = "N/A"
        report.verdict.cmp = fmt_money(cmp_val, sym, 2) if cmp_val > 0 else "N/A"
        report.verdict.base_target_price = fmt_money(base_target, sym, 0) if base_target > 0 else "N/A"
        report.verdict.upside_downside_pct = "--"
        report.verdict.upside_label = "N/A"
        report.verdict.prob_weighted_value = fmt_money(prob_weighted_px, sym, 0) if prob_weighted_px > 0 else "--"
        report.verdict.preferred_entry_price = f"Below {fmt_money(buy_below_px, sym, 0)}" if buy_below_px > 0 else "--"

    report.verdict.valuation_bridge_summary = bridge_text or (
        f"Forward Valuation Bridge: {fwd_ev_ebitda:.1f}x 1Y Fwd EBITDA ({fmt_money(ebitda_1y, sym, 0)} {unit}) → {fmt_money(base_target, sym, 0)}/sh."
        if ev_ebitda_target > 0
        else f"2Y Forward P/E Valuation: {fwd_pe:.1f}x × Est. 2Y EPS {fmt_money(eps_2y, sym, 1)} = {fmt_money(base_target, sym, 0)}."
    )

    # 6. Populate Verified Stock Snapshot Fields from Python
    snap = report.stock_snapshot
    snap.currency_symbol = sym
    snap.exchange_code = report.ticker_symbol
    if cmp_val > 0:
        snap.cmp = fmt_money(cmp_val, sym, 2)
    if core["mcap"] > 0:
        snap.market_cap = f"{fmt_money(core['mcap'], sym, 0)} {unit}"
    if core["ev"] > 0:
        snap.enterprise_value = f"{fmt_money(core['ev'], sym, 0)} {unit}"
    if core["shares_cr"] > 0:
        snap.shares_outstanding = f"{core['shares_cr']:,.2f} {unit}"
    if core["net_debt"] != 0:
        tag = "Net Debt" if core["net_debt"] > 0 else "Net Cash"
        snap.net_debt_or_cash = f"{fmt_money(abs(core['net_debt']), sym, 0)} {unit} ({tag})"
    if cmp_val > 0 and core["eps"] > 0:
        snap.pe_ttm = f"{cmp_val / core['eps']:.1f}x"
    if core["ev"] > 0 and core["ebitda"] > 0:
        snap.ev_ebitda_ttm = f"{core['ev'] / core['ebitda']:.1f}x"
    if core["mcap"] > 0 and core["equity_book"] > 0:
        snap.pb_ratio = f"{core['mcap'] / core['equity_book']:.1f}x"

    derived_ledger = {
        "currency_symbol": sym,
        "unit": unit,
        "core": core,
        "base_target": round(base_target, 2),
        "sotp_target": round(sotp_target, 2),
        "ev_ebitda_target": round(ev_ebitda_target, 2),
        "pe_target": round(pe_target, 2),
        "bear_px": round(bear_px, 2),
        "bull_px": round(bull_px, 2),
        "prob_weighted_px": round(prob_weighted_px, 2),
        "buy_below_px": round(buy_below_px, 2),
        "eps_1y": round(eps_1y, 2),
        "eps_2y": round(eps_2y, 2),
        "ebitda_1y": round(ebitda_1y, 2),
        "bear_eps": bear_eps,
        "bull_eps": bull_eps,
        "fwd_pe": grid_pe,
        "fwd_ev_ebitda": fwd_ev_ebitda,
        "bear_mult": bear_mult,
        "bull_mult": bull_mult,
        "growth_dec": growth_dec,
        "bridge_text": report.verdict.valuation_bridge_summary,
    }
    return report, derived_ledger


# =========================================================
# 4. STEP 2 COMPUTATION: 12-SECTION IN-DEPTH REPORT
# =========================================================
def compute_equity_indepth_math(
    indepth: EquityInDepthReport,
    facts: Dict[str, Any],
    derived: Dict[str, Any],
) -> EquityInDepthReport:
    """
    Locks every mathematical table in Step 2 (Scenarios, 2D Sensitivity, Reverse DCF,
    Football Field, 1% COGS Sensitivity, Composite EQ Score, Audit Trail) to Python.
    """
    sym = derived["currency_symbol"]
    unit = derived["unit"]
    core = derived["core"]
    cmp_val = core["cmp"]

    # 1. Lock SOTP & Bridge to exact Step 1 values
    indepth.valuation.sotp_table = indepth.summary.sotp_inputs
    indepth.valuation.sotp_bridge_text = derived["bridge_text"]

    # 2. Compute Bear / Base / Bull Scenario Math in Python
    scenario_defaults = {
        "Bear": (25, derived["bear_eps"], derived["bear_mult"], derived["bear_px"]),
        "Base": (50, derived["eps_2y"], derived["fwd_pe"], derived["base_target"]),
        "Bull": (25, derived["bull_eps"], derived["bull_mult"], derived["bull_px"]),
    }
    if not indepth.valuation.scenarios:
        indepth.valuation.scenarios = [
            ValuationScenarioRow(
                scenario=name,
                probability_pct=prob,
                what_has_to_happen=f"{name} operating trajectory aligned with model assumptions.",
                forward_eps=eps,
                target_multiple=mult,
            )
            for name, (prob, eps, mult, _) in scenario_defaults.items()
        ]

    for sc in indepth.valuation.scenarios:
        prob, eps, mult, px = scenario_defaults.get(
            sc.scenario, (sc.probability_pct, sc.forward_eps, sc.target_multiple, 0.0)
        )
        sc.probability_pct = prob
        sc.forward_eps = round(eps, 1)
        sc.target_multiple = round(mult, 1)
        sc.implied_price = round(px, 0)
        sc.vs_cmp_pct = f"{((px / cmp_val) - 1.0) * 100:+.1f}%" if (cmp_val > 0 and px > 0) else "--"

    indepth.valuation.probability_weighted_price = round(derived["prob_weighted_px"], 0)

    # 3. Build Both 2D Sensitivity Grids (Normalized 2Y EPS × Forward P/E + Reverse DCF)
    if derived["eps_2y"] > 0:
        indepth.valuation.multiple_eps_sensitivity = build_multiple_eps_grid(
            derived["eps_2y"], derived["fwd_pe"], sym
        )
        dcf_grid, dcf_interp = build_reverse_dcf_grid(
            eps_y1=derived["eps_1y"],
            eps_y2=derived["eps_2y"],
            base_mult=derived["fwd_pe"],
            cmp_val=cmp_val,
            sym=sym,
        )
        indepth.valuation.reverse_dcf_grid = dcf_grid
        indepth.valuation.reverse_dcf_interpretation = dcf_interp

    # 4. Build Valuation Football Field Bars
    mid_exit = round(min(30.0, max(18.0, derived["fwd_pe"] * 0.65)), 0)
    dcf_15 = (
        compute_earnings_dcf_price(derived["eps_1y"], derived["eps_2y"], 0.15, mid_exit + 5.0)
        if derived["eps_2y"] > 0
        else 0.0
    )
    dcf_20 = (
        compute_earnings_dcf_price(derived["eps_1y"], derived["eps_2y"], 0.20, mid_exit + 5.0)
        if derived["eps_2y"] > 0
        else 0.0
    )

    bars = []
    if dcf_15 > 0:
        bars.append(FootballFieldBar(method=f"DCF: 15% growth, {int(mid_exit + 5)}x exit", value=round(dcf_15, 0)))
    if dcf_20 > 0:
        bars.append(FootballFieldBar(method=f"DCF: 20% growth, {int(mid_exit + 5)}x exit", value=round(dcf_20, 0)))
    if derived.get("ev_ebitda_target", 0) > 0:
        bars.append(FootballFieldBar(method=f"1Y Fwd EV/EBITDA ({derived['fwd_ev_ebitda']:.0f}x)", value=round(derived["ev_ebitda_target"], 0)))
    if derived["bear_px"] > 0:
        bars.append(FootballFieldBar(method="Bear Case Valuation", value=round(derived["bear_px"], 0)))
    if derived["prob_weighted_px"] > 0:
        bars.append(FootballFieldBar(method="Probability-Weighted Value", value=round(derived["prob_weighted_px"], 0)))
    if derived["base_target"] > 0:
        bars.append(FootballFieldBar(method="Base Target Price (Fwd SOTP)", value=round(derived["base_target"], 0)))
    if derived["bull_px"] > 0:
        bars.append(FootballFieldBar(method="Bull Case Valuation", value=round(derived["bull_px"], 0)))
    indepth.valuation.football_field_bars = bars

    # 5. Compute 100 bps (1%) Cost Sensitivity Callout on EBITDA
    if core["revenue"] > 0 and core["ebitda"] > 0:
        one_pct_rev = core["revenue"] * 0.01
        pct_of_ebitda = safe_div(one_pct_rev, core["ebitda"]) * 100.0
        indepth.cost_and_capital.cogs_sensitivity_callout = (
            f"Margin Sensitivity (Python): A 100 bps (1%) increase in operating cost / COGS ratio on "
            f"{fmt_money(core['revenue'], sym, 0)} {unit} revenue reduces EBITDA by "
            f"{fmt_money(one_pct_rev, sym, 0)} {unit} ({pct_of_ebitda:.1f}% of current EBITDA)."
        )

    # 6. Verify DuPont Identity where inputs exist
    for row in indepth.returns_and_balance_sheet.dupont_table:
        if row.net_margin_pct is not None and row.asset_turnover_x is not None and row.equity_multiplier_x is not None:
            row.roe_pct = round(row.net_margin_pct * row.asset_turnover_x * row.equity_multiplier_x, 1)
            row.roa_pct = round(row.net_margin_pct * row.asset_turnover_x, 1)

    # 7. Deterministic Roll-up of 6-Factor Earnings Quality Scorecard -> Page 1 Score
    verdict_points = {"Strong": 95, "Acceptable": 75, "Mixed": 55, "Weak": 30}
    eq_factors = indepth.ratios_and_quality.earnings_quality_factors
    if eq_factors:
        avg_score = int(round(sum(verdict_points.get(f.verdict, 60) for f in eq_factors) / len(eq_factors)))
        indepth.summary.earnings_quality_score.score = avg_score
        indepth.summary.earnings_quality_score.verdict_tag = (
            "Strong" if avg_score >= 82 else "Solid" if avg_score >= 68 else "Mixed" if avg_score >= 50 else "Weak"
        )

    # 8. Auto-populate Audit Trail ("How to Check My Work") & Data Limits from facts.json
    audit_rows: List[AuditCheckRow] = list(indepth.risks_and_audit.how_to_check_my_work)
    existing_items = {r.item.lower() for r in audit_rows}

    page_checks = [
        ("Consolidated Revenue & Profit", facts.get("income", {}).get("revenue"), "Consolidated Statement of Profit & Loss"),
        ("EBITDA & Operating Margin", facts.get("income", {}).get("ebitda"), "Consolidated P&L / Financial Highlights"),
        ("Total Debt, Cash & Net Debt", facts.get("balance", {}).get("gross_debt"), "Consolidated Balance Sheet"),
        ("Share Count & Equity Base", facts.get("balance", {}).get("shares_outstanding_cr"), "Share Capital / EPS Note"),
    ]
    for label, fact_node, stmt in page_checks:
        pg = extract_fact_page(fact_node)
        if pg and label.lower() not in existing_items:
            audit_rows.append(AuditCheckRow(item=label, where_to_look=f"Uploaded Annual Report — {stmt} (p.{pg})"))
    indepth.risks_and_audit.how_to_check_my_work = audit_rows

    dq = facts.get("data_quality", {})
    removed = dq.get("ungrounded_removed", [])
    if removed:
        indepth.risks_and_audit.data_limits.append(
            f"Grounding audit scrubbed {len(removed)} unverified field(s) that did not match verbatim PDF text."
        )
    if cmp_val <= 0:
        indepth.risks_and_audit.data_limits.append(
            "Live CMP was unavailable during this run; rating and upside/downside were withheld to avoid fabricated returns."
        )

    return indepth