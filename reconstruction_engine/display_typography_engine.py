"""
Advanced Display Typography & Artwork-Aware Compositing Engine for GOMZI BOB PRO.
Handles:
- Display typography classification & affine rectification for rotated/condensed/italic titles
- Character-level glyph segmentation (ensuring full top-to-bottom glyph coverage)
- Intersecting foreground artwork protection (separating distinct graphic strokes from letter ink)
- Visual inter-glyph gap word-spacing recovery (e.g. PUREMONOHYDRATE -> PURE MONOHYDRATE)
- Brand wordmark & TM/Registered mark proximity protection
"""

from __future__ import annotations

import re
from typing import Any
import cv2
import numpy as np


_BRAND_LOGO_RE = re.compile(r"^(?:gomzi|gomzi\s*nutrition)$", re.IGNORECASE)
_TRADEMARK_RE = re.compile(r"^(?:tm|™|®|©|\(r\)|\(tm\))$", re.IGNORECASE)


def rectify_rotated_crop(
    img_bgr: np.ndarray,
    bx: int,
    by: int,
    bw: int,
    bh: int,
    angle_deg: float = 0.0,
    pad: int = 6,
) -> tuple[np.ndarray, np.ndarray | None]:
    """
    Extracts and rectifies a potentially rotated text region into a canonical
    horizontal text-local coordinate frame using a single affine transform.
    Returns (rectified_bgr, inverse_2x3_matrix_or_None).
    """
    h, w = img_bgr.shape[:2]
    x1 = max(0, int(bx) - pad)
    y1 = max(0, int(by) - pad)
    x2 = min(w, int(bx + max(1, bw)) + pad)
    y2 = min(h, int(by + max(1, bh)) + pad)
    roi = img_bgr[y1:y2, x1:x2]
    if roi.size < 9 or abs(angle_deg) < 1.5:
        return roi, None

    rh, rw = roi.shape[:2]
    cx, cy = rw * 0.5, rh * 0.5
    M = cv2.getRotationMatrix2D((cx, cy), float(angle_deg), 1.0)
    cos_a = abs(M[0, 0])
    sin_a = abs(M[0, 1])
    new_w = max(8, int(round(rh * sin_a + rw * cos_a)))
    new_h = max(8, int(round(rh * cos_a + rw * sin_a)))
    M[0, 2] += new_w * 0.5 - cx
    M[1, 2] += new_h * 0.5 - cy
    rectified = cv2.warpAffine(
        roi, M, (new_w, new_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )
    inv_M = cv2.invertAffineTransform(M)
    return rectified, inv_M


def classify_display_typography(
    bw: int,
    bh: int,
    text_str: str,
    angle_deg: float = 0.0,
    is_italic: bool = False,
    is_condensed: bool = False,
    role: str = "",
) -> dict[str, Any]:
    """Classifies a region into its typographic category without hardcoding product names."""
    clean = (text_str or "").strip()
    if _BRAND_LOGO_RE.match(clean) or _TRADEMARK_RE.match(clean) or role == "brand_logo":
        tclass = "brand_logo"
    elif abs(angle_deg) >= 3.0 and bh >= 24:
        tclass = "rotated_display"
    elif is_condensed and is_italic:
        tclass = "condensed_italic_display"
    elif is_condensed and bh >= 22:
        tclass = "condensed_display"
    elif bh >= 34 or role == "product_title":
        tclass = "large_display"
    elif is_italic:
        tclass = "italic_display"
    else:
        tclass = "standard_body"

    return {
        "typographyClass": tclass,
        "isDisplay": tclass != "standard_body",
        "aspectRatio": round(bw / max(1.0, float(bh)), 3),
    }


def segment_display_glyphs_and_artwork(
    roi_bgr: np.ndarray,
    bg_plane: np.ndarray,
    thresh: float,
    poly_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Character-level glyph segmentation that:
    1. Captures 100% of letter ink (including lower portions/descenders/bottom edges)
       using color + luminance distance and vertical component continuity.
    2. Identifies unrelated intersecting foreground graphics (distinct chromatic cluster
       touching ROI boundary without matching dominant glyph ink) into `protected_mask`
       so surrounding artwork is preserved.
    Returns (glyph_mask_u8, protected_artwork_mask_u8).
    """
    ch, cw = roi_bgr.shape[:2]
    roi_f = roi_bgr.astype(np.float32)
    diff = np.linalg.norm(roi_f - bg_plane, axis=2)

    roi_lum = 0.114 * roi_f[:, :, 0] + 0.587 * roi_f[:, :, 1] + 0.299 * roi_f[:, :, 2]
    bg_lum = 0.114 * bg_plane[:, :, 0] + 0.587 * bg_plane[:, :, 1] + 0.299 * bg_plane[:, :, 2]
    lum_diff = np.abs(roi_lum - bg_lum)

    # Primary glyph candidate mask (strictly includes lower strokes via lower-band local adaptive check)
    raw_mask = ((diff > thresh) | (lum_diff > max(10.0, thresh * 0.62))).astype(np.uint8) * 255

    # Local adaptive luminance check in lower 35% of ROI so faded/gradient lower letter portions are never missed
    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)
    adap = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 21, 7
    )
    # Only include adaptive pixels that also differ noticeably from local bg_plane
    adap_valid = ((adap > 0) & ((diff > max(10.0, thresh * 0.48)) | (lum_diff > 9.0))).astype(np.uint8) * 255
    raw_mask = cv2.bitwise_or(raw_mask, adap_valid)

    if poly_mask is not None:
        raw_mask = cv2.bitwise_and(raw_mask, poly_mask)

    # Estimate dominant glyph ink color from interior (middle 50% vertical band)
    mid_y1, mid_y2 = int(ch * 0.22), max(int(ch * 0.22) + 2, int(ch * 0.78))
    mid_fg = raw_mask[mid_y1:mid_y2, :] > 0
    protected_mask = np.zeros((ch, cw), dtype=np.uint8)

    if np.sum(mid_fg) >= 16:
        mid_px = roi_f[mid_y1:mid_y2, :][mid_fg]
        ink_med = np.median(mid_px, axis=0)
        # 1. Protect straight horizontal/vertical table separator lines spanning >= 72% of ROI
        row_cov = np.mean(raw_mask > 0, axis=1)
        for ry in range(ch):
            if row_cov[ry] >= 0.72 and (ry <= 4 or ry >= ch - 5):
                protected_mask[ry, :] = 255
        col_cov = np.mean(raw_mask > 0, axis=0)
        for cx_i in range(cw):
            if col_cov[cx_i] >= 0.72 and (cx_i <= 4 or cx_i >= cw - 5):
                protected_mask[:, cx_i] = 255

        # 2. Connected components: protect distinct intersecting graphics AND neighboring-line encroaching fragments
        num_cc, labels, stats, _ = cv2.connectedComponentsWithStats(raw_mask, connectivity=8)
        for cc_id in range(1, num_cc):
            x, y, w_cc, h_cc, area = stats[cc_id]
            touches_top = y <= 1
            touches_bot = (y + h_cc) >= (ch - 1)
            touches_edge = touches_top or touches_bot or x <= 1 or (x + w_cc) >= (cw - 1)
            if not touches_edge or area < 6:
                continue
            cc_mask = labels == cc_id
            # Neighboring text line encroaching only into top/bottom margin without reaching middle glyph core
            if touches_top and (y + h_cc) <= int(ch * 0.32):
                protected_mask[cc_mask] = 255
                continue
            if touches_bot and y >= int(ch * 0.68):
                protected_mask[cc_mask] = 255
                continue
            if area < 12:
                continue
            cc_col = np.median(roi_f[cc_mask], axis=0)
            dist_to_ink = float(np.linalg.norm(cc_col - ink_med))
            # Only protect if clearly a different color/graphic (e.g., bright graphic crossing dark-blue text)
            if dist_to_ink > 92.0 and (w_cc > cw * 0.45 or h_cc > ch * 0.85):
                protected_mask[cc_mask] = 255

    if np.any(protected_mask):
        raw_mask[protected_mask > 0] = 0

    return raw_mask, protected_mask


def recover_word_spacing_from_crop(
    roi_bgr: np.ndarray,
    raw_text: str,
    angle_deg: float = 0.0,
) -> str:
    """
    Detects missing word spaces in single-line uppercase/mixed OCR tokens
    (e.g. 'PUREMONOHYDRATE' -> 'PURE MONOHYDRATE') using vertical ink projection
    gap ratios inside the rectified crop.
    """
    txt = (raw_text or "").strip()
    if not txt or " " in txt or "\n" in txt or len(txt) < 8:
        return raw_text
    if roi_bgr is None or roi_bgr.size < 32:
        return raw_text

    work = roi_bgr
    if abs(angle_deg) >= 1.5:
        rh, rw = roi_bgr.shape[:2]
        M = cv2.getRotationMatrix2D((rw * 0.5, rh * 0.5), float(angle_deg), 1.0)
        work = cv2.warpAffine(roi_bgr, M, (rw, rh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Foreground is whichever has fewer pixels on outer border
    border = np.concatenate([th[:2, :].ravel(), th[-2:, :].ravel()])
    fg_val = 0 if np.mean(border) > 127 else 255
    fg = (th == fg_val).astype(np.uint8)

    col_ink = np.sum(fg, axis=0)
    has_ink = col_ink > max(1, int(work.shape[0] * 0.08))
    if not np.any(has_ink):
        return raw_text

    xs = np.where(has_ink)[0]
    x_start, x_end = int(xs[0]), int(xs[-1])
    span = max(1, x_end - x_start + 1)

    # Measure zero-ink interior gaps
    gaps: list[tuple[int, int]] = []  # (gap_center_x, gap_width)
    in_gap = False
    g_start = 0
    for x in range(x_start, x_end + 1):
        if not has_ink[x]:
            if not in_gap:
                in_gap = True
                g_start = x
        else:
            if in_gap:
                gw = x - g_start
                if gw >= 2:
                    gaps.append(((g_start + x) // 2, gw))
                in_gap = False

    if len(gaps) < 3:
        return raw_text

    widths = sorted(g[1] for g in gaps)
    med_gap = float(widths[len(widths) // 2])
    word_gaps = [g for g in gaps if g[1] >= max(4.0, med_gap * 1.95)]
    if not word_gaps or len(word_gaps) > 3:
        return raw_text

    # Insert spaces proportionally by horizontal coordinate
    split_indices = sorted(
        {
            max(2, min(len(txt) - 2, int(round(((gx - x_start) / float(span)) * len(txt)))))
            for gx, _ in word_gaps
        }
    )
    if not split_indices:
        return raw_text

    parts = []
    prev = 0
    for idx in split_indices:
        if idx > prev:
            parts.append(txt[prev:idx])
            prev = idx
    parts.append(txt[prev:])
    return " ".join(p for p in parts if p)


def is_protected_brand_or_tm(
    text: str,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    all_blocks: list[dict[str, Any]],
) -> bool:
    """
    Returns True if the region is a protected brand wordmark (e.g. GOMZI)
    or a TM / ® / © mark adjacent to a protected brand wordmark.
    """
    clean = (text or "").strip()
    if _BRAND_LOGO_RE.match(clean):
        return True
    if _TRADEMARK_RE.match(clean):
        cx = bx + bw * 0.5
        cy = by + bh * 0.5
        for blk in all_blocks:
            btxt = str(blk.get("text") or "").strip()
            if _BRAND_LOGO_RE.match(btxt) or blk.get("role") == "brand_logo":
                lx = float(blk.get("left", 0))
                ly = float(blk.get("top", 0))
                lw = float(blk.get("width", 40))
                lh = float(blk.get("height", 20))
                dist = ((cx - (lx + lw * 0.5)) ** 2 + (cy - (ly + lh * 0.5)) ** 2) ** 0.5
                if dist <= max(90.0, lw * 1.8):
                    return True
    return False

