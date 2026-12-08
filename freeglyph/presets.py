"""Built-in style sets and user-saved styles.

A style is just a set of font parameters, so it can be applied to any font
without touching its glyphs.  A *set* is a style plus a starter alphabet
("lower" = the unicase lowercase, "caps" = the tall capitals).
"""
from __future__ import annotations

import json
import os

from .model import FontParams

# Parameter groups, used to apply only part of a style.
GROUPS: dict[str, list[str]] = {
    "Proportions": ["cell_w", "cell_h", "counter_w", "counter_h"],
    "Form": ["round_outer", "round_inner", "chamfer_w", "chamfer_h", "chamfer_in", "corner", "split_gap"],
    "Effects": ["weight", "cell_gap", "outline", "inline", "stripes", "stripe_gap", "stripe_reach",
                "shadow_x", "shadow_y", "shadow_gap"],
    "Slant & spacing": ["slant_v", "slant_h", "tracking"],
}

CATEGORIES = ["Core", "Soft", "Tech", "Speed", "Deco", "Pixel", "Outline", "Stripe", "Shadow", "Stencil"]


def _p(category: str, alphabet: str = "lower", stencil: bool = False, **params) -> dict:
    return {"category": category, "alphabet": alphabet, "stencil": stencil, "params": params}


PRESETS: dict[str, dict] = {
    # ---- Core: proportions only ------------------------------------------
    "Block":      _p("Core", counter_w=160, counter_h=120, tracking=70),
    "Compact":    _p("Core", cell_w=90, cell_h=110, counter_w=60, counter_h=150, round_outer=30, tracking=50),
    "Slab":       _p("Core", cell_w=140, cell_h=70, counter_w=110, counter_h=170, tracking=70),
    "Ribbon":     _p("Core", cell_w=55, cell_h=130, counter_w=300, counter_h=70, tracking=70),
    "Tower":      _p("Core", cell_w=80, cell_h=100, counter_w=80, counter_h=230, tracking=50),
    "Wide":       _p("Core", counter_w=340, counter_h=90, tracking=110),
    "Heavy":      _p("Core", counter_w=45, counter_h=45, tracking=40),
    "Hairline":   _p("Core", cell_w=30, cell_h=30, counter_w=560, counter_h=430, tracking=120),
    "Terminal":   _p("Core", cell_w=70, cell_h=70, counter_w=220, counter_h=170, tracking=80),
    # ---- Soft: rounding ---------------------------------------------------
    "Soft":       _p("Soft", counter_w=70, counter_h=70, round_outer=100, round_inner=100, tracking=50),
    "Bubble":     _p("Soft", counter_w=75, counter_h=75, round_outer=100, round_inner=100, weight=14, tracking=80),
    "Pill":       _p("Soft", counter_w=200, counter_h=130, round_outer=50, tracking=70),
    "Line":       _p("Soft", cell_w=70, cell_h=70, counter_w=250, counter_h=190, round_outer=160, round_inner=40, tracking=80),
    "Loop":       _p("Soft", counter_w=170, counter_h=120, corner=1, round_inner=60, tracking=70),
    "Orbit":      _p("Soft", cell_w=60, cell_h=60, counter_w=300, counter_h=220, corner=1, round_inner=120, tracking=90),
    "Marshmallow": _p("Soft", counter_w=110, counter_h=100, round_outer=60, round_inner=100, weight=20, tracking=100),
    "Capsule":    _p("Soft", cell_w=90, cell_h=90, counter_w=120, counter_h=100, corner=1, round_inner=70, tracking=60),
    # ---- Tech: chamfers and cut corners -----------------------------------
    "Chisel":     _p("Tech", counter_w=110, counter_h=90, chamfer_w=60, chamfer_h=60, tracking=60),
    "Vector":     _p("Tech", counter_w=170, counter_h=110, corner=2, tracking=70),
    "Octa":       _p("Tech", counter_w=150, counter_h=120, chamfer_w=35, chamfer_h=35, chamfer_in=35, tracking=70),
    "Circuit":    _p("Tech", cell_w=50, cell_h=50, counter_w=360, counter_h=260, chamfer_w=100, chamfer_h=100, tracking=100),
    "Armor":      _p("Tech", counter_w=60, counter_h=60, chamfer_w=40, chamfer_h=40, chamfer_in=30, tracking=50),
    "Blade":      _p("Tech", counter_w=130, counter_h=100, chamfer_w=100, tracking=60),
    "Facet":      _p("Tech", counter_w=90, counter_h=80, corner=2, tracking=55),
    "Notch":      _p("Tech", counter_w=130, counter_h=100, chamfer_in=50, tracking=65),
    # ---- Speed: slants ----------------------------------------------------
    "Racer":      _p("Speed", counter_w=120, counter_h=80, chamfer_w=80, slant_v=24, tracking=20),
    "Turbo":      _p("Speed", counter_w=90, counter_h=60, chamfer_w=100, slant_v=30, tracking=10),
    "Drift":      _p("Speed", counter_w=80, counter_h=70, round_outer=100, round_inner=100, slant_v=18, tracking=40),
    "Horizon":    _p("Speed", cell_h=60, counter_w=160, counter_h=90, chamfer_w=60, slant_v=20, tracking=30),
    "Backslant":  _p("Speed", counter_w=150, counter_h=120, slant_v=-14, tracking=70),
    "Ramp":       _p("Speed", counter_w=140, counter_h=110, slant_h=8, tracking=70),
    "Velocity":   _p("Speed", counter_w=80, counter_h=60, slant_v=24, stripes=5, stripe_gap=35, stripe_reach=55, tracking=30),
    # ---- Deco: tall capitals ---------------------------------------------
    "Deco":       _p("Deco", "caps", cell_w=70, cell_h=70, counter_w=260, counter_h=150, tracking=90),
    "Marquee":    _p("Deco", "caps", counter_w=160, counter_h=110, inline=14, tracking=80),
    "Monument":   _p("Deco", "caps", counter_w=70, counter_h=70, tracking=50),
    "Gatsby":     _p("Deco", "caps", cell_w=45, cell_h=45, counter_w=420, counter_h=260, corner=1, tracking=110),
    "Poster":     _p("Deco", "caps", cell_w=140, cell_h=70, counter_w=90, counter_h=150, tracking=60),
    "Cathedral":  _p("Deco", "caps", cell_w=80, cell_h=80, counter_w=90, counter_h=260, chamfer_w=50, chamfer_h=50, tracking=50),
    "Bauhaus":    _p("Deco", "caps", counter_w=150, counter_h=100, corner=1, tracking=70),
    # ---- Pixel: gaps between cells ---------------------------------------
    "Pixel":      _p("Pixel", counter_w=100, counter_h=100, cell_gap=14, tracking=90),
    "Dot Matrix": _p("Pixel", counter_w=100, counter_h=100, cell_gap=22, round_outer=100, tracking=90),
    "LED":        _p("Pixel", counter_w=100, counter_h=100, cell_gap=16, chamfer_w=30, chamfer_h=30, slant_v=8, tracking=80),
    "Mosaic":     _p("Pixel", counter_w=160, counter_h=120, cell_gap=8, round_outer=20, tracking=70),
    "Bead":       _p("Pixel", counter_w=160, counter_h=120, cell_gap=12, round_outer=100, tracking=80),
    # ---- Outline / inline -------------------------------------------------
    "Outline":    _p("Outline", counter_w=160, counter_h=120, outline=16, tracking=80),
    "Neon":       _p("Outline", counter_w=120, counter_h=100, round_outer=100, round_inner=100, outline=12, tracking=80),
    "Inline":     _p("Outline", counter_w=140, counter_h=110, inline=16, tracking=70),
    "Tube":       _p("Outline", counter_w=170, counter_h=120, corner=1, outline=14, tracking=80),
    "Blueprint":  _p("Outline", "caps", cell_w=80, cell_h=80, counter_w=200, counter_h=130, outline=8, tracking=80),
    # ---- Stripe -----------------------------------------------------------
    "Scanline":   _p("Stripe", counter_w=120, counter_h=100, stripes=9, stripe_gap=30, tracking=70),
    "Sunset":     _p("Stripe", counter_w=70, counter_h=70, round_outer=60, stripes=6, stripe_gap=40, stripe_reach=50, tracking=50),
    "Vent":       _p("Stripe", "caps", counter_w=80, counter_h=70, stripes=12, stripe_gap=22, tracking=60),
    # ---- Shadow -----------------------------------------------------------
    "Shadow":     _p("Shadow", counter_w=160, counter_h=120, shadow_x=34, shadow_y=-34, shadow_gap=12, tracking=110),
    "Echo":       _p("Shadow", counter_w=110, counter_h=100, shadow_x=50, shadow_gap=14, tracking=120),
    "Lift":       _p("Shadow", "caps", counter_w=90, counter_h=80, shadow_x=22, shadow_y=-22, shadow_gap=10, tracking=90),
    # ---- Stencil: sets that come with cuts --------------------------------
    "Stencil":    _p("Stencil", stencil=True, counter_w=140, counter_h=110, split_gap=18, tracking=70),
    "Crate":      _p("Stencil", "caps", stencil=True, counter_w=110, counter_h=90, split_gap=22, chamfer_w=20, chamfer_h=20, tracking=60),
    "Fusion":     _p("Stencil", stencil=True, counter_w=90, counter_h=70, split_gap=16, chamfer_w=50, tracking=50),
}


def full_params(params: dict) -> dict:
    """A style with every parameter present (missing ones take their default)."""
    out = FontParams().to_json()
    for k, v in params.items():
        if k in out:
            out[k] = float(v)
    return out


def apply_style(target: FontParams, params: dict, groups: list[str] | None = None) -> None:
    """Set `target` to the style, limited to the named parameter groups (all when None)."""
    full = full_params(params)
    names = list(GROUPS) if groups is None else groups
    for g in names:
        for key in GROUPS.get(g, []):
            setattr(target, key, full[key])


# --------------------------------------------------------------------------
# User styles
# --------------------------------------------------------------------------
def _user_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "FreeGlyph")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "styles.json")


def load_user_styles() -> dict[str, dict]:
    try:
        with open(_user_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        return {str(k): full_params(v) for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        return {}


def save_user_styles(styles: dict[str, dict]) -> None:
    tmp = _user_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(styles, fh, indent=1)
    os.replace(tmp, _user_path())
