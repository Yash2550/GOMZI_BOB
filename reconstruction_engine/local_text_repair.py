"""
Local Pixel-Locked Text-Region Repair & Lossless Pixel Integrity Verification.

Never modifies pixels outside the user-authorized edit region:
  - Builds a tight glyph mask only inside the selected text crop
  - Recovers background locally (border median / gradient / Telea inpaint)
  - Emits a local transparent RGBA PNG patch covering ONLY the edited box
  - Verifies lossless PNG pixel integrity outside authorized edit boxes
"""
from __future__ import annotations

import base64
import hashlib
import io
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image


def repair_local_text_region(
    image_bytes: bytes,
    left: int,
    top: int,
    width: int,
    height: int,
    pad_px: int = 4,
) -> Dict[str, Any]:
    """
    Creates a local transparent PNG repair patch covering ONLY [left, top, width, height]
    (+ pad_px) so surrounding artwork pixels remain 100% untouched.
    """
    with Image.open(io.BytesIO(image_bytes)) as pim:
        rgb = pim.convert("RGB")
        img_w, img_h = rgb.size
        img_bgr = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)

    x1 = max(0, int(left) - pad_px)
    y1 = max(0, int(top) - pad_px)
    x2 = min(img_w, int(left + width) + pad_px)
    y2 = min(img_h, int(top + height) + pad_px)
    cw, ch = x2 - x1, y2 - y1
    if cw < 4 or ch < 4:
        raise ValueError("Invalid text region dimensions for local repair.")

    roi = img_bgr[y1:y2, x1:x2].copy()
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

    # Sample outer 2px border of the crop to estimate local background
    border_px = np.concatenate(
        [
            roi[:2, :].reshape(-1, 3),
            roi[-2:, :].reshape(-1, 3),
            roi[:, :2].reshape(-1, 3),
            roi[:, -2:].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_med = np.median(border_px, axis=0)
    bg_std = float(np.mean(np.std(border_px, axis=0)))

    # Tight glyph mask: pixels differing significantly from border background
    diff = np.linalg.norm(roi.astype(np.float32) - bg_med.astype(np.float32), axis=2)
    thresh = max(18.0, float(np.percentile(diff, 62)) * 0.85)
    glyph_mask = (diff > thresh).astype(np.uint8) * 255

    # Keep mask strictly inside inner region (protect 1px outer border)
    glyph_mask[:1, :] = 0
    glyph_mask[-1:, :] = 0
    glyph_mask[:, :1] = 0
    glyph_mask[:, -1:] = 0

    # Dilate 1-2px to cover anti-aliased glyph fringes
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    inpaint_mask = cv2.dilate(glyph_mask, kernel, iterations=1)

    if bg_std < 8.0:
        # Uniform solid background: clean border-median fill inside glyph mask
        repaired_bgr = roi.copy()
        repaired_bgr[inpaint_mask > 0] = bg_med.astype(np.uint8)
        confidence = 0.94
        method = "local_solid_fill"
    else:
        # Gradient/textured background: local Telea inpainting inside glyph mask only
        repaired_bgr = cv2.inpaint(roi, inpaint_mask, 3, cv2.INPAINT_TELEA)
        confidence = max(0.55, min(0.90, 0.88 - (bg_std / 120.0)))
        method = "local_opencv_telea"

    # Build RGBA patch: opaque only where repaired or inside inner box, feathered 1px edge
    alpha = np.full((ch, cw), 255, dtype=np.uint8)
    alpha[0, :] = 0
    alpha[-1, :] = 0
    alpha[:, 0] = 0
    alpha[:, -1] = 0
    repaired_rgb = cv2.cvtColor(repaired_bgr, cv2.COLOR_BGR2RGB)
    rgba = np.dstack([repaired_rgb, alpha])

    out_io = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(out_io, format="PNG")
    patch_b64 = "data:image/png;base64," + base64.b64encode(out_io.getvalue()).decode("ascii")

    return {
        "success": True,
        "patch_data_url": patch_b64,
        "patch_left": x1,
        "patch_top": y1,
        "patch_width": cw,
        "patch_height": ch,
        "method": method,
        "confidence": round(confidence, 3),
        "low_confidence": confidence < 0.70,
    }


def verify_pixel_integrity(
    orig_png_bytes: bytes,
    edited_png_bytes: bytes,
    authorized_boxes: List[Tuple[int, int, int, int]],
    tolerance: int = 2,
) -> Dict[str, Any]:
    """
    Lossless PNG pixel comparison verifying that pixels outside `authorized_boxes`
    remain unchanged (within `tolerance` for anti-aliasing).
    """
    with Image.open(io.BytesIO(orig_png_bytes)) as im1, Image.open(io.BytesIO(edited_png_bytes)) as im2:
        a = np.array(im1.convert("RGB"), dtype=np.int16)
        b = np.array(im2.convert("RGB").resize(im1.size, Image.Resampling.NEAREST), dtype=np.int16)

    h, w = a.shape[:2]
    auth_mask = np.zeros((h, w), dtype=bool)
    for bx, by, bw, bh in authorized_boxes:
        x1 = max(0, int(bx))
        y1 = max(0, int(by))
        x2 = min(w, int(bx + bw))
        y2 = min(h, int(by + bh))
        auth_mask[y1:y2, x1:x2] = True

    diff_max = np.max(np.abs(a - b), axis=2)
    changed = diff_max > tolerance
    outside_changed = int(np.sum(changed & (~auth_mask)))
    outside_total = int(np.sum(~auth_mask))
    outside_diff_pct = (outside_changed / max(1, outside_total)) * 100.0

    return {
        "orig_sha256": hashlib.sha256(orig_png_bytes).hexdigest(),
        "edited_sha256": hashlib.sha256(edited_png_bytes).hexdigest(),
        "total_pixels": int(w * h),
        "outside_total_pixels": outside_total,
        "outside_changed_pixels": outside_changed,
        "outside_diff_pct": round(outside_diff_pct, 4),
        "integrity_passed": outside_changed == 0,
    }
