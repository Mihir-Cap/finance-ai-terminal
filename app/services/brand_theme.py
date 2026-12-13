import colorsys
import json
import os
import re
from typing import Dict, Optional

PALETTE_FILE = os.path.join(os.path.dirname(__file__), "..", "config", "brand_palettes.json")
DEFAULT_THEME = {"primary": "#182940", "secondary": "#2A7B76", "accent": "#B07D2B", "name": "Institutional Slate"}


def _load_registry() -> Dict:
    try:
        with open(PALETTE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"aliases": {}, "companies": {}, "sector_defaults": {}}


_REGISTRY = _load_registry()


def _clean_hex(value: Optional[str], fallback: str) -> str:
    if not value:
        return fallback
    match = re.search(r"#?[0-9a-fA-F]{6}", value.strip())
    return f"#{match.group(0).lstrip('#').upper()}" if match else fallback


def _hex_to_rgb(hex_color: str):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def _relative_luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast_against_white(hex_color: str) -> float:
    return (1.0 + 0.05) / (_relative_luminance(hex_color) + 0.05)


def _ensure_wcag_aa(hex_color: str, min_ratio: float = 4.5) -> str:
    """Darkens overly bright/neon brand colors until WCAG AA contrast on white is met."""
    color = hex_color
    r, g, b = _hex_to_rgb(color)
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    s = min(s, 0.72)
    while _contrast_against_white(color) < min_ratio and l > 0.12:
        l = max(0.12, l - 0.04)
        nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
        color = _rgb_to_hex(int(nr * 255), int(ng * 255), int(nb * 255))
    return color


def _tint_hex(hex_color: str, weight: float = 0.93) -> str:
    """Blends color with white to produce a crisp, light surface tint."""
    r, g, b = _hex_to_rgb(hex_color)
    tr = int(r * (1 - weight) + 255 * weight)
    tg = int(g * (1 - weight) + 255 * weight)
    tb = int(b * (1 - weight) + 255 * weight)
    return _rgb_to_hex(tr, tg, tb)


def _normalize_key(text: str) -> str:
    return re.sub(r"[^A-Z0-9&-]", "", text.upper().strip())


def resolve_company_theme(
    company_name: str,
    ticker: str = "",
    sector: str = "",
    suggested_primary: Optional[str] = None,
    suggested_secondary: Optional[str] = None,
    suggested_accent: Optional[str] = None,
) -> Dict[str, object]:
    """
    4-tier resolution:
    1. Exact ticker / alias match in brand_palettes.json
    2. Company name match in brand_palettes.json
    3. AI-suggested brand hexes (guarded by WCAG AA contrast)
    4. Sector fallback palette or Institutional Slate
    """
    companies = _REGISTRY.get("companies", {})
    aliases = _REGISTRY.get("aliases", {})
    sector_defaults = _REGISTRY.get("sector_defaults", {})

    base_ticker = ticker.upper().strip().replace(" ", "")
    for suffix in (".NS", ".BO", ".L", ".PA", ".DE", ".T", ".HK", ".KS", ".SR"):
        if base_ticker.endswith(suffix):
            base_ticker = base_ticker[: -len(suffix)]
            break

    lookup_key = aliases.get(base_ticker, base_ticker)
    preset = companies.get(lookup_key)

    # Tier 2: Check company name against aliases and curated names
    if not preset:
        clean_name = _normalize_key(company_name)
        name_upper = company_name.upper()
        for alias_k, target_k in aliases.items():
            if len(alias_k) >= 3 and (alias_k == clean_name or alias_k in name_upper.split()):
                preset = companies.get(target_k)
                break

    if not preset:
        name_upper = company_name.upper()
        for key, item in companies.items():
            brand_name_upper = item["name"].upper()
            if (len(key) >= 4 and key in name_upper) or brand_name_upper in name_upper or name_upper in brand_name_upper:
                preset = item
                break

    if preset:
        primary = _ensure_wcag_aa(preset["primary"], min_ratio=4.5)
        secondary = _ensure_wcag_aa(preset["secondary"], min_ratio=4.0)
        accent = _ensure_wcag_aa(preset["accent"], min_ratio=3.5)
        label = f"{preset['name']} Palette"
    elif suggested_primary:
        raw_p = _clean_hex(suggested_primary, DEFAULT_THEME["primary"])
        raw_s = _clean_hex(suggested_secondary, DEFAULT_THEME["secondary"])
        raw_a = _clean_hex(suggested_accent, DEFAULT_THEME["accent"])
        primary = _ensure_wcag_aa(raw_p, min_ratio=5.0)
        secondary = _ensure_wcag_aa(raw_s, min_ratio=4.5)
        accent = _ensure_wcag_aa(raw_a, min_ratio=3.5)
        label = f"{company_name} Brand Palette"
    else:
        sector_lower = sector.lower()
        sec_preset = next((v for k, v in sector_defaults.items() if k in sector_lower), DEFAULT_THEME)
        primary = sec_preset["primary"]
        secondary = sec_preset["secondary"]
        accent = sec_preset["accent"]
        label = sec_preset["name"]

    return {
        "name": label,
        "primary": primary,
        "secondary": secondary,
        "accent": accent,
        "surface_tint": _tint_hex(primary, 0.94),
        "secondary_tint": _tint_hex(secondary, 0.92),
        "border": _tint_hex(primary, 0.78),
        "muted_gray": "#8D99AE",
        "positive": "#157F5E",
        "danger": "#B83227",
        "chart_palette": [primary, secondary, accent, "#64748B", "#94A3B8"],
    }