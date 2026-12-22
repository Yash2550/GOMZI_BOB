"""
GOMZI BOB PRO V22.0 — Painting-Order, Editability Inspector & Pixel-Locked Tests.
"""

import io
from pathlib import Path

import numpy as np
import pymupdf
import pytest

from reconstruction_engine.v22_document_pipeline import (
    classify_editability,
    inspect_document,
    parse_pdf_scene,
    parse_svg_scene,
    run_five_stage_validation,
    validate_local_edit,
)


def _build_layered_pdf() -> bytes:
    """Create a 1-page PDF with background rect, then text on top, then zero-opacity overlay."""
    pdf = pymupdf.open()
    page = pdf.new_page(width=200, height=100)
    # 1. Background rectangle
    page.draw_rect(pymupdf.Rect(10, 10, 190, 90), color=(0.1, 0.2, 0.3), fill=(0.9, 0.9, 0.8))
    # 2. Live text on top
    page.insert_text((30, 55), "GOMZI V22", fontsize=16, fontname="helv", color=(0.1, 0.1, 0.1))
    # 3. Transparent overlay rect (opacity=0.0 must be preserved)
    page.draw_rect(pymupdf.Rect(15, 15, 60, 40), color=None, fill=(1.0, 0.0, 0.0), fill_opacity=0.0)
    data = pdf.tobytes()
    pdf.close()
    return data


def test_v22_pdf_scene_preserves_paint_order_and_zero_opacity():
    raw = _build_layered_pdf()
    info = inspect_document(raw, "layered.pdf")
    assert info["format"] == "pdf"
    assert info["recommended_engine"] == "pymupdf_bboxlog"

    doc = parse_pdf_scene(raw, filename="layered.pdf")
    assert len(doc.pages) == 1
    objs = doc.pages[0].objects
    orders = [o.paint_order for o in objs]
    assert orders == sorted(orders)

    texts = [o for o in objs if o.object_type == "text"]
    assert any("GOMZI V22" in (t.text or "") for t in texts)
    assert any(o.opacity == 0.0 for o in objs if o.object_type == "path")

    inspector = classify_editability(doc)
    assert inspector["editable_text"] >= 1
    assert inspector["editable_vector_paths"] >= 1
    assert inspector["original_source_preserved"] is True


def test_v22_pixel_locked_local_edit_validator():
    orig = np.full((60, 80, 3), 240, dtype=np.uint8)
    mask = np.zeros((60, 80), dtype=bool)
    mask[20:35, 25:55] = True

    # Valid edit: changes only inside mask
    edited_ok = orig.copy()
    edited_ok[mask] = (10, 20, 30)
    res_ok = validate_local_edit(orig, edited_ok, mask)
    assert res_ok["pixel_locked_valid"] is True
    assert res_ok["outside_changed_pixels"] == 0
    assert res_ok["inside_changed_pixels"] > 0

    # Invalid edit: 1 pixel altered outside protected region
    edited_bad = edited_ok.copy()
    edited_bad[5, 5] = (0, 0, 0)
    res_bad = validate_local_edit(orig, edited_bad, mask)
    assert res_bad["pixel_locked_valid"] is False
    assert res_bad["outside_changed_pixels"] == 1


def test_v22_five_stage_validation_and_svg_inspector(tmp_path: Path):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="70mm" height="110mm" viewBox="0 0 70 110"><rect x="2" y="2" width="66" height="106" fill="#fff"/><text x="10" y="30">CREATINE</text></svg>'
    res = run_five_stage_validation(svg, "sachet.svg", str(tmp_path / "store"))
    assert res["stages"]["1_structural"]["status"] == "PASSED"
    assert res["stages"]["3_editability"]["status"] == "PASSED"
    assert res["stages"]["5_original_integrity"]["status"] == "PASSED"
    # Honest reporting for unexecuted stages
    assert res["stages"]["2_visual"]["status"] == "NOT_EXECUTED"
    assert res["stages"]["4_roundtrip"]["status"] == "NOT_EXECUTED"
    assert res["inspector"]["editable_vector_paths"] >= 1


def test_v22_api_document_inspect_auth_and_payload():
    import app as flask_app

    flask_app.app.config["TESTING"] = True
    prev_csrf = flask_app.app.config.get("WTF_CSRF_ENABLED", True)
    flask_app.app.config["WTF_CSRF_ENABLED"] = False
    try:
        client = flask_app.app.test_client()
        raw_pdf = _build_layered_pdf()

        # Unauthenticated rejected
        r_unauth = client.post(
            "/api/v22/document/inspect",
            data={"file": (io.BytesIO(raw_pdf), "layered.pdf")},
            content_type="multipart/form-data",
        )
        assert r_unauth.status_code in (401, 403)

        # Authenticated customer succeeds
        login_res = client.post(
            "/api/auth/login",
            json={"identifier": "customer@gomzi.local", "password": "customer123"},
        )
        assert login_res.status_code == 200

        r_ok = client.post(
            "/api/v22/document/inspect",
            data={"file": (io.BytesIO(raw_pdf), "layered.pdf")},
            content_type="multipart/form-data",
        )
        assert r_ok.status_code == 200
        body = r_ok.get_json()
        assert body["success"] is True
        assert body["stages"]["5_original_integrity"]["status"] == "PASSED"
        assert body["inspector"]["editable_text"] >= 1
    finally:
        flask_app.app.config["WTF_CSRF_ENABLED"] = prev_csrf
