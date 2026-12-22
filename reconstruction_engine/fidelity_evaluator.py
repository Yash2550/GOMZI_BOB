"""
Visual Fidelity & Vector Quality Evaluator.
Compares reconstructed label canvas renders against original artwork via SSIM,
pixel color difference, text fidelity, and vector-to-raster ratio.
"""

import io
import cv2
import numpy as np
from PIL import Image

try:
    from skimage.metrics import structural_similarity as compute_ssim
    HAS_SKIMAGE = True
except ImportError:
    HAS_SKIMAGE = False


def evaluate_visual_fidelity(
    original_bytes: bytes,
    rendered_bytes: bytes,
    stats: dict | None = None,
    critical_tokens: list[str] | None = None,
    rendered_text: str | None = None,
) -> dict:
    """
    Visual Verification 2.0:
    1. Checks aspect ratio and dimensions BEFORE any resizing so aspect distortion is never hidden.
    2. Computes global SSIM, 3x1 regional SSIM (left/center/right), Canny edge agreement, PSNR, and RGB delta.
    """
    arr1 = np.frombuffer(original_bytes, np.uint8)
    arr2 = np.frombuffer(rendered_bytes, np.uint8)
    im1 = cv2.imdecode(arr1, cv2.IMREAD_COLOR)
    im2 = cv2.imdecode(arr2, cv2.IMREAD_COLOR)
    if im1 is None or im2 is None:
        return {"ssim": None, "mae": None, "status": "unavailable"}

    h1, w1 = im1.shape[:2]
    h2, w2 = im2.shape[:2]
    ar1 = w1 / max(1.0, float(h1))
    ar2 = w2 / max(1.0, float(h2))
    ar_delta = abs(ar1 - ar2) / max(0.01, ar1)
    aspect_ratio_ok = ar_delta <= 0.08

    if (h2, w2) != (h1, w1):
        im2 = cv2.resize(im2, (w1, h1), interpolation=cv2.INTER_AREA)

    g1 = cv2.cvtColor(im1, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(im2, cv2.COLOR_BGR2GRAY)

    ssim_val = float(compute_ssim(g1, g2)) if HAS_SKIMAGE else 0.0
    mae = float(np.mean(np.abs(im1.astype(np.float32) - im2.astype(np.float32))))
    psnr = float(cv2.PSNR(im1, im2)) if mae > 0.01 else 99.0

    # Canny edge agreement (dilated 1px for minor subpixel AA tolerance)
    e1 = cv2.Canny(g1, 60, 160) > 0
    e2 = cv2.Canny(g2, 60, 160) > 0
    kernel = np.ones((3, 3), dtype=np.uint8)
    e1_d = cv2.dilate(e1.astype(np.uint8), kernel, iterations=1) > 0
    e2_d = cv2.dilate(e2.astype(np.uint8), kernel, iterations=1) > 0
    edge_union = int(np.sum(e1 | e2))
    if edge_union == 0:
        edge_agreement = 1.0
    else:
        edge_hits = int(np.sum((e1 & e2_d) | (e2 & e1_d)))
        edge_agreement = float(edge_hits) / float(edge_union)

    # Grid 3x1 (Left, Center, Right) regional fidelity check
    thirds = [(0, w1 // 3, "left"), (w1 // 3, (2 * w1) // 3, "center"), ((2 * w1) // 3, w1, "right")]
    region_ssim = {}
    for x0, x1, name in thirds:
        if HAS_SKIMAGE and (x1 - x0) >= 16:
            region_ssim[name] = round(float(compute_ssim(g1[:, x0:x1], g2[:, x0:x1])), 3)

    min_region_ssim = min(region_ssim.values()) if region_ssim else ssim_val
    missing_critical_fields: list[str] = []
    if critical_tokens:
        haystack = (rendered_text or "").lower()
        for tok in critical_tokens:
            if tok and tok.lower() not in haystack:
                missing_critical_fields.append(tok)

    passed = (
        aspect_ratio_ok
        and not missing_critical_fields
        and ssim_val >= 0.85
        and min_region_ssim >= 0.75
        and edge_agreement >= 0.55
    )
    if missing_critical_fields:
        status = "missing_critical_content"
    elif not aspect_ratio_ok:
        status = "aspect_ratio_mismatch"
    elif passed:
        status = "good"
    else:
        status = "review_recommended"

    return {
        "ssim": round(ssim_val, 4),
        "min_region_ssim": round(float(min_region_ssim), 4),
        "edge_agreement": round(float(edge_agreement), 4),
        "aspect_ratio_orig": round(ar1, 4),
        "aspect_ratio_rendered": round(ar2, 4),
        "aspect_ratio_ok": aspect_ratio_ok,
        "missing_critical_fields": missing_critical_fields,
        "psnr_db": round(psnr, 2),
        "mean_rgb_delta": round(mae, 2),
        "region_ssim": region_ssim,
        "editable_objects": (stats or {}).get("text_objects", 0) + (stats or {}).get("vector_objects", 0),
        "retained_rasters": (stats or {}).get("retained_rasters", 0),
        "status": status,
    }
