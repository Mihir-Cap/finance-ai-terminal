import os
from typing import List
from dotenv import load_dotenv

load_dotenv()


def _load_gemini_keys() -> List[str]:
    """Collects Gemini API keys from GEMINI_API_KEYS (comma-separated) and/or GEMINI_API_KEY[_1.._10]."""
    raw_keys: List[str] = []

    # 1. Comma/newline-separated list (easiest for Render)
    multi = os.getenv("GEMINI_API_KEYS", "")
    if multi:
        for part in multi.replace("\n", ",").replace(";", ",").split(","):
            k = part.strip().strip('"').strip("'")
            if k:
                raw_keys.append(k)

    # 2. Primary single key + numbered keys (GEMINI_API_KEY, GEMINI_API_KEY_1..10)
    single = os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'")
    if single:
        raw_keys.append(single)

    for idx in range(1, 11):
        numbered = os.getenv(f"GEMINI_API_KEY_{idx}", "").strip().strip('"').strip("'")
        if numbered:
            raw_keys.append(numbered)

    # Deduplicate while preserving priority order (Key 1 -> Key 2 -> Key 3)
    seen = set()
    ordered: List[str] = []
    for k in raw_keys:
        if k not in seen:
            seen.add(k)
            ordered.append(k)
    return ordered


class Settings:
    GEMINI_API_KEYS: List[str] = _load_gemini_keys()
    GEMINI_API_KEY: str = GEMINI_API_KEYS[0] if GEMINI_API_KEYS else ""
    FMP_API_KEY: str = os.getenv("FMP_API_KEY", "").strip()
    APP_NAME: str = "Finance AI Intelligence Terminal"
    DEBUG: bool = os.getenv("DEBUG", "true").lower() == "true"

    @classmethod
    def validate(cls):
        if not cls.GEMINI_API_KEYS:
            raise ValueError(
                "No Gemini API keys found. Set GEMINI_API_KEYS (comma-separated) or GEMINI_API_KEY_1..3."
            )


settings = Settings()