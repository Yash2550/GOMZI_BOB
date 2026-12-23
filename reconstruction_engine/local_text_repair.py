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
    polygon: Any = None,
) -> Dict[str, Any]:
    """
    Creates a local transparent PNG repair patch covering ONLY [left, top, width, height]
    (+ pad_px) so surrounding artwork pixels remain 100% untouched.
    Uses 2D linear gradient plane fitting + tight glyph-only masking to prevent visible
    rectangular patches and eliminate ghost text remnants on gradient backgrounds.
    """
    with Image.open(io.BytesIO(image_bytes)) as pim:
        rgb = pim.convert("RGB")
        img_w, img_h = rgb.size
        img_bgr = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)

    eff_pad = min(max(2, int(pad_px)), max(2, int(round(max(1, height) * 0.18))))
    x1 = max(0, int(left) - eff_pad)
    y1 = max(0, int(top) - eff_pad)
    x2 = min(img_w, int(left + width) + eff_pad)
    y2 = min(img_h, int(top + height) + eff_pad)
    cw, ch = x2 - x1, y2 - y1
    if cw < 4 or ch < 4:
        raise ValueError("Invalid text region dimensions for local repair.")

    roi = img_bgr[y1:y2, x1:x2].copy()

    # Sample outer 2px border with strict banner-edge outlier rejection (never bleed beige across a red banner!)
    border_mask = np.zeros((ch, cw), dtype=bool)
    border_mask[:2, :] = True
    border_mask[-2:, :] = True
    border_mask[:, :2] = True
    border_mask[:, -2:] = True
    by_idx, bx_idx = np.where(border_mask)
    border_px = roi[by_idx, bx_idx].astype(np.float32)
    med_bgr = np.median(border_px, axis=0)
    b_dist = np.linalg.norm(border_px - med_bgr, axis=1)
    inlier = b_dist <= min(28.0, max(14.0, float(np.percentile(b_dist, 70)) * 1.35))
    if np.sum(inlier) < 8:
        inlier = b_dist <= max(20.0, float(np.percentile(b_dist, 75)) * 1.5)
    if np.sum(inlier) < 8:
        inlier = np.ones(len(border_px), dtype=bool)

    A = np.column_stack([
        bx_idx[inlier].astype(np.float32),
        by_idx[inlier].astype(np.float32),
        np.ones(int(np.sum(inlier)), dtype=np.float32),
    ])

    yy, xx = np.mgrid[0:ch, 0:cw].astype(np.float32)
    bg_plane = np.zeros_like(roi, dtype=np.float32)
    for ch_i in range(3):
        vals = border_px[inlier, ch_i]
        coeffs, _, _, _ = np.linalg.lstsq(A, vals, rcond=None)
        bg_plane[:, :, ch_i] = np.clip(coeffs[0] * xx + coeffs[1] * yy + coeffs[2], 0.0, 255.0)

    bg_std = float(np.mean(np.std(border_px[inlier], axis=0)))

    # Otsu + floor threshold on color + luminance distance from local background (prevents ghosting on thin/small glyphs)
    diff = np.linalg.norm(roi.astype(np.float32) - bg_plane, axis=2)
    roi_lum = 0.114 * roi[:, :, 0].astype(np.float32) + 0.587 * roi[:, :, 1].astype(np.float32) + 0.299 * roi[:, :, 2].astype(np.float32)
    bg_lum = 0.114 * bg_plane[:, :, 0] + 0.587 * bg_plane[:, :, 1] + 0.299 * bg_plane[:, :, 2]
    lum_diff = np.abs(roi_lum - bg_lum)
    diff_u8 = np.clip(diff, 0, 255).astype(np.uint8)
    otsu_t, _ = cv2.threshold(diff_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thresh = max(14.0, min(float(otsu_t) * 0.72, float(np.percentile(diff, 85)) * 0.60))

    poly_mask = None
    if isinstance(polygon, list) and len(polygon) >= 3:
        poly_local = np.array([[int(p[0]) - x1, int(p[1]) - y1] for p in polygon], dtype=np.int32)
        poly_mask = np.zeros((ch, cw), dtype=np.uint8)
        cv2.fillPoly(poly_mask, [poly_local], 255)
        poly_mask = cv2.dilate(poly_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)), iterations=1)

    from reconstruction_engine.display_typography_engine import segment_display_glyphs_and_artwork
    glyph_mask, protected_artwork_mask = segment_display_glyphs_and_artwork(
        roi, bg_plane, thresh, poly_mask=poly_mask
    )

    # Protect 1px outer border
    glyph_mask[:1, :] = 0
    glyph_mask[-1:, :] = 0
    glyph_mask[:, :1] = 0
    glyph_mask[:, -1:] = 0

    # Dilate to cover anti-aliased glyph fringes without bleeding into neighboring table rows
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    dil_iters = 1 if height <= 24 else 2
    inpaint_mask = cv2.dilate(glyph_mask, kernel, iterations=dil_iters)
    if np.any(protected_artwork_mask):
        inpaint_mask[protected_artwork_mask > 0] = 0

    if poly_mask is not None:
        # Confine dilated glyphs to the actual selection, even for rotated text.
        selection = np.zeros_like(inpaint_mask)
        cv2.fillPoly(selection, [poly_local], 255)
        inpaint_mask[selection == 0] = 0
    if not np.any(inpaint_mask):
        return {"success": False, "error": "No removable glyphs detected. Refine the selection."}

    # A rotated box can have unrelated artwork along all four crop borders.
    light_stock = False
    if poly_mask is not None:
        rim = cv2.subtract(selection, cv2.erode(selection, np.ones((7, 7), np.uint8)))
        samples = roi[rim > 0]
        if len(samples) >= 32:
            paper = np.percentile(samples, 75, axis=0)
            near = np.linalg.norm(roi.astype(np.float32) - paper, axis=2) < 24
            if (paper.min() > 205 and near[rim > 0].mean() > .40
                    and near[selection > 0].mean() > .30):
                light_stock = True
                bg_plane[:] = paper
                bg_std = min(bg_std, 3.)
    if light_stock or (bg_std < 12.0 and float(np.max(b_dist[inlier])) < 26.0):
        repaired_bgr = roi.copy()
        rng = np.random.default_rng(42)
        grain = rng.normal(0.0, min(2.4, max(0.3, bg_std * 0.55)), bg_plane.shape).astype(np.float32)
        plane_u8 = np.clip(bg_plane + grain, 0, 255).astype(np.uint8)
        repaired_bgr[inpaint_mask > 0] = plane_u8[inpaint_mask > 0]
        confidence = 0.85 if light_stock else 0.95
        method = "local_gradient_plane_fill"
    else:
        repaired_bgr = cv2.inpaint(roi, inpaint_mask, 5, cv2.INPAINT_TELEA)
        confidence = max(0.60, min(0.92, 0.90 - (bg_std / 120.0)))
        method = "local_opencv_telea"

    # Glyph-only feathered alpha mask (ZERO opaque rectangle painting over surrounding artwork!)
    alpha = cv2.GaussianBlur(inpaint_mask, (5, 5), 1.0)
    alpha[inpaint_mask > 0] = 255
    alpha[protected_artwork_mask > 0] = 0
    if poly_mask is not None:
        alpha[selection == 0] = 0
    alpha[:2, :] = 0
    alpha[-2:, :] = 0
    alpha[:, :2] = 0
    alpha[:, -2:] = 0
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
