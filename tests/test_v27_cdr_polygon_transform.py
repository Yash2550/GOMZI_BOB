"""
GOMZI BOB PRO V27.0 — Rotated OCR Polygon Transform & Font-Size Regression Test.

Proves `cdr_import_engine.convert_artwork_to_editable_fabric()` preserves true
polygon angle and derives fontSize from true edge height instead of an inflated
axis-aligned bounding box (fixes the rotated-text explosion class of defect).
"""

import io
import math
from unittest.mock import patch

import numpy as np
from PIL import Image

import cdr_import_engine


def _make_png_bytes(w: int = 900, h: int = 400) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (245, 247, 242)).save(buf, format="PNG")
    return buf.getvalue()


def _rotated_rect_poly(x0: float, y0: float, w: float, h: float, angle_deg: float):
    rad = math.radians(angle_deg)
    ux, uy = math.cos(rad), math.sin(rad)
    vx, vy = -math.sin(rad), math.cos(rad)
    return [
        [x0, y0],
        [x0 + ux * w, y0 + uy * w],
        [x0 + ux * w + vx * h, y0 + uy * w + vy * h],
        [x0 + vx * h, y0 + vy * h],
    ]


def test_v27_rotated_text_polygon_preserves_angle_and_true_font_size():
    poly_45 = _rotated_rect_poly(200.0, 100.0, w=180.0, h=30.0, angle_deg=45.0)
    # Axis-aligned height would be ~148 px; true edge height is 30 px!

    class _FakeReader:
        def readtext(self, _img):
            return [(poly_45, "ISOLATE", 0.96)]

    with patch.object(cdr_import_engine, "get_easyocr_reader", return_value=_FakeReader()):
        result = cdr_import_engine.convert_artwork_to_editable_fabric(_make_png_bytes(900, 400))

    assert result["text_count"] == 1
    text_objs = [o for o in result["fabric_json"]["objects"] if o.get("type") == "textbox"]
    assert len(text_objs) == 1
    tb = text_objs[0]

    assert tb["text"] == "ISOLATE"
    assert abs(tb["angle"] - 45.0) < 0.2
    assert tb["scaleX"] == 1.0 and tb["scaleY"] == 1.0
    # True edge height 30 * 0.88 = 26 px (NOT ~130 px from axis-aligned bbox!)
    assert 24 <= tb["fontSize"] <= 28, f"Inflated fontSize detected: {tb['fontSize']}"
    assert len(tb["source_polygon"]) == 4
