from app.pipeline.models import Fact

# Universal converter to Crores
UNIT_TO_CRORE = {
    "crore": 1.0, 
    "crores": 1.0, 
    "lakh": 0.01, 
    "lakhs": 0.01, 
    "million": 0.1, 
    "billion": 100.0
}

def normalize_fact(fact: Fact):
    """
    Standardizes all numerical values to INR_crore and cleans up FY labels.
    """
    if not fact or fact.v is None:
        return

    # 1. Normalize currency units
    unit = str(fact.unit).lower().strip()
    if unit in UNIT_TO_CRORE and unit != "inr_crore":
        original_val = fact.v
        fact.v = fact.v * UNIT_TO_CRORE[unit]
        # Preserve the original text in the quote for the audit trail
        fact.quote = f"[Converted from {original_val} {unit}] " + (fact.quote or "")
        fact.unit = "inr_crore"
        