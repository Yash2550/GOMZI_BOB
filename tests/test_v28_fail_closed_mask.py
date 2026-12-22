"""
GOMZI BOB PRO V28.0 — Fail-Closed Mask Safety Regression Test.

Proves `app.generate_mask_with_clipseg()` fails closed with `MASK_REQUIRED`
when precise segmentation fails, instead of silently returning a center 40%x40%
white rectangle mask that destroys unrelated label artwork.
"""

import base64
import io
from unittest.mock import patch

import pytest
from PIL import Image

import app as flask_app


def _sample_data_uri() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (200, 100), (245, 247, 242)).save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def test_v28_generate_mask_fails_closed_by_default():
    with pytest.raises(RuntimeError, match="MASK_REQUIRED"):
        flask_app.generate_mask_with_clipseg("data:image/png;base64,INVALID", "CREATINE")
