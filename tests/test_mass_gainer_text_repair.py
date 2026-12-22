"""
Regression tests for diagonal/gradient text detection, rotation recovery,
local gradient-plane background reconstruction, and zero-change no-op guards
(e.g., red MASS GAINER diagonal label workflow).
"""
import base64
import io
import math
import os
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from reconstruction_engine.ocr_router import normalize_ocr_item
from reconstruction_engine.local_text_repair import repair_local_text_region


def _make_diagonal_red_gradient_label(w=420, h=220, angle_deg=-15.0):
    """Create a synthetic red-gradient label with diagonal white 'MASS GAINER' text."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # Smooth 2D red gradient (dark crimson top-left -> bright red bottom-right)
    r = np.clip(150.0 + 75.0 * (xx / w) + 25.0 * (yy / h), 0, 255)
    g = np.clip(18.0 + 22.0 * (xx / w) + 10.0 * (yy / h), 0, 255)
    b = np.clip(22.0 + 18.0 * (xx / w) + 12.0 * (yy / h), 0, 255)
    bg = np.stack([b, g, r], axis=-1).astype(np.uint8)

    # Render diagonal text on a transparent layer and composite onto bg
    txt_layer = np.zeros((h, w, 3), dtype=np.uint8)
    mask_layer = np.zeros((h, w), dtype=np.uint8)
    cv2.putText(
        mask_layer,
        "MASS GAINER",
        (75, 130),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.05,
        255,
        3,
        cv2.LINE_AA,
    )
    rot_mat = cv2.getRotationMatrix2D((w * 0.5, h * 0.5), -angle_deg, 1.0)
    rot_mask = cv2.warpAffine(mask_layer, rot_mat, (w, h), flags=cv2.INTER_LINEAR)
    txt_layer[:] = (255, 255, 255)

    alpha = (rot_mask.astype(np.float32) / 255.0)[..., None]
    composited = np.clip(bg.astype(np.float32) * (1.0 - alpha) + txt_layer.astype(np.float32) * alpha, 0, 255).astype(np.uint8)

    # Compute 4-corner polygon for the rotated text region
    ys, xs = np.where(rot_mask > 20)
    rect = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
    box = cv2.boxPoints(rect)
    # Order points: top-left, top-right, bottom-right, bottom-left
    s = box.sum(axis=1)
    diff = np.diff(box, axis=1).reshape(-1)
    tl = box[np.argmin(s)]
    br = box[np.argmax(s)]
    tr = box[np.argmin(diff)]
    bl = box[np.argmax(diff)]
    polygon = [[int(round(p[0])), int(round(p[1]))] for p in (tl, tr, br, bl)]

    return bg, composited, polygon, rot_mask


def test_normalize_ocr_item_recovers_diagonal_angle_and_oriented_height():
    # Simulate a 200x36 text line rotated by -15 degrees
    theta = math.radians(-15.0)
    w, h = 200.0, 36.0
    cx, cy = 210.0, 110.0
    dx_w, dy_w = (w * 0.5) * math.cos(theta), (w * 0.5) * math.sin(theta)
    dx_h, dy_h = -(h * 0.5) * math.sin(theta), (h * 0.5) * math.cos(theta)

    p0 = [int(round(cx - dx_w - dx_h)), int(round(cy - dy_w - dy_h))]
    p1 = [int(round(cx + dx_w - dx_h)), int(round(cy + dy_w - dy_h))]
    p2 = [int(round(cx + dx_w + dx_h)), int(round(cy + dy_w + dy_h))]
    p3 = [int(round(cx - dx_w + dx_h)), int(round(cy - dy_w + dy_h))]
    polygon = [p0, p1, p2, p3]

    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    aabb_left, aabb_top = min(xs), min(ys)
    aabb_w = max(xs) - aabb_left
    aabb_h = max(ys) - aabb_top

    item = normalize_ocr_item(
        text="MASS GAINER",
        left=aabb_left,
        top=aabb_top,
        width=aabb_w,
        height=aabb_h,
        engine="easyocr",
        rec_conf=0.95,
        polygon=polygon,
    )

    assert abs(item["angle"] - (-15.0)) <= 0.6
    assert abs(item["rotation"] - (-15.0)) <= 0.6
    # Oriented height must match ~36px, NOT the ~86px axis-aligned bounding box height
    assert 33 <= item["oriented_height"] <= 39
    assert item["oriented_height"] < aabb_h * 0.65
    assert 195 <= item["oriented_width"] <= 205


def test_repair_local_text_region_preserves_gradient_and_outside_pixels():
    bg_bgr, comp_bgr, polygon, _ = _make_diagonal_red_gradient_label(angle_deg=-15.0)
    comp_rgb = cv2.cvtColor(comp_bgr, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(comp_rgb).save(buf, format="PNG")
    raw_bytes = buf.getvalue()

    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    left, top = min(xs), min(ys)
    width = max(xs) - left
    height = max(ys) - top

    res = repair_local_text_region(
        raw_bytes,
        left=left,
        top=top,
        width=width,
        height=height,
        pad_px=4,
        polygon=polygon,
    )
    assert res["success"] is True
    assert res["method"] in ("local_gradient_plane_fill", "local_opencv_telea")

    patch_b64 = res["patch_data_url"].split(",", 1)[1]
    patch_rgba = np.array(Image.open(io.BytesIO(base64.b64decode(patch_b64))).convert("RGBA"))
    pl, pt, pw, ph = res["patch_left"], res["patch_top"], res["patch_width"], res["patch_height"]
    assert patch_rgba.shape[:2] == (ph, pw)

    # Composite patch onto original image
    out_rgb = comp_rgb.copy()
    alpha = (patch_rgba[:, :, 3:4].astype(np.float32) / 255.0)
    roi = out_rgb[pt:pt + ph, pl:pl + pw].astype(np.float32)
    out_rgb[pt:pt + ph, pl:pl + pw] = np.clip(
        roi * (1.0 - alpha) + patch_rgba[:, :, :3].astype(np.float32) * alpha, 0, 255
    ).astype(np.uint8)

    # 1. Pixels strictly outside the authorized patch box MUST be 100% identical
    outside_mask = np.ones(comp_rgb.shape[:2], dtype=bool)
    outside_mask[pt:pt + ph, pl:pl + pw] = False
    assert np.array_equal(out_rgb[outside_mask], comp_rgb[outside_mask])

    # 2. Gradient reconstruction inside the patch box should closely match clean bg
    bg_rgb = cv2.cvtColor(bg_bgr, cv2.COLOR_BGR2RGB)
    diff = np.abs(out_rgb[pt:pt + ph, pl:pl + pw].astype(np.float32) - bg_rgb[pt:pt + ph, pl:pl + pw].astype(np.float32))
    assert float(np.mean(diff)) < 4.5, f"Mean gradient reconstruction error too high: {np.mean(diff):.2f}"


def test_repair_text_region_api_accepts_polygon():
    from app import app

    _, comp_bgr, polygon, _ = _make_diagonal_red_gradient_label(angle_deg=-15.0)
    comp_rgb = cv2.cvtColor(comp_bgr, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(comp_rgb).save(buf, format="PNG")
    b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    payload = {
        "image_data": b64,
        "left": min(xs),
        "top": min(ys),
        "width": max(xs) - min(xs),
        "height": max(ys) - min(ys),
        "pad_px": 4,
        "polygon": polygon,
    }
    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        with app.test_client() as client:
            login_resp = client.post(
                "/api/auth/login",
                json={"identifier": "admin@123", "password": "admin123"},
            )
            assert login_resp.status_code == 200
            resp = client.post("/api/canva/repair-text-region", json=payload)
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["success"] is True
            assert data["method"] in ("local_gradient_plane_fill", "local_opencv_telea")
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf


def test_studio_core_has_noop_apply_and_angle_preservation():
    js_path = os.path.join(ROOT, "static", "js", "studio_core.js")
    with open(js_path, "r", encoding="utf-8") as f:
        src = f.read()
    assert "styleUnchanged" in src
    assert (
        "angle: nextProps.angle ?? meta.angle ?? meta.rotation ?? 0" in src
        or ("const origAngle = meta.angle || meta.rotation || 0;" in src and "angle: nextAngle" in src)
    )
    assert "polygon: meta.polygon || null" in src
