import threading
import time
from typing import Any, Dict, List, Optional, Tuple, Type, TypeVar
from pydantic import BaseModel
from google import genai
from google.genai import types
from google.genai.errors import APIError

from app.core.config import settings

T = TypeVar("T", bound=BaseModel)

# Flagship chain for PDF extraction & full Equity / IB reports
HEAVY_MODELS: List[str] = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
]

# High-RPD chain for live terminal wire news & analyst chat
FAST_MODELS: List[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
]

# Build one GenAI client per configured API key (Key 1 -> Key 2 -> Key 3)
_API_KEYS: List[str] = list(settings.GEMINI_API_KEYS)
_CLIENTS: List[genai.Client] = [genai.Client(api_key=k) for k in _API_KEYS]

# Backward-compatible primary client export
client: Optional[genai.Client] = _CLIENTS[0] if _CLIENTS else None

# Thread-safe cooldown & circuit-breaker state
_LOCK = threading.Lock()
_KEY_MODEL_COOLDOWN: Dict[Tuple[int, str], float] = {}  # (key_idx, model) -> ready_timestamp
_MODEL_COOLDOWN: Dict[str, float] = {}                  # model -> ready_timestamp (503 spikes)
_DISABLED_MODELS: set = set()                           # 404 retired models
_DISABLED_KEYS: Dict[int, float] = {}                   # key_idx -> ready_timestamp (401/403)


def _key_label(idx: int) -> str:
    k = _API_KEYS[idx]
    suffix = k[-4:] if len(k) >= 4 else "****"
    return f"Key#{idx + 1}(...{suffix})"


def _is_daily_cap(err_msg: str) -> bool:
    low = err_msg.lower()
    return any(
        tok in low
        for tok in (
            "perday",
            "per_day",
            "requestsperday",
            "daily",
            "limit: 0",
            "quota exceeded for metric",
        )
    )


def _upload_pdf_for_client(active_client: genai.Client, pdf_path: str):
    uploaded = active_client.files.upload(file=pdf_path)
    for _ in range(25):
        state = getattr(uploaded, "state", None)
        state_name = getattr(state, "name", str(state)) if state else "ACTIVE"
        if "ACTIVE" in state_name.upper():
            return uploaded
        if "FAILED" in state_name.upper():
            raise RuntimeError("Gemini File API failed to process the uploaded PDF.")
        time.sleep(1.5)
        uploaded = active_client.files.get(name=uploaded.name)
    return uploaded


def _safe_delete_file(active_client: genai.Client, uploaded_obj: Any):
    if uploaded_obj is not None:
        try:
            active_client.files.delete(name=uploaded_obj.name)
        except Exception:
            pass


def _build_contents(base_contents: Any, uploaded_pdf: Any) -> Any:
    if uploaded_pdf is None:
        return base_contents
    if isinstance(base_contents, list):
        return [*base_contents, uploaded_pdf]
    return [base_contents, uploaded_pdf]


def _execute_with_failover(
    contents: Any,
    tier: str,
    config_builder,
    pdf_path: Optional[str] = None,
):
    """
    Core 2D Router:
    - Tries best model first across Key#1 -> Key#2 -> Key#3 (preserves flagship quality on 429s).
    - On 503 overload, skips immediately to the next model instead of retrying the same overloaded model.
    - Manages per-key PDF uploads & cleanup automatically so Files API never throws cross-key 403s.
    """
    if not _CLIENTS:
        raise RuntimeError("No Gemini API keys configured. Check GEMINI_API_KEYS in .env or Render.")

    models = HEAVY_MODELS if tier == "heavy" else FAST_MODELS
    last_error: Optional[Exception] = None
    uploaded_by_key: Dict[int, Any] = {}

    try:
        for model_name in models:
            now = time.time()
            with _LOCK:
                if model_name in _DISABLED_MODELS:
                    continue
                if _MODEL_COOLDOWN.get(model_name, 0) > now:
                    continue

            model_overloaded = False

            for key_idx, active_client in enumerate(_CLIENTS):
                now = time.time()
                with _LOCK:
                    if _DISABLED_KEYS.get(key_idx, 0) > now:
                        continue
                    if _KEY_MODEL_COOLDOWN.get((key_idx, model_name), 0) > now:
                        continue

                try:
                    # Upload PDF under THIS key's client once if needed
                    uploaded_pdf = None
                    if pdf_path:
                        if key_idx not in uploaded_by_key:
                            print(f"[LLM Router] Uploading PDF for {_key_label(key_idx)}...")
                            uploaded_by_key[key_idx] = _upload_pdf_for_client(active_client, pdf_path)
                        uploaded_pdf = uploaded_by_key[key_idx]

                    payload_contents = _build_contents(contents, uploaded_pdf)
                    print(f"[LLM Router] Calling {model_name} ({tier}) via {_key_label(key_idx)}...")

                    return active_client.models.generate_content(
                        model=model_name,
                        contents=payload_contents,
                        config=config_builder(),
                    )

                except APIError as e:
                    last_error = e
                    code = getattr(e, "code", None)
                    msg = str(e)

                    if code == 429:
                        if _is_daily_cap(msg):
                            # Daily quota hit for this key+model: park for 6 hours and immediately try next key
                            with _LOCK:
                                _KEY_MODEL_COOLDOWN[(key_idx, model_name)] = time.time() + 21600
                            print(f"[LLM Router] {_key_label(key_idx)} hit DAILY cap on {model_name}. Rotating to next key...")
                        else:
                            # Minute RPM/TPM limit: cool this key+model for 65s and immediately try next key
                            with _LOCK:
                                _KEY_MODEL_COOLDOWN[(key_idx, model_name)] = time.time() + 65
                            print(f"[LLM Router] {_key_label(key_idx)} hit RPM/TPM limit (429) on {model_name}. Rotating to next key...")
                        continue

                    if code in (500, 503, 504):
                        # Server-wide overload for this model: cool model 30s and immediately try next model
                        with _LOCK:
                            _MODEL_COOLDOWN[model_name] = time.time() + 30
                        print(f"[LLM Router] {model_name} overloaded ({code}). Cooling 30s & switching model...")
                        model_overloaded = True
                        break

                    if code == 404:
                        with _LOCK:
                            _DISABLED_MODELS.add(model_name)
                        print(f"[LLM Router] {model_name} not found (404). Disabling model & switching...")
                        model_overloaded = True
                        break

                    if code in (401, 403):
                        # Invalid/restricted key: park key for 15 min (or session if explicitly invalid)
                        cooldown = 86400 if "api_key_invalid" in msg.lower() else 900
                        with _LOCK:
                            _DISABLED_KEYS[key_idx] = time.time() + cooldown
                        print(f"[LLM Router] {_key_label(key_idx)} rejected ({code}). Failing over to next key...")
                        continue

                    # Any other client/schema error should surface immediately
                    raise

            if model_overloaded:
                continue

        if last_error:
            raise last_error
        raise RuntimeError(
            "All Gemini API keys and fallback models are currently cooling down. Please retry in 60 seconds."
        )
    finally:
        # Clean up every remote PDF handle using the exact key client that uploaded it
        for k_idx, remote_file in uploaded_by_key.items():
            _safe_delete_file(_CLIENTS[k_idx], remote_file)


def generate_structured(
    contents: Any,
    schema: Type[T],
    tier: str = "heavy",
    temperature: Optional[float] = None,
    pdf_path: Optional[str] = None,
) -> T:
    """Calls Gemini with Pydantic Structured Outputs + automatic multi-key & multi-model failover."""
    def _cfg():
        kwargs: Dict[str, Any] = {
            "response_mime_type": "application/json",
            "response_schema": schema,
        }
        if temperature is not None:
            kwargs["temperature"] = temperature
        return types.GenerateContentConfig(**kwargs)

    response = _execute_with_failover(
        contents=contents,
        tier=tier,
        config_builder=_cfg,
        pdf_path=pdf_path,
    )
    if response.parsed is not None:
        return response.parsed
    return schema.model_validate_json(response.text)


def generate_text(
    contents: Any,
    tier: str = "fast",
    temperature: Optional[float] = None,
    pdf_path: Optional[str] = None,
) -> str:
    """Calls Gemini for plain text / chat with automatic multi-key & multi-model failover."""
    def _cfg():
        kwargs: Dict[str, Any] = {}
        if temperature is not None:
            kwargs["temperature"] = temperature
        return types.GenerateContentConfig(**kwargs)

    response = _execute_with_failover(
        contents=contents,
        tier=tier,
        config_builder=_cfg,
        pdf_path=pdf_path,
    )
    return response.text or ""


def get_router_status() -> Dict[str, Any]:
    """Safe diagnostic summary (never exposes full API keys)."""
    now = time.time()
    with _LOCK:
        return {
            "total_keys_loaded": len(_API_KEYS),
            "keys": [_key_label(i) for i in range(len(_API_KEYS))],
            "heavy_models": HEAVY_MODELS,
            "fast_models": FAST_MODELS,
            "cooling_key_models": [
                {"key": _key_label(k), "model": m, "secs_left": int(ts - now)}
                for (k, m), ts in _KEY_MODEL_COOLDOWN.items()
                if ts > now
            ],
            "disabled_models": sorted(_DISABLED_MODELS),
        }