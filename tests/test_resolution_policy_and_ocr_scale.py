"""
Regression tests for label resolution policy (v29).

Covers:
  - Full HD minimum on label upload (rejects below 1920 px long side)
  - 4K accepted and reported as uhd_4k
  - Env override GOMZI_MIN_LABEL_LONG_SIDE
  - OCR working scale: native for professional/ultra on large art,
    capped only for fast mode, upscaling preserved for small art
  - Tiled EasyOCR runner reads 4K artwork without a downscale
  - Upload endpoint returns 422 RESOLUTION_TOO_LOW for low-res files

No EasyOCR model is loaded: the reader is replaced by a recording fake.
"""

import io

import numpy as np
import pytest
from PIL import Image

from reconstruction_engine import resolution_policy as rp


def _png_bytes(width: int, height: int) -> bytes:
    im = Image.new("RGB", (width, height), (240, 240, 240))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _clear_min_env(monkeypatch):
    monkeypatch.delenv("GOMZI_MIN_LABEL_LONG_SIDE", raising=False)


# ---------------------------------------------------------------------------
# Upload resolution policy
# ---------------------------------------------------------------------------

def test_rejects_artwork_below_full_hd():
    r = rp.check_label_resolution(1600, 496)
    assert r["ok"] is False
    assert r["code"] == "RESOLUTION_TOO_LOW"
    assert r["level"] == "too_small"
    assert r["min_long_side"] == 1920


def test_accepts_full_hd_as_full_hd():
    r = rp.check_label_resolution(1920, 1080)
    assert r["ok"] is True
    assert r["level"] == "full_hd"


def test_accepts_4k_and_reports_uhd():
    r = rp.check_label_resolution(3840, 2160)
    assert r["ok"] is True
    assert r["level"] == "uhd_4k"


def test_portrait_uses_long_side():
    # 1080 wide, 1920 tall is Full HD portrait and must be accepted.
    assert rp.check_label_resolution(1080, 1920)["ok"] is True


def test_env_override_lowers_minimum(monkeypatch):
    monkeypatch.setenv("GOMZI_MIN_LABEL_LONG_SIDE", "1000")
    assert rp.check_label_resolution(1600, 496)["ok"] is True


def test_invalid_env_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("GOMZI_MIN_LABEL_LONG_SIDE", "not-a-number")
    assert rp.min_label_long_side() == rp.DEFAULT_MIN_LABEL_LONG_SIDE


# ---------------------------------------------------------------------------
# OCR working-scale policy
# ---------------------------------------------------------------------------

def test_large_artwork_is_native_for_professional_mode():
    assert rp.ocr_work_scale(3840, 2160, fast_mode=False) == 1.0
    assert rp.ocr_work_scale(1920, 1080, fast_mode=False) == 1.0


def test_fast_mode_caps_large_artwork():
    scale = rp.ocr_work_scale(3840, 2160, fast_mode=True)
    assert scale == pytest.approx(rp.FAST_OCR_MAX_LONG_SIDE / 3840.0)
    assert 3840 * scale <= rp.FAST_OCR_MAX_LONG_SIDE + 1e-6


def test_small_artwork_is_still_upscaled():
    assert rp.ocr_work_scale(540, 180, fast_mode=False) > 1.0


def test_small_artwork_upscale_matches_legacy_limits():
    # Legacy behaviour: target 980 px, max upscale 2.6 for long side < 750 (non-fast).
    assert rp.ocr_work_scale(540, 180, fast_mode=False) == pytest.approx(min(2.6, 980 / 540))
    assert rp.ocr_work_scale(900, 300, fast_mode=False) == pytest.approx(min(2.2, 980 / 900))


# ---------------------------------------------------------------------------
# Tiled EasyOCR runner: no downscale of native-resolution artwork
# ---------------------------------------------------------------------------

class _RecordingReader:
    def __init__(self):
        self.shapes = []

    def readtext(self, img, **kwargs):
        self.shapes.append(img.shape[:2])
        return []


def test_tiled_runner_reads_4k_at_native_resolution(monkeypatch):
    from reconstruction_engine import hybrid_ocr_layout as hol

    reader = _RecordingReader()
    monkeypatch.setattr(hol, "get_easyocr_reader", lambda: reader)

    img = np.full((2160, 3840, 3), 240, dtype=np.uint8)
    hol._run_tiled_easyocr(img, fast_mode=False)

    assert reader.shapes, "EasyOCR reader was never called"
    first_h, first_w = reader.shapes[0]
    assert (first_h, first_w) == (2160, 3840), (
        f"Pass 1 downscaled native 4K artwork to {first_w}x{first_h}"
    )


def test_tiled_runner_fast_mode_caps_working_image(monkeypatch):
    from reconstruction_engine import hybrid_ocr_layout as hol

    reader = _RecordingReader()
    monkeypatch.setattr(hol, "get_easyocr_reader", lambda: reader)

    img = np.full((2160, 3840, 3), 240, dtype=np.uint8)
    hol._run_tiled_easyocr(img, fast_mode=True)

    first_h, first_w = reader.shapes[0]
    assert max(first_h, first_w) <= int(rp.FAST_OCR_MAX_LONG_SIDE) + 1


# ---------------------------------------------------------------------------
# Upload endpoint behaviour
# ---------------------------------------------------------------------------

def test_upload_endpoint_warns_by_default_and_enforces_when_opted_in(monkeypatch):
    import app as app_module

    flask_app = app_module.app
    previous_csrf = flask_app.config.get("WTF_CSRF_ENABLED", True)
    flask_app.config["WTF_CSRF_ENABLED"] = False
    try:
        client = flask_app.test_client()
        login = client.post(
            "/api/auth/login",
            json={"identifier": "customer@gomzi.local", "password": "customer123"},
        )
        assert login.status_code == 200, "seeded customer login failed"

        # Default: accept low-res image with warning instead of blocking.
        monkeypatch.delenv("GOMZI_ENFORCE_LABEL_MIN_RESOLUTION", raising=False)
        low_ok = client.post(
            "/api/canva/upload-image",
            data={"image": (io.BytesIO(_png_bytes(800, 600)), "logo.png")},
            content_type="multipart/form-data",
        )
        assert low_ok.status_code == 200
        low_body = low_ok.get_json()
        assert low_body["success"] is True
        assert low_body["below_full_hd"] is True
        assert low_body["resolution_warning"]

        # Opt-in enforcement: 422 RESOLUTION_TOO_LOW below minimum.
        monkeypatch.setenv("GOMZI_ENFORCE_LABEL_MIN_RESOLUTION", "1")
        low = client.post(
            "/api/canva/upload-image",
            data={"image": (io.BytesIO(_png_bytes(1600, 496)), "low_res.png")},
            content_type="multipart/form-data",
        )
        assert low.status_code == 422
        body = low.get_json()
        assert body["success"] is False
        assert body["error_code"] == "RESOLUTION_TOO_LOW"
        assert body["width"] == 1600 and body["height"] == 496

        fhd = client.post(
            "/api/canva/upload-image",
            data={"image": (io.BytesIO(_png_bytes(1920, 1080)), "full_hd.png")},
            content_type="multipart/form-data",
        )
        assert fhd.status_code == 200
        ok_body = fhd.get_json()
        assert ok_body["success"] is True
        assert ok_body["resolution_level"] == "full_hd"
        assert ok_body["below_full_hd"] is False
        assert ok_body["resolution_warning"] is None
    finally:
        flask_app.config["WTF_CSRF_ENABLED"] = previous_csrf
