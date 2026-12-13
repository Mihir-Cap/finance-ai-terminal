import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
import requests
from app.core.config import settings

FMP_API_KEY = getattr(settings, "FMP_API_KEY", "") or ""
FMP_BASE = "https://financialmodelingprep.com/stable"

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def sanitize_ticker(ticker: str) -> str:
    """Strips accidental spaces and normalizes casing (e.g. ' titan. ns ' -> 'TITAN.NS')."""
    return (ticker or "").strip().upper().replace(" ", "")


def safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (ValueError, TypeError):
        return default


def _fmp_get(endpoint: str, params: Dict[str, Any]) -> Any:
    if not FMP_API_KEY:
        return []
    try:
        query = {**params, "apikey": FMP_API_KEY}
        r = requests.get(f"{FMP_BASE}/{endpoint}", params=query, timeout=10)
        if r.status_code != 200:
            return []
        data = r.json()
        if isinstance(data, dict) and any(k in data for k in ("Error Message", "Error", "message")):
            return []
        return data
    except Exception:
        return []


def _fetch_yahoo_chart_direct(ticker_symbol: str) -> Dict[str, Any]:
    """
    Single crumb-free GET to Yahoo Chart API v8.
    Returns live CMP, 52W H/L, 1D-5Y absolute returns, and 1Y sampled chart points.
    """
    result: Dict[str, Any] = {
        "cmp": 0.0,
        "high_52w": 0.0,
        "low_52w": 0.0,
        "returns": [],
        "price_points": [],
    }
    hosts = [
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker_symbol}",
        f"https://query2.finance.yahoo.com/v8/finance/chart/{ticker_symbol}",
    ]

    payload = None
    for url in hosts:
        try:
            r = requests.get(
                url,
                params={"range": "5y", "interval": "1d"},
                headers=BROWSER_HEADERS,
                timeout=12,
            )
            if r.status_code == 200:
                payload = r.json()
                break
        except Exception:
            continue

    if not payload:
        return result

    try:
        chart_res = (payload.get("chart", {}).get("result") or [None])[0]
        if not chart_res:
            return result

        meta = chart_res.get("meta", {})
        result["cmp"] = safe_float(meta.get("regularMarketPrice"))
        result["high_52w"] = safe_float(meta.get("fiftyTwoWeekHigh"))
        result["low_52w"] = safe_float(meta.get("fiftyTwoWeekLow"))

        timestamps = chart_res.get("timestamp") or []
        closes_raw = (
            ((chart_res.get("indicators", {}).get("quote") or [{}])[0]).get("close") or []
        )

        # Drop holiday None/NaN rows cleanly
        valid_pairs = [
            (ts, float(c))
            for ts, c in zip(timestamps, closes_raw)
            if c is not None and c > 0
        ]

        if len(valid_pairs) >= 2:
            latest_close = valid_pairs[-1][1]
            if result["cmp"] <= 0:
                result["cmp"] = latest_close

            last_1y = valid_pairs[-252:]
            if result["high_52w"] <= 0:
                result["high_52w"] = max(p[1] for p in last_1y)
            if result["low_52w"] <= 0:
                result["low_52w"] = min(p[1] for p in last_1y)

            lookbacks = [
                ("1D", 1),
                ("1W", 5),
                ("1M", 21),
                ("3M", 63),
                ("6M", 126),
                ("1Y", 252),
                ("3Y", 756),
                ("5Y", 1250),
            ]
            returns_list = []
            for label, trading_days in lookbacks:
                if len(valid_pairs) > trading_days:
                    past_px = valid_pairs[-(trading_days + 1)][1]
                    if past_px > 0:
                        pct = ((latest_close / past_px) - 1.0) * 100.0
                        returns_list.append({"period": label, "value": f"{pct:+.1f}%"})
            result["returns"] = returns_list

            # Sample ~11 points across the last 1 year for the Share Price Chart
            step = max(1, len(last_1y) // 10)
            sampled = last_1y[::step]
            points = [
                {
                    "date_label": datetime.utcfromtimestamp(ts).strftime("%d %b %y"),
                    "price": round(px, 2),
                }
                for ts, px in sampled
            ]
            last_label = datetime.utcfromtimestamp(last_1y[-1][0]).strftime("%d %b %y")
            if not points or points[-1]["date_label"] != last_label:
                points.append({"date_label": last_label, "price": round(latest_close, 2)})
            result["price_points"] = points
    except Exception as e:
        print(f"[MarketData] Yahoo chart parse note for {ticker_symbol}: {e}")

    return result


def _fetch_google_finance_cmp(ticker_symbol: str) -> float:
    """Lightweight HTML fallback for live CMP if FMP and Yahoo are both unavailable."""
    base = ticker_symbol.split(".")[0]
    if ticker_symbol.endswith(".NS"):
        candidates = [f"{base}:NSE"]
    elif ticker_symbol.endswith(".BO"):
        candidates = [f"{base}:BOM"]
    else:
        candidates = [f"{base}:NASDAQ", f"{base}:NYSE"]

    for gf_sym in candidates:
        try:
            r = requests.get(
                f"https://www.google.com/finance/quote/{gf_sym}",
                headers=BROWSER_HEADERS,
                timeout=10,
            )
            if r.status_code == 200:
                m = re.search(r'data-last-price="([0-9.,]+)"', r.text)
                if m:
                    val = safe_float(m.group(1).replace(",", ""))
                    if val > 0:
                        return val
        except Exception:
            continue
    return 0.0


def fetch_web_news(company_name: str, max_per_query: int = 3) -> str:
    """Fetches recent quarterly results, concall, and shareholding headlines via ddgs."""
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS

        queries = [
            f"{company_name} latest quarterly results revenue EBITDA margin concall",
            f"{company_name} shareholding pattern promoter FII DII latest",
        ]
        snippets: List[str] = []
        with DDGS() as ddgs:
            for q in queries:
                try:
                    for item in list(ddgs.text(q, max_results=max_per_query)):
                        title = item.get("title", "").strip()
                        body = item.get("body", "").strip()
                        if title or body:
                            snippets.append(f"- {title}: {body}")
                except Exception:
                    continue
        return "\n".join(snippets) if snippets else "No recent web headlines fetched."
    except Exception as e:
        return f"Web news unavailable: {e}"


def fetch_market_bundle(
    company_name: str,
    ticker_symbol: str,
    manual_cmp: Optional[float] = None,
) -> Tuple[str, Dict[str, Any]]:
    """
    Returns (formatted_context_text, raw_data_dict).
    Units in raw_data match equity_math.py:
      - Indian (.NS / .BO): INR Crores (divide raw INR by 1e7)
      - Global: USD Millions (divide raw USD by 1e6)
    """
    clean_ticker = sanitize_ticker(ticker_symbol)
    is_indian = clean_ticker.endswith((".NS", ".BO"))
    sym = "₹" if is_indian else "$"
    unit = "Cr" if is_indian else "M"
    divisor = 1e7 if is_indian else 1e6

    # Tier 1: FMP /stable/
    profile_list = _fmp_get("profile", {"symbol": clean_ticker})
    quote_list = _fmp_get("quote", {"symbol": clean_ticker})
    ratios_list = _fmp_get("ratios-ttm", {"symbol": clean_ticker})
    metrics_list = _fmp_get("key-metrics-ttm", {"symbol": clean_ticker})

    profile = profile_list[0] if isinstance(profile_list, list) and profile_list else {}
    quote = quote_list[0] if isinstance(quote_list, list) and quote_list else {}
    ratios = ratios_list[0] if isinstance(ratios_list, list) and ratios_list else {}
    metrics = metrics_list[0] if isinstance(metrics_list, list) and metrics_list else {}

    cmp_val = safe_float(quote.get("price") or profile.get("price"))
    mcap_raw = safe_float(quote.get("marketCap") or profile.get("marketCap"))
    shares_raw = safe_float(quote.get("sharesOutstanding"))
    high_52w = safe_float(quote.get("yearHigh"))
    low_52w = safe_float(quote.get("yearLow"))

    # Tier 2: Direct Yahoo Chart API v8 (single crumb-free request for CMP + 1D-5Y returns + chart)
    chart_data = _fetch_yahoo_chart_direct(clean_ticker)
    if cmp_val <= 0:
        cmp_val = chart_data["cmp"]
    if high_52w <= 0:
        high_52w = chart_data["high_52w"]
    if low_52w <= 0:
        low_52w = chart_data["low_52w"]

    # Tier 3: Google Finance fallback for CMP
    if cmp_val <= 0:
        cmp_val = _fetch_google_finance_cmp(clean_ticker)

    # Tier 4: Optional manual CMP override (highest priority if user supplied it)
    if manual_cmp and manual_cmp > 0:
        cmp_val = float(manual_cmp)

    # Reconcile Market Cap & Shares (if missing from API, equity_math.py fills from facts.json)
    if shares_raw <= 0 and cmp_val > 0 and mcap_raw > 0:
        shares_raw = mcap_raw / cmp_val
    if mcap_raw <= 0 and shares_raw > 0 and cmp_val > 0:
        mcap_raw = shares_raw * cmp_val

    shares_unit = round(shares_raw / divisor, 2) if shares_raw > 0 else 0.0
    mcap_unit = round(mcap_raw / divisor, 2) if mcap_raw > 0 else 0.0
    as_of_date = datetime.now().strftime("%d %b %Y")
    div_yield_val = safe_float(ratios.get("dividendYieldTTM"), 0.0)
    if 0 < div_yield_val < 0.25:
        div_yield_val *= 100.0

    news_text = fetch_web_news(company_name)

    raw_data: Dict[str, Any] = {
        "ticker": clean_ticker,
        "as_of_date": as_of_date,
        "is_indian": is_indian,
        "currency_symbol": sym,
        "unit": unit,
        "cmp": round(cmp_val, 2),
        "shares_cr": shares_unit,
        "market_cap_cr": mcap_unit,
        "high_52w": round(high_52w, 2),
        "low_52w": round(low_52w, 2),
        "high_low_52w": (
            f"{sym}{high_52w:,.0f} / {sym}{low_52w:,.0f}"
            if (high_52w > 0 and low_52w > 0)
            else "--"
        ),
        "dividend_yield": f"{div_yield_val:.2f}%" if div_yield_val > 0 else "--",
        "returns": chart_data["returns"],
        "price_points": chart_data["price_points"],
        "pe_ttm_api": round(safe_float(ratios.get("priceEarningsRatioTTM")), 2),
        "pb_ttm_api": round(safe_float(ratios.get("priceToBookRatioTTM")), 2),
        "roe_ttm_api": round(safe_float(metrics.get("returnOnEquityTTM")) * 100.0, 2),
    }

    returns_str = " | ".join(f"{r['period']}: {r['value']}" for r in chart_data["returns"]) or "N/A"
    summary_text = f"""
LIVE MARKET SNAPSHOT (as of {as_of_date} | Ticker: {clean_ticker})
- Current Market Price (CMP): {f'{sym}{cmp_val:,.2f}' if cmp_val > 0 else 'N/A'}
- 52-Week High / Low: {raw_data['high_low_52w']}
- Market Cap: {f'{sym}{mcap_unit:,.0f} {unit}' if mcap_unit > 0 else 'N/A'}
- Shares Outstanding: {f'{shares_unit:,.2f} {unit}' if shares_unit > 0 else 'N/A'}
- Dividend Yield: {raw_data['dividend_yield']}
- Historical Returns: {returns_str}

RECENT MARKET & EARNINGS DISCLOSURES:
{news_text}
""".strip()

    return summary_text, raw_data

def fetch_live_usd_inr(default_rate: float = 85.0) -> Tuple[float, str]:
    """Fetches a single live USD/INR FX rate with date stamp so IB reports never mix FX rates."""
    date_label = datetime.now().strftime("%Y-%m-%d")
    for host in (
        "https://query1.finance.yahoo.com/v8/finance/chart/INR=X",
        "https://query2.finance.yahoo.com/v8/finance/chart/INR=X",
    ):
        try:
            r = requests.get(
                host,
                params={"range": "5d", "interval": "1d"},
                headers=BROWSER_HEADERS,
                timeout=8,
            )
            if r.status_code == 200:
                res = (r.json().get("chart", {}).get("result") or [None])[0]
                if res:
                    px = safe_float((res.get("meta") or {}).get("regularMarketPrice"))
                    if px > 50.0:
                        return round(px, 2), f"₹/$ as of {date_label}"
        except Exception:
            continue
    return default_rate, f"₹/$ fallback as of {date_label}"