import json
import os
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

RUN_CACHE_DIR = os.path.join("cache", "runs")
os.makedirs(RUN_CACHE_DIR, exist_ok=True)


def save_run_context(payload: Dict[str, Any], report_id: Optional[str] = None) -> str:
    """Saves facts, live market data, and Step 1 summary so Step 2 reuses exact data."""
    os.makedirs(RUN_CACHE_DIR, exist_ok=True)
    rid = report_id or uuid.uuid4().hex[:12]
    data = {
        "report_id": rid,
        "saved_at": datetime.utcnow().isoformat() + "Z",
        **payload,
    }
    path = os.path.join(RUN_CACHE_DIR, f"{rid}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
    return rid


def load_run_context(report_id: str) -> Optional[Dict[str, Any]]:
    """Loads a cached Step 1 run context by report_id."""
    safe_id = "".join(c for c in report_id if c.isalnum() or c in ("-", "_"))
    path = os.path.join(RUN_CACHE_DIR, f"{safe_id}.json")
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def update_run_context(report_id: str, updates: Dict[str, Any]) -> bool:
    """Updates an existing cached run (e.g., attaching the generated Step 2 report)."""
    existing = load_run_context(report_id)
    if not existing:
        return False
    existing.update(updates)
    save_run_context(existing, report_id=report_id)
    return True