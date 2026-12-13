import re
import time
from typing import Any, Dict, List, Optional, Type
from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel
from app.core.config import settings

client = genai.Client(api_key=settings.GEMINI_API_KEY)

# Heavy synthesis (Page 1 + 12-Section In-Depth): Flagship -> Frontier -> 500-RPD Workhorses -> Reserve
HEAVY_MODELS: List[str] = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash-lite",
]

# Fast / Chat tasks: Starts directly on 500-RPD / 15-RPM workhorses to protect 20-RPD flagship quotas
FAST_MODELS: List[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-4-hydrogen",
    "gemini-3-flash-preview",
    "gemini-2.5-flash-lite",
]

# Keep alias for backwards compatibility
FALLBACK_MODELS: List[str] = HEAVY_MODELS

# Newer Gemini releases deprecate sampling params (temperature/top_p/top_k)
NO_TEMPERATURE_PREFIXES = ("gemini-4-", "gemini-3.8-", "gemini-3.6-", "gemini-3.5-")

# In-memory cooldown tracker: {model_name: unix_timestamp_when_available_again}
_MODEL_COOLDOWNS: Dict[str, float] = {}
_DISABLED_MODELS: set[str] = set()
_LAST_USED_MODEL: str = ""


def _parse_retry_seconds(err_text: str, default_sec: float = 65.0) -> float:
    m = re.search(r"retry in\s+([0-9.]+)s", err_text, re.IGNORECASE)
    if m:
        return max(10.0, float(m.group(1)) + 3.0)
    return default_sec


def _is_daily_quota_error(err_text: str) -> bool:
    lower = err_text.lower()
    return any(k in lower for k in ("perday", "requestsperday", "daily", "limit: 20"))


def _clone_config_for_model(
    base_config: Optional[types.GenerateContentConfig],
    model_name: str,
) -> Optional[types.GenerateContentConfig]:
    """Strips deprecated sampling parameters for Gemini 3.5+/3.6+/3.8+/4 models."""
    if base_config is None:
        return None
    if any(model_name.startswith(p) for p in NO_TEMPERATURE_PREFIXES):
        cfg_dict = base_config.model_dump(exclude_none=True)
        cfg_dict.pop("temperature", None)
        cfg_dict.pop("top_p", None)
        cfg_dict.pop("top_k", None)
        return types.GenerateContentConfig(**cfg_dict)
    return base_config


def _available_candidates(chain: List[str]) -> List[str]:
    """Returns models not disabled and not currently cooling down (earliest-expiring last if all cooling)."""
    now = time.time()
    ready = [
        m for m in chain
        if m not in _DISABLED_MODELS and _MODEL_COOLDOWNS.get(m, 0.0) <= now
    ]
    if ready:
        return ready
    # If every active model is cooling down, sort by shortest remaining wait
    active = [m for m in chain if m not in _DISABLED_MODELS]
    return sorted(active, key=lambda m: _MODEL_COOLDOWNS.get(m, 0.0))


def generate_content_resilient(
    contents: Any,
    config: Optional[types.GenerateContentConfig] = None,
    models: Optional[List[str]] = None,
    tier: str = "heavy",
):
    """Dynamically switches across active free-tier Gemini models based on live 429/503/404 responses."""
    global _LAST_USED_MODEL
    chain = models or (FAST_MODELS if tier == "fast" else HEAVY_MODELS)
    candidates = _available_candidates(chain)
    last_err: Optional[Exception] = None

    for model_name in candidates:
        # If all models were cooling down, wait briefly for the soonest one
        wait_needed = _MODEL_COOLDOWNS.get(model_name, 0.0) - time.time()
        if 0 < wait_needed <= 20:
            print(f"[LLM Router] Waiting {wait_needed:.1f}s for {model_name} cooldown...")
            time.sleep(wait_needed)

        model_cfg = _clone_config_for_model(config, model_name)

        try:
            print(f"[LLM Router] Calling {model_name} ({tier})...")
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=model_cfg,
            )
            _LAST_USED_MODEL = model_name
            return response

        except APIError as e:
            last_err = e
            code = getattr(e, "code", None)
            err_msg = str(e)

            # 404 or 403 -> disable for this session and move on instantly
            if code in (403, 404):
                print(f"[LLM Router] {model_name} unavailable ({code}). Disabling for session & switching...")
                _DISABLED_MODELS.add(model_name)
                continue

            # 429 -> park on smart cooldown (daily vs minute) and jump instantly to next model
            if code == 429:
                if _is_daily_quota_error(err_msg):
                    cooldown = 3600.0
                    print(f"[LLM Router] {model_name} hit DAILY cap (429). Parking 60m & switching...")
                else:
                    cooldown = _parse_retry_seconds(err_msg, default_sec=65.0)
                    print(f"[LLM Router] {model_name} hit RPM/TPM cap (429). Cooling {cooldown:.0f}s & switching...")
                _MODEL_COOLDOWNS[model_name] = time.time() + cooldown
                continue

            # 500/503/504 -> temporary server spike; cool 30s and switch immediately
            if code in (500, 503, 504):
                print(f"[LLM Router] {model_name} overloaded ({code}). Cooling 30s & switching...")
                _MODEL_COOLDOWNS[model_name] = time.time() + 30.0
                continue

            # 400 caused by unsupported parameter on a specific model -> try next model
            if code == 400 and ("temperature" in err_msg.lower() or "not supported" in err_msg.lower()):
                print(f"[LLM Router] {model_name} rejected config (400). Switching...")
                continue

            raise

    if last_err:
        raise last_err
    raise RuntimeError("All configured Gemini models are currently unavailable.")


def generate_structured(
    contents: Any,
    schema: Type[BaseModel],
    temperature: float = 0.1,
    tier: str = "heavy",
):
    """Generates and validates structured JSON strictly against a Pydantic schema."""
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema,
        temperature=temperature,
    )
    response = generate_content_resilient(contents=contents, config=config, tier=tier)
    if response.parsed is not None:
        return response.parsed
    return schema.model_validate_json(response.text)


def generate_text(contents: Any, temperature: float = 0.2, tier: str = "fast") -> str:
    """Generates plain/Markdown text (defaults to 500-RPD fast workhorses for chat)."""
    config = types.GenerateContentConfig(temperature=temperature)
    response = generate_content_resilient(contents=contents, config=config, tier=tier)
    return response.text or ""


def get_router_status() -> Dict[str, Any]:
    """Quick diagnostic helper showing which models are active vs cooling down."""
    now = time.time()
    return {
        "last_used_model": _LAST_USED_MODEL,
        "disabled": sorted(_DISABLED_MODELS),
        "cooling_down": {
            m: round(ts - now, 1) for m, ts in _MODEL_COOLDOWNS.items() if ts > now
        },
    }