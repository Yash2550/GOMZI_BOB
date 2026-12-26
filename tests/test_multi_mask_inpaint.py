"""
Tests for reconstruction_engine/multi_mask_inpaint.py.
"""

import cv2
import numpy as np

from reconstruction_engine import multi_mask_inpaint as mmi


def test_protection_takes_precedence_and_zero_outside_changes():
    img = np.full((120, 200, 3), (40, 40, 40), dtype=np.uint8)
    # Draw white "text" inside target area
    cv2.putText(img, "DEMO", (30, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 3)
    # Draw bright green "protected logo" overlapping part of target
    img[40:80, 90:130] = (0, 220, 0)

    target = np.zeros((120, 200), dtype=np.uint8)
    target[35:85, 25:140] = 255

    protect = np.zeros((120, 200), dtype=np.uint8)
    protect[40:80, 90:130] = 255

    res = mmi.repair_with_multi_mask(img, target, protection_mask=protect, feather_px=2)
    assert res["ok"] is True
    assert res["outside_changed_pixels"] == 0
    assert np.array_equal(res["result_bgr"][40:80, 90:130], img[40:80, 90:130])
    assert res["effective_mask"][40:80, 90:130].max() == 0


def test_fully_protected_target_returns_empty_mask_error():
    img = np.full((60, 60, 3), 128, dtype=np.uint8)
    target = np.zeros((60, 60), dtype=np.uint8)
    target[10:30, 10:30] = 255
    protect = target.copy()

    res = mmi.repair_with_multi_mask(img, target, protection_mask=protect)
    assert res["ok"] is False
    assert "empty" in res["error"].lower()
    assert res["outside_changed_pixels"] == 0


def test_donor_mask_excludes_target_protect_and_exclusion():
    shape = (50, 50)
    target = np.zeros(shape, dtype=np.uint8)
    target[0:10, :] = 255
    protect = np.zeros(shape, dtype=np.uint8)
    protect[10:20, :] = 255
    exclude = np.zeros(shape, dtype=np.uint8)
    exclude[20:30, :] = 255

    donor = mmi.build_safe_donor_mask(shape, target, protect, exclude)
    assert donor[0:30, :].max() == 0
    assert donor[30:50, :].min() == 255


def test_unavailable_engine_reports_warning_honestly():
    img = np.full((80, 80, 3), 50, dtype=np.uint8)
    target = np.zeros((80, 80), dtype=np.uint8)
    target[20:40, 20:40] = 255

    res = mmi.repair_with_multi_mask(img, target, engine="lama")
    assert res["ok"] is True
    assert res["engine_used"] == "opencv_telea"
    assert any("lama" in w.lower() for w in res["warnings"])
    assert res["available_engines"]["lama"] is False
