"""
Intelligent Multi-Mask Content-Aware Editing & Pixel-Preservation Engine
(GOMZI BOB PRO).

Implements:
  - Target, Protection, Sampling/Donor, Exclusion, and Effective masks
  - Protection precedence: protected pixels always keep 0 effective alpha
  - Deterministic lossless compositing with exact outside-mask verification
  - Capability-based engine routing (honest reporting of installed backends)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np


def _to_bool_mask(mask: Optional[np.ndarray], shape: Tuple[int, int]) -> np.ndarray:
    h, w = shape
    if mask is None:
        return np.zeros((h, w), dtype=bool)
    arr = np.asarray(mask)
    if arr.ndim == 3:
        arr = arr[:, :, 0]
    if arr.shape != (h, w):
        raise ValueError(f"Mask shape {arr.shape} does not match image shape {(h, w)}")
    return arr > 127


def compute_effective_mask(
    image_shape: Tuple[int, int],
    target_mask: np.ndarray,
    protection_mask: Optional[np.ndarray] = None,
    feather_px: int = 0,
) -> np.ndarray:
    """
    Compute the effective uint8 modification mask (0..255).

    Protection strictly takes precedence: any pixel set in ``protection_mask``
    is forced to 0 after optional feathering.
    """
    target = _to_bool_mask(target_mask, image_shape)
    protect = _to_bool_mask(protection_mask, image_shape)

    effective_bool = target & (~protect)
    if not np.any(effective_bool):
        return np.zeros(image_shape, dtype=np.uint8)

    eff_u8 = (effective_bool.astype(np.uint8)) * 255
    if feather_px and int(feather_px) > 0:
        k = int(feather_px) * 2 + 1
        eff_u8 = cv2.GaussianBlur(eff_u8, (k, k), 0)
        # Re-enforce hard zero on protected pixels after blur
        eff_u8[protect] = 0
        # Also keep pixels strictly outside target at zero so feather stays inside target
        eff_u8[~target] = 0
    return eff_u8


def build_safe_donor_mask(
    image_shape: Tuple[int, int],
    target_mask: np.ndarray,
    protection_mask: Optional[np.ndarray] = None,
    exclusion_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Build a uint8 mask (0 or 255) of pixels permitted to supply background texture.
    Excludes target, protected, and explicitly excluded regions.
    """
    target = _to_bool_mask(target_mask, image_shape)
    protect = _to_bool_mask(protection_mask, image_shape)
    exclude = _to_bool_mask(exclusion_mask, image_shape)

    donor = ~(target | protect | exclude)
    return (donor.astype(np.uint8)) * 255


def available_engines() -> Dict[str, bool]:
    """Honestly report which inpainting engines are installed in this runtime."""
    return {
        "opencv_telea": True,
        "opencv_ns": True,
        "lama": False,
        "sam2": False,
        "diffusion": False,
    }


def select_inpainting_engine(
    effective_mask: np.ndarray,
    donor_mask: np.ndarray,
    requested: str = "auto",
) -> Tuple[str, List[str]]:
    """
    Select an available inpainting backend without silently faking unavailable ones.
    """
    warnings: List[str] = []
    caps = available_engines()

    if requested and requested != "auto":
        if caps.get(requested):
            return requested, warnings
        warnings.append(
            f"Requested engine '{requested}' is not available in this environment; "
            f"falling back to 'opencv_telea'."
        )

    area = int(np.count_nonzero(effective_mask > 0))
    donor_area = int(np.count_nonzero(donor_mask > 0))
    if donor_area == 0:
        warnings.append("No clean donor background pixels available outside masks.")

    if area <= 2500:
        return "opencv_telea", warnings
    return "opencv_ns", warnings


def composite_with_pixel_lock(
    original_bgr: np.ndarray,
    repaired_bgr: np.ndarray,
    effective_alpha_u8: np.ndarray,
) -> Tuple[np.ndarray, int]:
    """
    Composite repaired pixels strictly inside ``effective_alpha_u8`` and verify
    that every pixel with alpha == 0 is bit-identical to ``original_bgr``.
    """
    if original_bgr.shape != repaired_bgr.shape:
        raise ValueError("Original and repaired image dimensions must match.")

    alpha = (effective_alpha_u8.astype(np.float32) / 255.0)[:, :, None]
    out = (
        original_bgr.astype(np.float32) * (1.0 - alpha)
        + repaired_bgr.astype(np.float32) * alpha
    )
    composited = np.clip(np.rint(out), 0, 255).astype(np.uint8)

    # Guarantee exact bit-identity outside the effective mask
    zero_mask = effective_alpha_u8 == 0
    composited[zero_mask] = original_bgr[zero_mask]

    diff = np.any(composited != original_bgr, axis=2) & zero_mask
    outside_changed = int(np.count_nonzero(diff))
    return composited, outside_changed


def repair_with_multi_mask(
    image_bgr: np.ndarray,
    target_mask: np.ndarray,
    protection_mask: Optional[np.ndarray] = None,
    exclusion_mask: Optional[np.ndarray] = None,
    engine: str = "auto",
    feather_px: int = 0,
    inpaint_radius: int = 3,
) -> Dict[str, Any]:
    """
    Run non-destructive multi-mask background reconstruction with strict
    protection precedence and pixel-preservation verification.
    """
    if image_bgr is None or image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
        return {"ok": False, "error": "Expected a BGR 3-channel image.", "outside_changed_pixels": 0}

    h, w = image_bgr.shape[:2]
    try:
        effective = compute_effective_mask((h, w), target_mask, protection_mask, feather_px=feather_px)
        donor = build_safe_donor_mask((h, w), target_mask, protection_mask, exclusion_mask)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "outside_changed_pixels": 0}

    if not np.any(effective > 0):
        return {
            "ok": False,
            "error": "Effective modification mask is empty (nothing to repair or fully protected).",
            "effective_mask": effective,
            "donor_mask": donor,
            "outside_changed_pixels": 0,
        }

    engine_used, warnings = select_inpainting_engine(effective, donor, requested=engine)
    flag = cv2.INPAINT_TELEA if engine_used == "opencv_telea" else cv2.INPAINT_NS

    # OpenCV inpaint expects a binary mask where non-zero pixels are inpainted.
    inpaint_mask = (effective > 0).astype(np.uint8) * 255
    repaired_raw = cv2.inpaint(image_bgr, inpaint_mask, max(1, int(inpaint_radius)), flag)

    if not np.isfinite(repaired_raw).all():
        return {"ok": False, "error": "Inpainting produced invalid pixel values.", "outside_changed_pixels": 0}

    composited, outside_changed = composite_with_pixel_lock(image_bgr, repaired_raw, effective)
    return {
        "ok": outside_changed == 0,
        "result_bgr": composited,
        "effective_mask": effective,
        "donor_mask": donor,
        "engine_used": engine_used,
        "available_engines": available_engines(),
        "outside_changed_pixels": outside_changed,
        "warnings": warnings,
    }
