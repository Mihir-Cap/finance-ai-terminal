from app.services.gemini_service import search_market_data

company = "IRCTC"
ticker = "IRCTC.NS"  # .NS is required for Indian stocks on Yahoo Finance

print(f"Initiating Live Data Pipeline for {company} ({ticker})...")
result = search_market_data(company, ticker)

print(f"\n--- LIVE DATA FOR {company} ---")
print(result)