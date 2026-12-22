"""
GOMZI BOB PRO V25.0 — Universal Text Editing Router & Pixel-Locked Restorer.

Routes every text edit across the entire application according to its actual
object editability type (never runs raster inpainting on native vector text,
never hardcodes any brand/label/product coordinates).
"""

from __future__ import annotations

from typing import Any, Dict, Tuple

import cv2
import numpy as np


def route_text_edit(editability_type: str) -> Dict[str, Any]:
    """Select the appropriate non-destructive editing pipeline for a text object."""
    norm = (editability_type or "").strip().upper()
    if norm in ("NATIVE_EDITABLE", "CDR_NATIVE"):
        return {"strategy": "native_cdr_command", "uses_inpainting": False, "requires_review": False}
    if norm in ("TEXT_EDITABLE", "SVG_LIVE_TEXT", "PDF_LIVE_TEXT"):
        return {"strategy": "native_vector_text_patch", "uses_inpainting": False, "requires_review": False}
    if norm in ("OUTLINED_TEXT", "PATH_EDITABLE"):
        return {"strategy": "preserve_curves_or_reconstruct", "uses_inpainting": False, "requires_review": True}
    if norm in ("OCR_RECONSTRUCTABLE", "RASTER_TEXT", "IMAGE_EDITABLE"):
        return {"strategy": "pixel_locked_raster_replace", "uses_inpainting": True, "requires_review": True}
    return {"strategy": "protected_read_only", "uses_inpainting": False, "requires_review": True}


def build_pixel_locked_glyph_mask(
    image_rgb: np.ndarray,
    bbox: Tuple[int, int, int, int],
    pad_px: int = 2,
) -> np.ndarray:
    """
    Build a tight boolean glyph mask inside `bbox = (x0, y0, x1, y1)`.
    Detects foreground text pixels relative to the border ring median colour so
    surrounding artwork outside the mask remains strictly untouched.
    """
    h, w = image_rgb.shape[:2]
    x0 = max(0, int(bbox[0]))
    y0 = max(0, int(bbox[1]))
    x1 = min(w, int(bbox[2]))
    y1 = min(h, int(bbox[3]))
    mask = np.zeros((h, w), dtype=bool)
    if x1 <= x0 or y1 <= y0:
        return mask

    roi = image_rgb[y0:y1, x0:x1].astype(np.float32)
    # Estimate local background from the 1px border ring inside the ROI
    ring_pixels = np.concatenate(
        [roi[0, :, :], roi[-1, :, :], roi[:, 0, :], roi[:, -1, :]],
        axis=0,
    )
    bg_med = np.median(ring_pixels, axis=0)
    dist = np.linalg.norm(roi - bg_med, axis=2)
    fg = dist > 28.0
    if not np.any(fg):
        # Fallback to slightly inset box if ROI contrast is flat
        mask[y0:y1, x0:x1] = True
        return mask

    fg_u8 = (fg.astype(np.uint8) * 255)
    if pad_px > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (pad_px * 2 + 1, pad_px * 2 + 1))
        fg_u8 = cv2.dilate(fg_u8, k, iterations=1)
    mask[y0:y1, x0:x1] = fg_u8 > 0
    return mask


def classify_local_background(image_rgb: np.ndarray, mask: np.ndarray) -> str:
    """Classify unmasked border ring around `mask` as solid_color, gradient, or complex_texture."""
    mask_u8 = mask.astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    ring = (cv2.dilate(mask_u8, k, iterations=1) > 0) & (~mask)
    if not np.any(ring):
        return "solid_color"
    ring_px = image_rgb[ring].astype(np.float32)
    std_mean = float(np.mean(np.std(ring_px, axis=0)))
    if std_mean < 6.0:
        return "solid_color"
    if std_mean < 22.0:
        return "gradient"
    return "complex_texture"


def restore_local_background(image_rgb: np.ndarray, mask: np.ndarray) -> Dict[str, Any]:
    """
    Restore ONLY pixels where `mask == True`. Every pixel outside `mask` is
    guaranteed byte-identical to `image_rgb`.
    """
    bg_type = classify_local_background(image_rgb, mask)
    out = image_rgb.copy()
    mask_u8 = mask.astype(np.uint8) * 255

    if bg_type == "solid_color":
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        ring = (cv2.dilate(mask_u8, k, iterations=1) > 0) & (~mask)
        fill_color = np.median(image_rgb[ring], axis=0).astype(np.uint8) if np.any(ring) else np.array([255, 255, 255], dtype=np.uint8)
        out[mask] = fill_color
        method = "deterministic_solid_fill"
    else:
        inpainted = cv2.inpaint(image_rgb, mask_u8, inpaintRadius=3, flags=cv2.INPAINT_TELEA)
        out[mask] = inpainted[mask]
        method = "opencv_telea_inpaint"

    # V26 strict post-process invariant: guarantee exact byte equality outside allowed mask
    outside = ~mask
    if np.any(outside):
        out[outside] = image_rgb[outside]
        if not np.array_equal(out[outside], image_rgb[outside]):
            raise RuntimeError("Outside-mask pixel lock invariant violated")

    return {"restored_rgb": out, "background_type": bg_type, "method": method}


def check_old_text_residue(
    before_rgb: np.ndarray,
    restored_rgb: np.ndarray,
    mask: np.ndarray,
) -> Dict[str, Any]:
    """
    Detect un-erased old glyph fragments inside `mask` by comparing restored
    pixels against the local unmasked background median.
    """
    mask_u8 = mask.astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    ring = (cv2.dilate(mask_u8, k, iterations=1) > 0) & (~mask)
    if not np.any(ring) or not np.any(mask):
        return {"residue_detected": False, "residue_ratio": 0.0}
    bg_med = np.median(before_rgb[ring].astype(np.float32), axis=0)
    dist_after = np.linalg.norm(restored_rgb[mask].astype(np.float32) - bg_med, axis=1)
    residue_ratio = float(np.mean(dist_after > 25.0))
    return {
        "residue_detected": residue_ratio > 0.15,
        "residue_ratio": round(residue_ratio, 4),
    }
