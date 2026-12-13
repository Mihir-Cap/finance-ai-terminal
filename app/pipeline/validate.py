from app.pipeline.models import MasterFacts

def validate_facts(f: MasterFacts) -> list:
    """
    Performs rigid accounting cross-checks. Returns a list of identified anomalies.
    """
    issues = []
    
    # Helper to safely grab the float value or return 0
    def v(x): return x.v if x and x.v is not None else None

    if f.segments and f.income:
        # 1. Segment Sum vs Consolidated EBITDA (Allowing up to 12% deviation for unallocated overheads)
        seg_e = sum(v(r.ebitda) or 0 for r in f.segments.rows)
        inc_e = v(f.income.ebitda)
        if inc_e and abs(seg_e / inc_e - 1) > 0.12:
            issues.append(("segments.ebitda", f"Segment EBITDA sum ({seg_e}) deviates >12% from consolidated ({inc_e})"))

        # 2. Segment Revenue vs Consolidated (Should reconcile closely after eliminations)
        seg_r = sum(v(r.revenue) or 0 for r in f.segments.rows) + (v(f.segments.inter_segment_elimination) or 0)
        inc_r = v(f.income.revenue)
        if inc_r and abs(seg_r / inc_r - 1) > 0.03:
            issues.append(("segments.revenue", "Segment revenue does not reconcile with consolidated top-line"))

    if f.income:
        # 3. Sanity Check: Profit Order (EBITDA >= PAT)
        if v(f.income.ebitda) and v(f.income.pat) and v(f.income.pat) > v(f.income.ebitda):
            issues.append(("income.pat", "Fatal Accounting Error: PAT is greater than EBITDA"))
            
    return issues