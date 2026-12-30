"""
Label artwork resolution policy (GOMZI BOB PRO).

Two rules live here so that the upload gate and the OCR engine can never
disagree:

1. Upload gate
   Printed label artwork must arrive at Full HD or better. The long side
   must be at least ``GOMZI_MIN_LABEL_LONG_SIDE`` pixels (default 1920).
   4K (3840 px long side) is the recommended and best-quality input.

2. OCR working scale
   Professional and ultra-precision OCR must read the artwork at its native
   resolution. Downscaling Full HD or 4K artwork before detection discards
   the glyph detail that OCR needs. Only the explicit ``fast`` mode may cap
   the working resolution, and only to ``FAST_OCR_MAX_LONG_SIDE``.
   Small artwork is still upscaled, as it was before this policy existed.
"""

from __future__ import annotations

import os
from typing import Any, Dict

DEFAULT_MIN_LABEL_LONG_SIDE = 1920  # Full HD width
RECOMMENDED_LABEL_LONG_SIDE = 3840  # 4K UHD width
FAST_OCR_MAX_LONG_SIDE = 1600.0  # explicit 'fast' mode only
SMALL_ARTWORK_LONG_SIDE = 1000.0  # below this, upscaling is applied

ERROR_CODE_RESOLUTION_TOO_LOW = "RESOLUTION_TOO_LOW"


def enforce_min_resolution() -> bool:
    """Return True only when GOMZI_ENFORCE_LABEL_MIN_RESOLUTION is explicitly enabled."""
    return os.getenv("GOMZI_ENFORCE_LABEL_MIN_RESOLUTION", "").strip().lower() in {"1", "true", "yes", "on"}


def min_label_long_side() -> int:
    """Return the minimum accepted long side in pixels (env-overridable)."""
    raw = os.getenv("GOMZI_MIN_LABEL_LONG_SIDE", "").strip()
    if not raw:
        return DEFAULT_MIN_LABEL_LONG_SIDE
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MIN_LABEL_LONG_SIDE
    return value if value > 0 else DEFAULT_MIN_LABEL_LONG_SIDE


def check_label_resolution(width: int, height: int) -> Dict[str, Any]:
    """
    Evaluate whether an uploaded label image meets the minimum resolution.

    Returns a dict with:
      ok              bool
      code            error code when not ok, else None
      level           'too_small' | 'full_hd' | 'uhd_4k'
      width, height   input dimensions
      min_long_side   the active minimum
      message         human-readable explanation
    """
    w = int(width)
    h = int(height)
    long_side = max(w, h)
    minimum = min_label_long_side()

    if long_side < minimum:
        return {
            "ok": False,
            "code": ERROR_CODE_RESOLUTION_TOO_LOW,
            "level": "too_small",
            "width": w,
            "height": h,
            "min_long_side": minimum,
            "message": (
                f"Image is {w}x{h} px (below Full HD). Upload accepted — "
                f"Full HD ({minimum} px) or 4K ({RECOMMENDED_LABEL_LONG_SIDE} px) "
                f"is recommended for best print quality."
            ),
        }

    level = "uhd_4k" if long_side >= RECOMMENDED_LABEL_LONG_SIDE else "full_hd"
    return {
        "ok": True,
        "code": None,
        "level": level,
        "width": w,
        "height": h,
        "min_long_side": minimum,
        "message": (
            "4K artwork accepted." if level == "uhd_4k" else "Full HD artwork accepted."
        ),
    }


def ocr_work_scale(width: int, height: int, fast_mode: bool = False) -> float:
    """
    Scale factor applied to the OCR working image.

    * Small artwork (long side < 1000 px): upscale for better glyph resolution,
      using the same limits the tiled EasyOCR runner used before this policy.
    * Large artwork, professional / ultra modes: 1.0 (native resolution, no loss).
    * Large artwork, fast mode: cap the long side at FAST_OCR_MAX_LONG_SIDE.
    """
    long_side = float(max(1, max(int(width), int(height))))

    if long_side < SMALL_ARTWORK_LONG_SIDE:
        max_up = 2.6 if (not fast_mode and long_side < 750.0) else 2.2
        target = 920.0 if fast_mode else 980.0
        return float(min(max_up, max(1.0, target / long_side)))

    if fast_mode:
        return float(min(1.0, FAST_OCR_MAX_LONG_SIDE / long_side))

    return 1.0
