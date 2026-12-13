from typing import Any, Dict, List, Optional, Tuple
from app.math.equity_math import (
    detect_currency,
    extract_fact_page,
    extract_fact_val,
    fmt_money,
    safe_div,
)
from app.schemas.common import AuditCheckRow, ResolvedBrandTheme
from app.schemas.ib_indepth import (
    AccretionBridgeRow,
    CashFlowYearRow,
    FinancingAlternativeRow,
    IBInDepthReport,
    IBSensitivityGrid,
    IBSensitivityRow,
    IBValuationRangeBar,
    ScoredAlternativeRow,
    SourcesAndUsesTable,
    SourcesUsesLine,
    TargetProfileCard,
)
from app.schemas.ib_summary import (
    BuyerCapacityCard,
    BuyerCapitalStructure,
    IBSummaryReport,
)
from app.services.brand_theme import resolve_company_theme


# =========================================================
# 1. SECTOR PLAYBOOKS & FORMATTING HELPERS
# =========================================================
SECTOR_PLAYBOOKS: Dict[str, Dict[str, Any]] = {
    "IT Services": {
        "playbook": "Bolt-on Acquisition (AI, Cloud, Data & Domain Engineering)",
        "default_margin": 18.0,
        "default_growth": 18.0,
        "default_mult": 15.0,
        "exit_mult": 12.0,
        "synergy_pct": 6.0,
    },
    "Conglomerate": {
        "playbook": "Subsidiary Carve-Out / Minority Stake Monetization or Bolt-On",
        "default_margin": 16.0,
        "default_growth": 15.0,
        "default_mult": 12.5,
        "exit_mult": 10.5,
        "synergy_pct": 5.0,
    },
    "Pharma": {
        "playbook": "Specialty Portfolio / Formulation & CDMO Bolt-on Acquisition",
        "default_margin": 22.0,
        "default_growth": 15.0,
        "default_mult": 14.5,
        "exit_mult": 12.0,
        "synergy_pct": 6.5,
    },
    "Banks & Financials": {
        "playbook": "Strategic Stake Purchase, NBFC Bolt-on, or Distribution Merger",
        "default_margin": 25.0,
        "default_growth": 16.0,
        "default_mult": 13.0,
        "exit_mult": 11.0,
        "synergy_pct": 5.0,
    },
    "Consumer & Retail": {
        "playbook": "Category-Adjacent D2C / Regional Brand Bolt-on Acquisition",
        "default_margin": 15.0,
        "default_growth": 17.0,
        "default_mult": 16.0,
        "exit_mult": 13.0,
        "synergy_pct": 6.0,
    },
    "Industrial & Auto": {
        "playbook": "Precision Engineering / High-Margin Component & Export Bolt-on",
        "default_margin": 17.0,
        "default_growth": 16.0,
        "default_mult": 13.5,
        "exit_mult": 11.0,
        "synergy_pct": 5.5,
    },
    "Energy & Infrastructure": {
        "playbook": "Renewable / Midstream Asset Acquisition or Strategic JV",
        "default_margin": 24.0,
        "default_growth": 12.0,
        "default_mult": 10.5,
        "exit_mult": 9.0,
        "synergy_pct": 4.0,
    },
    "General": {
        "playbook": "Strategic Bolt-on Acquisition",
        "default_margin": 17.0,
        "default_growth": 15.0,
        "default_mult": 13.5,
        "exit_mult": 11.0,
        "synergy_pct": 5.5,
    },
}


def fmt_usd_equiv(amount_local: float, sym: str, usd_inr: float) -> str:
    """Formats a consistent USD equivalent using the single live FX rate."""
    if sym == "₹":
        # 1 INR Crore = 10M INR; USD Millions = (Cr * 10) / usd_inr
        usd_m = (amount_local * 10.0) / max(1.0, usd_inr)
    else:
        usd_m = amount_local

    if abs(usd_m) >= 1000.0:
        return f"${usd_m / 1000.0:,.2f}B"
    return f"${usd_m:,.0f}M"


def fmt_dual(amount_local: float, sym: str, unit: str, usd_inr: float) -> str:
    """Formats local currency + live USD equivalent for Indian deals, or clean USD for US deals."""
    local_str = f"{fmt_money(amount_local, sym, 0)} {unit}"
    if sym == "₹":
        return f"{local_str} ({fmt_usd_equiv(amount_local, sym, usd_inr)})"
    if abs(amount_local) >= 1000.0:
        return f"${amount_local / 1000.0:,.2f}B"
    return local_str


def fmt_signed_local(val: float, sym: str, unit: str) -> str:
    sign = "+" if val > 0 else ("-" if val < 0 else "")
    return f"{sign}{sym}{abs(val):,.0f} {unit}"


# =========================================================
# 2. PURE-PYTHON FINANCIAL SOLVERS (IRR, NPV, PAYBACK, WALK-AWAY)
# =========================================================
def compute_npv(rate: float, cashflows: List[float]) -> float:
    return sum(cf / ((1.0 + rate) ** t) for t, cf in enumerate(cashflows))


def compute_irr(cashflows: List[float]) -> Optional[float]:
    """Exact pure-Python bisection IRR solver (no external C/scipy dependencies)."""
    if not cashflows or cashflows[0] >= 0 or sum(cashflows[1:]) <= 0:
        return None
    low, high = -0.50, 2.50
    f_low = compute_npv(low, cashflows)
    f_high = compute_npv(high, cashflows)
    if f_low * f_high > 0:
        return None
    for _ in range(80):
        mid = (low + high) / 2.0
        f_mid = compute_npv(mid, cashflows)
        if abs(f_mid) < 1e-6:
            return mid
        if f_low * f_mid <= 0:
            high = mid
            f_high = f_mid
        else:
            low = mid
            f_low = f_mid
    return (low + high) / 2.0


def compute_payback_years(cashflows: List[float]) -> Optional[float]:
    """Computes undiscounted payback period (in years) from Year 0 outlay."""
    if not cashflows or cashflows[0] >= 0:
        return None
    cum = cashflows[0]
    for yr in range(1, len(cashflows)):
        prev = cum
        cum += cashflows[yr]
        if cum >= 0:
            frac = safe_div(-prev, cashflows[yr], 0.0)
            return round((yr - 1) + frac, 1)
    return None


def build_7yr_cashflows(
    offer_ev: float,
    target_rev_y0: float,
    target_ebitda_margin: float,
    target_growth: float,
    run_rate_synergies: float,
    synergy_realization: float = 1.0,
    exit_multiple: float = 11.0,
    tax_rate: float = 0.25,
    integration_cost_pct: float = 0.025,
    advisory_fee_pct: float = 0.015,
    da_pct_rev: float = 0.03,
    capex_pct_rev: float = 0.035,
    nwc_pct_rev_delta: float = 0.08,
) -> Tuple[List[CashFlowYearRow], List[float]]:
    """Builds a transparent 7-year unlevered acquisition cash flow schedule."""
    integration_total = offer_ev * integration_cost_pct
    fees_total = offer_ev * advisory_fee_pct
    y0_outflow = -(offer_ev + fees_total)

    synergy_phase = [0.25, 0.60, 1.00, 1.00, 1.00, 1.00, 1.00]
    integ_phase = [0.60, 0.40, 0.0, 0.0, 0.0, 0.0, 0.0]

    rows: List[CashFlowYearRow] = [
        CashFlowYearRow(
            year_label="Year 0",
            revenue=0.0,
            ebitda=0.0,
            synergies=0.0,
            unlevered_fcf=0.0,
            terminal_value=0.0,
            net_cash_flow=round(y0_outflow, 1),
        )
    ]
    cf_array: List[float] = [y0_outflow]

    prev_rev = target_rev_y0
    for yr in range(1, 8):
        # Gradual growth fade after Year 3 toward long-term steady state
        yr_growth = target_growth if yr <= 3 else max(0.06, target_growth - 0.02 * (yr - 3))
        rev = prev_rev * (1.0 + yr_growth)
        rev_delta = rev - prev_rev
        prev_rev = rev

        ebitda = rev * target_ebitda_margin
        syn = run_rate_synergies * synergy_phase[yr - 1] * synergy_realization
        integ_yr = integration_total * integ_phase[yr - 1]

        da = rev * da_pct_rev
        ebit = ebitda + syn - da - integ_yr
        nopat = ebit * (1.0 - tax_rate)
        capex = rev * capex_pct_rev
        nwc_outflow = max(0.0, rev_delta * nwc_pct_rev_delta)
        ufcf = nopat + da - capex - nwc_outflow

        term_val = (ebitda + syn) * exit_multiple if yr == 7 else 0.0
        net_cf = ufcf + term_val

        rows.append(
            CashFlowYearRow(
                year_label=f"Year {yr}",
                revenue=round(rev, 1),
                ebitda=round(ebitda, 1),
                synergies=round(syn, 1),
                unlevered_fcf=round(ufcf, 1),
                terminal_value=round(term_val, 1),
                net_cash_flow=round(net_cf, 1),
            )
        )
        cf_array.append(net_cf)

    return rows, cf_array


def solve_walk_away_ev(
    target_rev_y0: float,
    target_ebitda_margin: float,
    target_growth: float,
    run_rate_synergies: float,
    exit_multiple: float,
    hurdle_rate: float = 0.12,
    tax_rate: float = 0.25,
) -> float:
    """Pure-Python bisection root-finder solving for max EV where deal IRR == hurdle_rate."""
    target_ebitda_y0 = max(1.0, target_rev_y0 * target_ebitda_margin)
    low = target_ebitda_y0 * 2.0
    high = target_ebitda_y0 * 45.0

    def irr_gap(ev_guess: float) -> float:
        _, cfs = build_7yr_cashflows(
            offer_ev=ev_guess,
            target_rev_y0=target_rev_y0,
            target_ebitda_margin=target_ebitda_margin,
            target_growth=target_growth,
            run_rate_synergies=run_rate_synergies,
            exit_multiple=exit_multiple,
            tax_rate=tax_rate,
        )
        irr_val = compute_irr(cfs)
        return (irr_val - hurdle_rate) if irr_val is not None else -1.0

    if irr_gap(low) <= 0:
        return round(low, 1)
    if irr_gap(high) >= 0:
        return round(high, 1)

    for _ in range(60):
        mid = (low + high) / 2.0
        if irr_gap(mid) > 0:
            low = mid
        else:
            high = mid
    return round((low + high) / 2.0, 1)


# =========================================================
# 3. ACCRETION / DILUTION ENGINE (3-YEAR BRIDGE + 3 STRUCTURES)
# =========================================================
def compute_accretion_for_structure(
    offer_ev: float,
    total_uses: float,
    cash_pct: float,
    debt_pct: float,
    stock_pct: float,
    buyer_pat: float,
    buyer_shares: float,
    buyer_cmp: float,
    target_rev_y0: float,
    target_ebitda_margin: float,
    target_growth: float,
    run_rate_synergies: float,
    tax_rate: float = 0.25,
    cash_yield: float = 0.06,
    debt_cost: float = 0.085,
) -> Dict[str, Any]:
    """Computes full Year 1, Year 2, Year 3 EPS Accretion/Dilution breakdown."""
    cash_used = total_uses * cash_pct
    new_debt = total_uses * debt_pct
    new_stock_val = total_uses * stock_pct

    new_shares = safe_div(new_stock_val, buyer_cmp, 0.0) if (new_stock_val > 0 and buyer_cmp > 0) else 0.0
    pro_forma_shares = max(0.01, buyer_shares + new_shares)
    buyer_eps = safe_div(buyer_pat, buyer_shares, 0.0)

    # Identifiable intangibles = 30% of offer EV, amortized straight-line over 10 years
    annual_amort_pre = (offer_ev * 0.30) / 10.0
    annual_amort_post = annual_amort_pre * (1.0 - tax_rate)

    lost_int_post = cash_used * cash_yield * (1.0 - tax_rate)
    new_int_post = new_debt * debt_cost * (1.0 - tax_rate)
    integration_total = offer_ev * 0.025

    syn_phases = [0.25, 0.60, 1.00]
    integ_phases = [0.60, 0.40, 0.00]

    years_data = []
    rev = target_rev_y0
    for i in range(3):
        rev = rev * (1.0 + target_growth)
        t_ebitda = rev * target_ebitda_margin
        t_da = rev * 0.03
        t_pat = max(0.0, (t_ebitda - t_da) * (1.0 - tax_rate))

        syn_post = run_rate_synergies * syn_phases[i] * (1.0 - tax_rate)
        integ_post = integration_total * integ_phases[i] * (1.0 - tax_rate)

        net_inc_impact = t_pat + syn_post - lost_int_post - new_int_post - annual_amort_post - integ_post
        pro_forma_pat = buyer_pat + net_inc_impact
        pro_forma_eps = safe_div(pro_forma_pat, pro_forma_shares, 0.0)
        eps_delta = pro_forma_eps - buyer_eps
        eps_pct = safe_div(eps_delta, buyer_eps, 0.0) * 100.0 if buyer_eps > 0 else 0.0

        years_data.append(
            {
                "target_pat": t_pat,
                "syn_post": syn_post,
                "lost_int_post": lost_int_post,
                "new_int_post": new_int_post,
                "amort_post": annual_amort_post,
                "integ_post": integ_post,
                "net_inc_impact": net_inc_impact,
                "eps_delta": eps_delta,
                "eps_pct": eps_pct,
            }
        )

    return {
        "cash_used": cash_used,
        "new_debt": new_debt,
        "new_stock_val": new_stock_val,
        "new_shares": new_shares,
        "pro_forma_shares": pro_forma_shares,
        "years": years_data,
    }


# =========================================================
# 4. CORE BUYER EXTRACTION
# =========================================================
def _extract_buyer_core(facts: Dict[str, Any], raw_data: Dict[str, Any]) -> Dict[str, float]:
    inc = facts.get("income", {})
    bal = facts.get("balance", {})
    cf = facts.get("cashflow", {})

    revenue = extract_fact_val(inc.get("revenue"), 0.0)
    ebitda = extract_fact_val(inc.get("ebitda"), 0.0)
    pat = extract_fact_val(inc.get("pat"), 0.0)
    eps = extract_fact_val(inc.get("eps"), 0.0)

    gross_debt = extract_fact_val(bal.get("gross_debt"), 0.0)
    cash = extract_fact_val(bal.get("cash_and_investments"), 0.0)
    shares_cr = extract_fact_val(bal.get("shares_outstanding_cr"), 0.0)
    equity_book = extract_fact_val(bal.get("equity"), 0.0)

    cfo = extract_fact_val(cf.get("cfo"), 0.0)
    capex = abs(extract_fact_val(cf.get("capex"), 0.0))
    fcf = (cfo - capex) if cfo > 0 else max(0.0, pat * 0.75)

    cmp_val = float(raw_data.get("cmp") or raw_data.get("price") or 0.0)
    if shares_cr <= 0 and raw_data.get("shares_cr"):
        shares_cr = float(raw_data["shares_cr"])

    mcap = cmp_val * shares_cr if (cmp_val > 0 and shares_cr > 0) else float(raw_data.get("market_cap_cr") or 0.0)
    net_debt = gross_debt - cash
    ev = (mcap + net_debt) if mcap > 0 else 0.0
    if eps <= 0 and pat > 0 and shares_cr > 0:
        eps = pat / shares_cr

    return {
        "revenue": revenue,
        "ebitda": ebitda,
        "pat": pat,
        "eps": eps,
        "gross_debt": gross_debt,
        "cash": cash,
        "net_debt": net_debt,
        "net_cash": max(0.0, -net_debt),
        "shares_cr": shares_cr,
        "equity_book": equity_book,
        "cfo": cfo,
        "capex": capex,
        "fcf": fcf,
        "cmp": cmp_val,
        "mcap": mcap,
        "ev": ev,
    }


# =========================================================
# 5. STEP 1 COMPUTATION: PAGE 1 IB EXECUTIVE DEAL TEAR-SHEET
# =========================================================
def compute_ib_summary_math(
    report: IBSummaryReport,
    facts: Dict[str, Any],
    raw_data: Dict[str, Any],
    usd_inr: float,
    fx_label: str,
    hurdle_rate: float = 0.12,
    tax_rate: float = 0.25,
) -> Tuple[IBSummaryReport, Dict[str, Any]]:
    """
    Deterministically computes Buyer True EV, Target Blueprint Financials, Adaptive Funding Mix,
    Buyer Capacity Strip, 3-Yr Accretion, 7-Yr IRR/Payback, Walk-Away EV, Recommendation, and Brand Theme.
    """
    sym, unit = detect_currency(report.ticker_symbol, facts)
    buyer = _extract_buyer_core(facts, raw_data)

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
    report.fx_rate_label = f"{fx_label}: ₹{usd_inr:.2f}/$"

    # 2. Rule-Based Target Profile (clamped to realistic banker guardrails)
    bp = report.target_blueprint
    pb = SECTOR_PLAYBOOKS.get(bp.sector_bucket, SECTOR_PLAYBOOKS["General"])

    rev_pct = min(6.0, max(1.0, bp.suggested_rev_pct_of_buyer or 2.5)) / 100.0
    target_rev = max(10.0, round(buyer["revenue"] * rev_pct, 1)) if buyer["revenue"] > 0 else 500.0

    t_margin = min(35.0, max(8.0, bp.suggested_target_ebitda_margin_pct or pb["default_margin"])) / 100.0
    t_growth = min(28.0, max(6.0, bp.suggested_target_growth_pct or pb["default_growth"])) / 100.0
    entry_mult = min(22.0, max(7.0, bp.suggested_entry_ev_ebitda or pb["default_mult"]))
    exit_mult = min(entry_mult - 1.0, pb["exit_mult"]) if entry_mult > 9.0 else entry_mult * 0.85
    syn_pct = min(10.0, max(2.5, bp.suggested_synergy_pct_of_target_rev or pb["synergy_pct"])) / 100.0

    target_ebitda = round(target_rev * t_margin, 1)
    offer_ev = round(target_ebitda * entry_mult, 1)
    ev_rev = safe_div(offer_ev, target_rev, 0.0)
    run_rate_syn = round(target_rev * syn_pct, 1)

    integration_costs = round(offer_ev * 0.025, 1)
    advisory_fees = round(offer_ev * 0.015, 1)
    total_uses = round(offer_ev + integration_costs + advisory_fees, 1)

    # 3. Adaptive Funding Mix (Guarantees cash_used <= buyer cash)
    if buyer["cash"] >= total_uses * 1.25:
        cash_pct, debt_pct, stock_pct = 1.0, 0.0, 0.0
        funding_label = "100% Cash"
    elif buyer["cash"] >= total_uses * 0.75:
        cash_pct, debt_pct, stock_pct = 0.70, 0.30, 0.0
        funding_label = "70% Cash / 30% Debt"
    else:
        cash_pct, debt_pct, stock_pct = 0.50, 0.0, 0.50
        funding_label = "50% Cash / 50% Stock"

    # Hard cash cap safety check
    cash_used = round(total_uses * cash_pct, 1)
    if buyer["cash"] > 0 and cash_used > buyer["cash"]:
        cash_pct = round(max(0.0, (buyer["cash"] * 0.85) / total_uses), 2)
        debt_pct = round(1.0 - cash_pct, 2)
        stock_pct = 0.0
        cash_used = round(total_uses * cash_pct, 1)
        funding_label = f"{int(cash_pct * 100)}% Cash / {int(debt_pct * 100)}% Debt"

    # 4. Run 3-Year Accretion, 7-Year Cash Flow, IRR, NPV, Payback & Walk-Away Price
    selected_acc = compute_accretion_for_structure(
        offer_ev=offer_ev,
        total_uses=total_uses,
        cash_pct=cash_pct,
        debt_pct=debt_pct,
        stock_pct=stock_pct,
        buyer_pat=buyer["pat"],
        buyer_shares=buyer["shares_cr"],
        buyer_cmp=buyer["cmp"],
        target_rev_y0=target_rev,
        target_ebitda_margin=t_margin,
        target_growth=t_growth,
        run_rate_synergies=run_rate_syn,
        tax_rate=tax_rate,
    )

    cf_rows, cf_array = build_7yr_cashflows(
        offer_ev=offer_ev,
        target_rev_y0=target_rev,
        target_ebitda_margin=t_margin,
        target_growth=t_growth,
        run_rate_synergies=run_rate_syn,
        exit_multiple=exit_mult,
        tax_rate=tax_rate,
    )

    irr_val = compute_irr(cf_array)
    npv_val = round(compute_npv(hurdle_rate, cf_array), 1)
    payback_yrs = compute_payback_years(cf_array)
    walk_away_ev = solve_walk_away_ev(
        target_rev_y0=target_rev,
        target_ebitda_margin=t_margin,
        target_growth=t_growth,
        run_rate_synergies=run_rate_syn,
        exit_multiple=exit_mult,
        hurdle_rate=hurdle_rate,
        tax_rate=tax_rate,
    )
    walk_away_mult = safe_div(walk_away_ev, target_ebitda, 0.0)

    # 5. Recommendation Guardrail (Validator enforces Walk-Away >= Offer EV for PROCEED)
    y1_eps_pct = selected_acc["years"][0]["eps_pct"]
    y2_eps_pct = selected_acc["years"][1]["eps_pct"]
    irr_pct = (irr_val * 100.0) if irr_val is not None else 0.0

    if irr_val is not None and walk_away_ev >= offer_ev and irr_val >= (hurdle_rate + 0.025) and y2_eps_pct >= 0:
        rec = "PROCEED"
    elif irr_val is not None and irr_val >= (hurdle_rate - 0.015):
        rec = "PROCEED WITH CONDITIONS"
    else:
        rec = "DO NOT PROCEED"

    # 6. Populate Deal Snapshot Box (Page 1 Top)
    snap = report.deal_snapshot
    snap.buyer_name = report.company_name
    snap.deal_ev_display = f"{fmt_dual(offer_ev, sym, unit, usd_inr)} [Est.]"
    snap.ev_revenue_multiple = f"{ev_rev:.1f}x [Est.]"
    snap.ev_ebitda_multiple = f"{entry_mult:.1f}x [Est.]"
    snap.funding_mix_label = funding_label
    snap.accretion_y1_y2 = f"Y1: {y1_eps_pct:+.2f}% | Y2: {y2_eps_pct:+.2f}% [Est.]"
    snap.irr_and_payback = (
        f"{irr_pct:.1f}% IRR | {payback_yrs:.1f} yrs [Est.]"
        if (irr_val is not None and payback_yrs is not None)
        else f"{irr_pct:.1f}% IRR | >7 yrs [Est.]"
    )
    snap.walk_away_price_display = f"{fmt_dual(walk_away_ev, sym, unit, usd_inr)} ({walk_away_mult:.1f}x)"
    snap.recommendation = rec

    # 7. Populate 4-Card Buyer Capacity Strip (Replaces Equity Scorecards)
    net_cash_label = "Buyer Net Cash" if buyer["net_debt"] <= 0 else "Buyer Net Debt"
    net_cash_val = fmt_dual(abs(buyer["net_debt"]), sym, unit, usd_inr)
    cash_pct_of_pool = safe_div(cash_used, buyer["cash"], 0.0) * 100.0 if buyer["cash"] > 0 else 0.0
    ev_pct_mcap = safe_div(offer_ev, buyer["mcap"], 0.0) * 100.0 if buyer["mcap"] > 0 else 0.0
    yrs_fcf = safe_div(total_uses, buyer["fcf"], 0.0) if buyer["fcf"] > 0 else 0.0

    report.buyer_capacity_strip = [
        BuyerCapacityCard(
            label=net_cash_label,
            value=net_cash_val,
            subtext=f"Gross Cash: {fmt_money(buyer['cash'], sym, 0)} {unit} | Debt: {fmt_money(buyer['gross_debt'], sym, 0)} {unit}",
        ),
        BuyerCapacityCard(
            label="Cash Used (% of Cash)",
            value=f"{cash_pct_of_pool:.1f}%",
            subtext=f"{fmt_money(cash_used, sym, 0)} {unit} deployed ({funding_label})",
        ),
        BuyerCapacityCard(
            label="Deal EV (% of MCap)",
            value=f"{ev_pct_mcap:.2f}%",
            subtext="Bolt-on scale preserves balance sheet flexibility" if ev_pct_mcap < 8 else "Material scale — heightened integration risk",
        ),
        BuyerCapacityCard(
            label="Years of Buyer FCF",
            value=f"{yrs_fcf:.2f} yrs" if yrs_fcf > 0 else "N/A",
            subtext=f"Based on est. annual FCF of {fmt_money(buyer['fcf'], sym, 0)} {unit}",
        ),
    ]

    # 8. Populate Buyer Capital Structure Box (True EV Formula)
    nd_ebitda_val = safe_div(buyer["net_debt"], buyer["ebitda"], 0.0) if buyer["ebitda"] > 0 else 0.0
    ev_ebitda_val = safe_div(buyer["ev"], buyer["ebitda"], 0.0) if buyer["ebitda"] > 0 else 0.0

    report.capital_structure = BuyerCapitalStructure(
        market_cap_display=fmt_dual(buyer["mcap"], sym, unit, usd_inr) if buyer["mcap"] > 0 else "N/A",
        gross_debt_display=f"{fmt_money(buyer['gross_debt'], sym, 0)} {unit}",
        cash_display=f"{fmt_money(buyer['cash'], sym, 0)} {unit}",
        net_debt_or_cash_display=(
            f"{fmt_money(abs(buyer['net_debt']), sym, 0)} {unit} ({'Net Cash' if buyer['net_debt'] <= 0 else 'Net Debt'})"
        ),
        enterprise_value_display=fmt_dual(buyer["ev"], sym, unit, usd_inr) if buyer["ev"] > 0 else "N/A",
        ev_ebitda_ttm=f"{ev_ebitda_val:.1f}x" if ev_ebitda_val > 0 else "N/A",
        nd_ebitda=f"{nd_ebitda_val:.2f}x",
        fcf_annual_display=f"{fmt_money(buyer['fcf'], sym, 0)} {unit}",
        fx_stamp=report.fx_rate_label,
    )

    # 9. Run 5 Hard Deal Validators
    warnings: List[str] = []
    if buyer["cash"] > 0 and cash_used > buyer["cash"] + 1.0:
        warnings.append("Funding Alert: Cash used exceeds buyer reported cash balance.")
    if rec == "PROCEED" and walk_away_ev < offer_ev:
        warnings.append("Valuation Guardrail: Offer EV exceeded Walk-Away ceiling; recommendation adjusted.")
        snap.recommendation = "PROCEED WITH CONDITIONS"
    if buyer["cmp"] <= 0:
        warnings.append("Live CMP unavailable; Market Cap and EV/EBITDA are marked N/A.")
    report.validator_warnings = warnings

    derived_ledger = {
        "currency_symbol": sym,
        "unit": unit,
        "usd_inr": usd_inr,
        "fx_label": fx_label,
        "buyer": buyer,
        "playbook": pb,
        "target": {
            "rev": target_rev,
            "ebitda": target_ebitda,
            "margin": t_margin,
            "growth": t_growth,
            "entry_mult": entry_mult,
            "exit_mult": exit_mult,
            "offer_ev": offer_ev,
            "ev_rev": ev_rev,
            "run_rate_syn": run_rate_syn,
        },
        "deal": {
            "integration_costs": integration_costs,
            "advisory_fees": advisory_fees,
            "total_uses": total_uses,
            "cash_pct": cash_pct,
            "debt_pct": debt_pct,
            "stock_pct": stock_pct,
            "funding_label": funding_label,
            "cash_used": cash_used,
            "new_debt": round(total_uses * debt_pct, 1),
            "new_stock": round(total_uses * stock_pct, 1),
            "tax_rate": tax_rate,
            "hurdle_rate": hurdle_rate,
            "irr_pct": round(irr_pct, 2),
            "npv": npv_val,
            "payback_yrs": payback_yrs,
            "walk_away_ev": walk_away_ev,
            "walk_away_mult": round(walk_away_mult, 1),
            "recommendation": snap.recommendation,
        },
        "selected_accretion": selected_acc,
        "cf_rows": [r.model_dump() for r in cf_rows],
    }
    return report, derived_ledger


# =========================================================
# 6. STEP 2 COMPUTATION: 5-PAGE INSTITUTIONAL M&A DEAL MEMO
# =========================================================
def compute_ib_indepth_math(
    indepth: IBInDepthReport,
    facts: Dict[str, Any],
    derived: Dict[str, Any],
    user_mandate: str = "",
) -> IBInDepthReport:
    """
    Locks every financial table in the 5-Page IB Deal Memo strictly to Python:
    Target Profile, Valuation Football Field, Balanced Sources & Uses, 3 Financing Alternatives,
    3-Yr Accretion Bridge, 7-Yr CF + IRR/NPV/Payback + 2D IRR Sensitivity, Scored Alternatives,
    Walk-Away Recommendation Guardrail, and Audit Trail.
    """
    sym = derived["currency_symbol"]
    unit = derived["unit"]
    usd_inr = derived["usd_inr"]
    buyer = derived["buyer"]
    tgt = derived["target"]
    deal = derived["deal"]
    pb = derived["playbook"]

    # 1. Target Profile Card (Section 2)
    bp = indepth.summary.target_blueprint
    indepth.target_and_valuation.target_profile = TargetProfileCard(
        archetype_name=bp.target_archetype_name,
        label_notice="Illustrative target archetype, not a real company" if "illustrative" not in bp.target_archetype_name.lower() else "Illustrative target (not a real company)",
        geography=bp.geography,
        sector_playbook=f"{bp.sector_bucket} — {pb['playbook']}",
        revenue_display=f"{fmt_dual(tgt['rev'], sym, unit, usd_inr)} [Est.]",
        ebitda_display=f"{fmt_dual(tgt['ebitda'], sym, unit, usd_inr)} [Est.]",
        ebitda_margin_pct=f"{tgt['margin'] * 100:.1f}%",
        revenue_growth_pct=f"{tgt['growth'] * 100:.1f}% p.a.",
        implied_ev_display=f"{fmt_dual(tgt['offer_ev'], sym, unit, usd_inr)} [Est.]",
        ev_revenue=f"{tgt['ev_rev']:.1f}x",
        ev_ebitda=f"{tgt['entry_mult']:.1f}x",
        strategic_fit=bp.strategic_fit_summary,
    )

    # 2. Valuation Football Field Bars (Section 2 Chart)
    prec_low = round(tgt["ebitda"] * max(6.0, tgt["entry_mult"] - 2.5), 0)
    prec_high = round(tgt["ebitda"] * (tgt["entry_mult"] + 2.5), 0)
    comp_low = round(tgt["ebitda"] * max(6.0, tgt["entry_mult"] - 3.0), 0)
    comp_high = round(tgt["ebitda"] * (tgt["entry_mult"] + 1.5), 0)

    # Target Standalone + Synergized DCF Range (11% to 13% WACC proxy)
    _, cfs_base = build_7yr_cashflows(
        offer_ev=tgt["offer_ev"],
        target_rev_y0=tgt["rev"],
        target_ebitda_margin=tgt["margin"],
        target_growth=tgt["growth"],
        run_rate_synergies=tgt["run_rate_syn"],
        exit_multiple=tgt["exit_mult"],
        tax_rate=deal["tax_rate"],
    )
    pv_op_high = round(sum(cf / ((1.0 + 0.11) ** t) for t, cf in enumerate(cfs_base[1:], start=1)), 0)
    pv_op_low = round(sum(cf / ((1.0 + 0.135) ** t) for t, cf in enumerate(cfs_base[1:], start=1)), 0)
    pv_op_mid = round((pv_op_low + pv_op_high) / 2.0, 0)

    indepth.target_and_valuation.football_field_bars = [
        IBValuationRangeBar(
            method=f"Precedent Transactions ({tgt['entry_mult'] - 2.5:.1f}x–{tgt['entry_mult'] + 2.5:.1f}x)",
            low_val=prec_low,
            high_val=prec_high,
            mid_val=round(tgt["offer_ev"], 0),
        ),
        IBValuationRangeBar(
            method=f"Trading Comps ({tgt['entry_mult'] - 3.0:.1f}x–{tgt['entry_mult'] + 1.5:.1f}x)",
            low_val=comp_low,
            high_val=comp_high,
            mid_val=round((comp_low + comp_high) / 2.0, 0),
        ),
        IBValuationRangeBar(
            method="Target DCF incl. Synergies (11.0%–13.5% WACC)",
            low_val=pv_op_low,
            high_val=pv_op_high,
            mid_val=pv_op_mid,
        ),
        IBValuationRangeBar(
            method=f"Buyer Walk-Away Ceiling ({deal['walk_away_mult']:.1f}x @ 12% IRR)",
            low_val=round(deal["walk_away_ev"] * 0.92, 0),
            high_val=round(deal["walk_away_ev"], 0),
            mid_val=round(deal["walk_away_ev"], 0),
        ),
    ]

    # 3. Balanced Sources & Uses Table (Section 3)
    tot = deal["total_uses"]
    uses_lines = [
        SourcesUsesLine(
            item="Purchase of Target Equity (100% EV)",
            amount_local=f"{fmt_money(tgt['offer_ev'], sym, 0)} {unit}",
            amount_usd=fmt_usd_equiv(tgt["offer_ev"], sym, usd_inr),
            pct_of_total=f"{safe_div(tgt['offer_ev'], tot) * 100:.1f}%",
        ),
        SourcesUsesLine(
            item="Integration & Restructuring Costs (2.5% EV)",
            amount_local=f"{fmt_money(deal['integration_costs'], sym, 0)} {unit}",
            amount_usd=fmt_usd_equiv(deal["integration_costs"], sym, usd_inr),
            pct_of_total=f"{safe_div(deal['integration_costs'], tot) * 100:.1f}%",
        ),
        SourcesUsesLine(
            item="Advisory, Legal & Financing Fees (1.5% EV)",
            amount_local=f"{fmt_money(deal['advisory_fees'], sym, 0)} {unit}",
            amount_usd=fmt_usd_equiv(deal["advisory_fees"], sym, usd_inr),
            pct_of_total=f"{safe_div(deal['advisory_fees'], tot) * 100:.1f}%",
        ),
    ]

    sources_lines = [
        SourcesUsesLine(
            item="Buyer Balance Sheet Cash",
            amount_local=f"{fmt_money(deal['cash_used'], sym, 0)} {unit}",
            amount_usd=fmt_usd_equiv(deal["cash_used"], sym, usd_inr),
            pct_of_total=f"{safe_div(deal['cash_used'], tot) * 100:.1f}%",
        ),
        SourcesUsesLine(
            item="New Acquisition Debt (8.5% est. rate)",
            amount_local=f"{fmt_money(deal['new_debt'], sym, 0)} {unit}",
            amount_usd=fmt_usd_equiv(deal["new_debt"], sym, usd_inr),
            pct_of_total=f"{safe_div(deal['new_debt'], tot) * 100:.1f}%",
        ),
    ]
    if deal["new_stock"] > 0:
        sources_lines.append(
            SourcesUsesLine(
                item="New Buyer Equity Issuance",
                amount_local=f"{fmt_money(deal['new_stock'], sym, 0)} {unit}",
                amount_usd=fmt_usd_equiv(deal["new_stock"], sym, usd_inr),
                pct_of_total=f"{safe_div(deal['new_stock'], tot) * 100:.1f}%",
            )
        )

    sources_sum = round(deal["cash_used"] + deal["new_debt"] + deal["new_stock"], 1)
    indepth.deal_financials.sources_and_uses = SourcesAndUsesTable(
        uses=uses_lines,
        uses_total_local=f"{fmt_money(tot, sym, 0)} {unit}",
        uses_total_usd=fmt_usd_equiv(tot, sym, usd_inr),
        sources=sources_lines,
        sources_total_local=f"{fmt_money(sources_sum, sym, 0)} {unit}",
        sources_total_usd=fmt_usd_equiv(sources_sum, sym, usd_inr),
        is_balanced=abs(sources_sum - tot) < 1.5,
    )

    # 4. Three Financing Alternatives Comparison (100% Cash | 70/30 Cash-Debt | 50/50 Cash-Stock)
    alt_configs = [
        ("100% Cash", 1.0, 0.0, 0.0, "Zero leverage or equity dilution; highest foregone cash interest and reduces liquidity buffer."),
        ("70% Cash / 30% Debt", 0.70, 0.30, 0.0, "Preserves dividend/buyback cash cushion with modest tax-deductible debt; slightly higher interest drag."),
        ("50% Cash / 50% Stock", 0.50, 0.0, 0.50, "Maximizes cash preservation and aligns seller incentives; dilutes existing shareholders' EPS."),
    ]
    fin_alts: List[FinancingAlternativeRow] = []
    combined_ebitda = max(1.0, buyer["ebitda"] + tgt["ebitda"])
    for label, c_p, d_p, s_p, tradeoff in alt_configs:
        res = compute_accretion_for_structure(
            offer_ev=tgt["offer_ev"],
            total_uses=tot,
            cash_pct=c_p,
            debt_pct=d_p,
            stock_pct=s_p,
            buyer_pat=buyer["pat"],
            buyer_shares=buyer["shares_cr"],
            buyer_cmp=buyer["cmp"],
            target_rev_y0=tgt["rev"],
            target_ebitda_margin=tgt["margin"],
            target_growth=tgt["growth"],
            run_rate_synergies=tgt["run_rate_syn"],
            tax_rate=deal["tax_rate"],
        )
        c_used = res["cash_used"]
        c_rem = buyer["cash"] - c_used
        pf_nd = (buyer["gross_debt"] + res["new_debt"]) - max(0.0, c_rem)
        pf_nd_ebitda = safe_div(pf_nd, combined_ebitda, 0.0)
        rem_str = (
            f"{fmt_money(c_rem, sym, 0)} {unit}"
            if c_rem >= 0
            else f"Shortfall ({fmt_money(abs(c_rem), sym, 0)} {unit})"
        )
        fin_alts.append(
            FinancingAlternativeRow(
                structure=label,
                cash_used_display=f"{fmt_money(c_used, sym, 0)} {unit}",
                cash_remaining_display=rem_str,
                pro_forma_nd_ebitda=f"{pf_nd_ebitda:.2f}x",
                y1_eps_impact_pct=f"{res['years'][0]['eps_pct']:+.2f}%",
                y2_eps_impact_pct=f"{res['years'][1]['eps_pct']:+.2f}%",
                banker_tradeoff=tradeoff,
            )
        )
    indepth.deal_financials.financing_alternatives = fin_alts

    # 5. 3-Year Accretion / Dilution Bridge (Computed for Selected Funding Mix)
    yrs = derived["selected_accretion"]["years"]
    indepth.deal_financials.accretion_bridge = [
        AccretionBridgeRow(
            line_item="Target Net Income (Post-Tax)",
            year_1=fmt_signed_local(yrs[0]["target_pat"], sym, unit),
            year_2=fmt_signed_local(yrs[1]["target_pat"], sym, unit),
            year_3=fmt_signed_local(yrs[2]["target_pat"], sym, unit),
        ),
        AccretionBridgeRow(
            line_item="(+) After-Tax Synergies (Phased 25% / 60% / 100%)",
            year_1=fmt_signed_local(yrs[0]["syn_post"], sym, unit),
            year_2=fmt_signed_local(yrs[1]["syn_post"], sym, unit),
            year_3=fmt_signed_local(yrs[2]["syn_post"], sym, unit),
        ),
        AccretionBridgeRow(
            line_item="(−) Foregone Interest on Cash Used (6.0% pre-tax)",
            year_1=fmt_signed_local(-yrs[0]["lost_int_post"], sym, unit),
            year_2=fmt_signed_local(-yrs[1]["lost_int_post"], sym, unit),
            year_3=fmt_signed_local(-yrs[2]["lost_int_post"], sym, unit),
        ),
        AccretionBridgeRow(
            line_item="(−) After-Tax Interest on New Debt (8.5% pre-tax)",
            year_1=fmt_signed_local(-yrs[0]["new_int_post"], sym, unit),
            year_2=fmt_signed_local(-yrs[1]["new_int_post"], sym, unit),
            year_3=fmt_signed_local(-yrs[2]["new_int_post"], sym, unit),
        ),
        AccretionBridgeRow(
            line_item="(−) Amortization of Acquired Intangibles (Post-Tax)",
            year_1=fmt_signed_local(-yrs[0]["amort_post"], sym, unit),
            year_2=fmt_signed_local(-yrs[1]["amort_post"], sym, unit),
            year_3=fmt_signed_local(-yrs[2]["amort_post"], sym, unit),
        ),
        AccretionBridgeRow(
            line_item="(−) After-Tax Integration Costs (60% Y1 / 40% Y2)",
            year_1=fmt_signed_local(-yrs[0]["integ_post"], sym, unit),
            year_2=fmt_signed_local(-yrs[1]["integ_post"], sym, unit),
            year_3=fmt_signed_local(-yrs[2]["integ_post"], sym, unit),
        ),
        AccretionBridgeRow(
            line_item="(=) Net Income Impact",
            year_1=fmt_signed_local(yrs[0]["net_inc_impact"], sym, unit),
            year_2=fmt_signed_local(yrs[1]["net_inc_impact"], sym, unit),
            year_3=fmt_signed_local(yrs[2]["net_inc_impact"], sym, unit),
            is_total=True,
        ),
        AccretionBridgeRow(
            line_item="EPS Accretion / (Dilution) (%)",
            year_1=f"{yrs[0]['eps_pct']:+.2f}%",
            year_2=f"{yrs[1]['eps_pct']:+.2f}%",
            year_3=f"{yrs[2]['eps_pct']:+.2f}%",
            is_total=True,
        ),
    ]

    # 6. 7-Year Cash Flow Table, IRR / NPV / Payback & 2D IRR Sensitivity Grid
    indepth.deal_financials.cash_flow_schedule = [CashFlowYearRow(**r) for r in derived["cf_rows"]]
    indepth.deal_financials.irr_pct_display = f"{deal['irr_pct']:.1f}%"
    indepth.deal_financials.npv_display = fmt_dual(deal["npv"], sym, unit, usd_inr)
    indepth.deal_financials.payback_years_display = (
        f"{deal['payback_yrs']:.1f} yrs" if deal["payback_yrs"] is not None else "> 7.0 yrs"
    )
    indepth.deal_financials.hurdle_rate_pct = f"{deal['hurdle_rate'] * 100:.1f}%"
    indepth.deal_financials.walk_away_ev_display = fmt_dual(deal["walk_away_ev"], sym, unit, usd_inr)
    indepth.deal_financials.walk_away_multiple_display = f"{deal['walk_away_mult']:.1f}x EBITDA"

    price_deltas = [-0.20, -0.10, 0.0, 0.10, 0.20]
    syn_levels = [0.50, 0.75, 1.00, 1.25]
    sens_rows: List[IBSensitivityRow] = []
    for dp in price_deltas:
        ev_test = tgt["offer_ev"] * (1.0 + dp)
        mult_test = tgt["entry_mult"] * (1.0 + dp)
        vals = []
        for s_lvl in syn_levels:
            _, cfs_s = build_7yr_cashflows(
                offer_ev=ev_test,
                target_rev_y0=tgt["rev"],
                target_ebitda_margin=tgt["margin"],
                target_growth=tgt["growth"],
                run_rate_synergies=tgt["run_rate_syn"],
                synergy_realization=s_lvl,
                exit_multiple=tgt["exit_mult"],
                tax_rate=deal["tax_rate"],
            )
            irr_s = compute_irr(cfs_s)
            vals.append(f"{irr_s * 100:.1f}%" if irr_s is not None else "Neg.")
        label = f"{dp * 100:+.0f}% ({mult_test:.1f}x)" if dp != 0 else f"Base ({mult_test:.1f}x)"
        sens_rows.append(IBSensitivityRow(row_header=label, values=vals))

    indepth.deal_financials.irr_sensitivity_grid = IBSensitivityGrid(
        title="IRR Sensitivity: Purchase Price (±20%) vs. Synergy Realization (50%–125%)",
        row_label="Purchase Price / Entry EV/EBITDA",
        col_label="Synergy Realization",
        col_headers=["50%", "75%", "100% (Base)", "125%"],
        rows=sens_rows,
        footnote=f"Hurdle rate: {deal['hurdle_rate'] * 100:.1f}%. Walk-away ceiling: {fmt_money(deal['walk_away_ev'], sym, 0)} {unit} ({deal['walk_away_mult']:.1f}x EBITDA).",
    )

    # 7. Scored Alternatives Matrix (40% Value + 30% Feasibility + 30% Speed, mandatory 'Do Nothing')
    alts = list(indepth.alternatives_and_regulatory.alternatives_matrix)
    has_do_nothing = any("do nothing" in a.alternative.lower() or "status quo" in a.alternative.lower() for a in alts)
    if not has_do_nothing:
        alts.append(
            ScoredAlternativeRow(
                alternative="Do Nothing (Status Quo)",
                value_created_display=f"{sym}0 {unit}",
                execution_time="0 Months",
                risk_level="Low",
                value_score=35,
                feasibility_score=100,
                speed_score=100,
                rationale="Preserves balance sheet cash and avoids integration risk, but leaves strategic capability gaps unaddressed.",
            )
        )

    mandate_lower = (user_mandate or "").lower()
    best_idx = 0
    best_score = -1.0
    for idx, row in enumerate(alts):
        v_s = min(100, max(0, row.value_score))
        f_s = min(100, max(0, row.feasibility_score))
        s_s = min(100, max(0, row.speed_score))
        score = round(0.40 * v_s + 0.30 * f_s + 0.30 * s_s, 1)

        # +20 mandate alignment bonus if user explicitly asked for this maneuver
        alt_l = row.alternative.lower()
        if mandate_lower and any(
            k in mandate_lower and k in alt_l
            for k in ("bolt-on", "acquisition", "buyback", "dividend", "carve-out", "ipo", "jv", "minority", "organic")
        ):
            score = round(min(100.0, score + 20.0), 1)

        row.weighted_score = score
        row.is_selected = False
        if score > best_score:
            best_score = score
            best_idx = idx

    if alts:
        alts[best_idx].is_selected = True
        # Ensure selected bolt-on displays Python-computed NPV value created
        if "bolt-on" in alts[best_idx].alternative.lower() or "acquisition" in alts[best_idx].alternative.lower():
            alts[best_idx].value_created_display = f"{fmt_signed_local(deal['npv'], sym, unit)} NPV"

    indepth.alternatives_and_regulatory.alternatives_matrix = alts

    # 8. Lock Recommendation Box Verdict & Walk-Away Ceiling
    rec_box = indepth.deal_terms_and_verdict.recommendation_box
    rec_box.verdict_badge = deal["recommendation"]
    if not rec_box.headline_directive or str(int(deal["walk_away_ev"])) not in rec_box.headline_directive:
        rec_box.headline_directive = (
            f"{deal['recommendation']}: Pursue {bp.target_archetype_name} at indicative offer EV of "
            f"{fmt_dual(tgt['offer_ev'], sym, unit, usd_inr)} ({tgt['entry_mult']:.1f}x EBITDA) funded via {deal['funding_label']}. "
            f"Hard Walk-Away Ceiling: {fmt_dual(deal['walk_away_ev'], sym, unit, usd_inr)} ({deal['walk_away_mult']:.1f}x EBITDA) — "
            f"beyond this price, 7-year deal IRR falls below the {deal['hurdle_rate'] * 100:.1f}% hurdle rate."
        )

    # 9. Audit Trail ("How to Check My Work") from facts.json
    audit_rows: List[AuditCheckRow] = list(indepth.deal_terms_and_verdict.how_to_check_my_work)
    existing = {r.item.lower() for r in audit_rows}
    checks = [
        ("Buyer Consolidated Revenue & EBITDA", facts.get("income", {}).get("revenue"), "Consolidated Statement of Profit & Loss"),
        ("Buyer Gross Debt & Cash Balances", facts.get("balance", {}).get("gross_debt"), "Consolidated Balance Sheet"),
        ("Buyer Operating Cash Flow & Capex", facts.get("cashflow", {}).get("cfo"), "Consolidated Statement of Cash Flows"),
        ("Diluted Share Count", facts.get("balance", {}).get("shares_outstanding_cr"), "Share Capital / EPS Note"),
    ]
    for label, node, stmt in checks:
        pg = extract_fact_page(node)
        if pg and label.lower() not in existing:
            audit_rows.append(AuditCheckRow(item=label, where_to_look=f"Uploaded Annual Report — {stmt} (p.{pg})"))
    audit_rows.append(
        AuditCheckRow(
            item="Unified FX Conversion Rate",
            where_to_look=f"Live Yahoo Finance USD/INR ({derived['fx_label']}: ₹{usd_inr:.2f}/$)",
        )
    )
    indepth.deal_terms_and_verdict.how_to_check_my_work = audit_rows

    return indepth