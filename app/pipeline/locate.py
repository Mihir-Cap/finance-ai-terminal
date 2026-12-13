KEYWORDS = {
    "income": ["statement of profit and loss", "total income", "profit before tax", "operating profit", "earnings per share"],
    "balance": ["balance sheet", "total assets", "borrowings", "cash and cash equivalents", "equity share capital", "liabilities"],
    "cashflow": ["cash flow statement", "net cash from operating", "purchase of property", "dividend paid"],
    "segments": ["segment", "reportable segment", "segment revenue", "segment results", "unallocated"],
    "kpis": ["subscribers", "stores", "arpu", "throughput", "capacity", "customers", "active users"],
    "governance": ["related party", "key audit matter", "promoter", "pledge", "contingent liabilit", "independent auditor", "remuneration"],
    "outlook": ["outlook", "risk", "commission", "capex", "giga", "ipo", "listing", "guidance", "headwinds", "tailwinds"],
}

HEADINGS = {
    "income": ["consolidated statement of profit and loss", "consolidated statements of comprehensive income"],
    "balance": ["consolidated balance sheet", "consolidated statements of financial position"],
    "cashflow": ["consolidated statement of cash flow", "consolidated statements of cash flows"],
    "segments": ["segment reporting", "reportable segments", "segmental information", "operating segments"],
}

def score_page(text: str, section: str) -> float:
    t = text.lower()
    head = t[:400]
    s = float(sum(t.count(w) for w in KEYWORDS.get(section, [])))
    
    if any(h in head for h in HEADINGS.get(section, [])):
        s += 50                                     # statement title at the top of the page
        
    if section in HEADINGS:
        density = sum(c.isdigit() for c in text) / max(len(text), 1)
        if density < 0.08:
            s *= 0.2                                # narrative pages have few digits
        if "standalone" in head and "consolidated" not in head:
            s *= 0.3
            
    return s

def top_pages(pages: list, section: str, k: int = 8) -> list:
    if section not in KEYWORDS:
        return []
    scored = sorted(((score_page(p["text"], section), p) for p in pages), key=lambda x: -x[0])
    top_k = [p for s, p in scored[:k] if s > 0]
    return sorted(top_k, key=lambda p: p["page"])