"""
GOMZI BOB PRO V26.0 — Universal Coordinate Matrix Round-Trip & Pixel-Lock Tests.
"""

import numpy as np
import pytest

from services.documents.coordinate_engine import (
    Transform2D,
    mm_to_pt,
    mm_to_px,
    pt_to_mm,
    px_to_mm,
)
from services.editing.text_edit_router import restore_local_background


def test_transform2d_nested_round_trip_with_rotate_skew_reflect():
    # Nested composition: translate -> rotate -> skew -> reflect -> scale
    t = (
        Transform2D.translate(125.5, -40.25)
        .compose(Transform2D.rotate_deg(37.5))
        .compose(Transform2D.skew_deg(12.0, -5.0))
        .compose(Transform2D.reflect_x())
        .compose(Transform2D.scale(1.75, 0.85))
    )
    inv = t.inverse()
    for pt in [(0.0, 0.0), (10.0, 20.0), (-55.3, 198.7), (1536.0, 512.0)]:
        fx, fy = t.forward(*pt)
        rx, ry = inv.forward(fx, fy)
        assert rx == pytest.approx(pt[0], abs=1e-9)
        assert ry == pytest.approx(pt[1], abs=1e-9)


def test_transform2d_rejects_singular_matrix():
    with pytest.raises(ValueError):
        Transform2D.scale(0.0, 2.0).inverse()


def test_unit_conversions_round_trip():
    assert px_to_mm(mm_to_px(70.0, dpi=300.0), dpi=300.0) == pytest.approx(70.0, abs=1e-9)
    assert pt_to_mm(mm_to_pt(110.0)) == pytest.approx(110.0, abs=1e-9)
    assert round(mm_to_px(70.0, dpi=300.0)) == 827
    assert round(mm_to_px(110.0, dpi=300.0)) == 1299


def test_v26_exact_outside_mask_pixel_lock_on_textured_gradient():
    # Gradient/textured background forces OpenCV TELEA inpainting path
    rng = np.random.default_rng(42)
    img = rng.integers(80, 220, size=(60, 80, 3), dtype=np.uint8)
    mask = np.zeros((60, 80), dtype=bool)
    mask[20:35, 25:55] = True

    res = restore_local_background(img, mask)
    out = res["restored_rgb"]
    assert res["method"] == "opencv_telea_inpaint"
    assert np.array_equal(out[~mask], img[~mask])
