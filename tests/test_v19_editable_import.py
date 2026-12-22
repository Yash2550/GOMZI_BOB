"""V19.0 Universal Editable SVG & PDF Import Engine Tests."""
import hashlib
import io
import os
import sys

import pytest
from PIL import Image

try:
    import pymupdf as fitz
except ImportError:
    import fitz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app
from services.v19_editable_import_service import (
    inspect_uploaded_artwork,
    parse_pdf_to_canonical_document,
    parse_svg_to_canonical_document,
)


def _sample_editable_svg() -> bytes:
    return b"""<svg xmlns="http://www.w3.org/2000/svg" width="70mm" height="110mm" viewBox="0 0 700 1100">
      <defs>
        <linearGradient id="goldGrad"><stop offset="0%" stop-color="#d4af37"/></linearGradient>
        <clipPath id="bodyClip"><rect x="0" y="0" width="700" height="1100"/></clipPath>
      </defs>
      <g id="frontPanel" style="opacity:0.95" transform="translate(10, 20)">
        <rect id="bgRect" x="0" y="0" width="680" height="1060" fill="url(#goldGrad)" clip-path="url(#bodyClip)"/>
        <path id="accentPath" d="M0,100 L680,100 L680,160 Z" fill="#9BC028"/>
        <text id="titleText" x="50" y="200" font-family="Montserrat" font-size="48" fill="#182410">GOMZI ISOLATE</text>
      </g>
    </svg>"""


def test_v19_svg_preserves_objects_units_groups_styles_and_checksum():
    raw = _sample_editable_svg()
    expected_sha = hashlib.sha256(raw).hexdigest()

    doc = parse_svg_to_canonical_document(raw, filename="sachet_70x110.svg")
    assert doc["schema_version"] == "v19.0"
    assert doc["classification"] == "NATIVE_VECTOR_SVG"
    assert doc["original_sha256"] == expected_sha
    assert doc["pages"][0]["width_mm"] == pytest.approx(70.0, abs=0.05)
    assert doc["pages"][0]["height_mm"] == pytest.approx(110.0, abs=0.05)

    rep = doc["import_report"]
    assert rep["groups"] == 1
    assert rep["vector_objects"] == 2
    assert rep["text_objects"] == 1
    assert rep["original_sha256"] == expected_sha
    assert "goldGrad" in doc["resources"]["gradients"]
    assert "bodyClip" in doc["resources"]["clip_paths"]
    assert "Montserrat" in doc["resources"]["fonts_used"]

    # Verify nested inheritance (parent group opacity + transform preserved on child text)
    objs = doc["pages"][0]["objects"]
    title = next(o for o in objs if o["object_id"] == "titleText")
    assert title["text_content"] == "GOMZI ISOLATE"
    assert title["style"].get("opacity") == "0.95"
    assert "translate(10, 20)" in title["transforms"]


def test_v19_svg_blocks_scripts_events_external_urls_and_xxe():
    malicious = b"""<svg xmlns="http://www.w3.org/2000/svg" width="100px" height="100px">
      <script>alert('xss')</script>
      <foreignObject width="50" height="50"><div/></foreignObject>
      <rect x="0" y="0" width="50" height="50" onload="alert(1)" fill="#000"/>
      <image href="http://evil.example.com/ssrf.png" width="20" height="20"/>
    </svg>"""
    doc = parse_svg_to_canonical_document(malicious, filename="evil.svg")
    blocked = doc["import_report"]["security_blocked"]
    assert len(blocked) >= 4
    assert doc["import_report"]["fidelity_status"] == "VERIFIED_WITH_LIMITATIONS"

    xxe = b"""<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><svg xmlns="http://www.w3.org/2000/svg"/>"""
    with pytest.raises(ValueError, match="XXE"):
        parse_svg_to_canonical_document(xxe, filename="xxe.svg")


def test_v19_pdf_extracts_live_vectors_text_dimensions_and_checksum():
    pdf = fitz.open()
    # 70mm x 110mm in PDF points
    w_pt = 70.0 * 72.0 / 25.4
    h_pt = 110.0 * 72.0 / 25.4
    page = pdf.new_page(width=w_pt, height=h_pt)
    page.draw_rect(fitz.Rect(10, 10, w_pt - 10, h_pt - 10), color=(0.6, 0.75, 0.16), fill=(0.97, 0.98, 0.96), width=2)
    page.insert_text((24, 60), "GOMZI WHEY 1KG", fontsize=14, color=(0.1, 0.14, 0.06))
    raw = pdf.tobytes()
    pdf.close()

    expected_sha = hashlib.sha256(raw).hexdigest()
    doc = parse_pdf_to_canonical_document(raw, filename="label.pdf")

    assert doc["original_sha256"] == expected_sha
    assert doc["page_count"] == 1
    assert doc["pages"][0]["width_mm"] == pytest.approx(70.0, abs=0.2)
    assert doc["pages"][0]["height_mm"] == pytest.approx(110.0, abs=0.2)
    assert doc["import_report"]["vector_objects"] >= 1
    assert doc["import_report"]["text_objects"] >= 1
    texts = [o["text_content"] for o in doc["pages"][0]["objects"] if o["object_type"] == "text"]
    assert any("GOMZI WHEY" in t for t in texts)


def test_v19_pdf_classifies_raster_only_and_encrypted_honestly():
    # Raster-only PDF
    buf = io.BytesIO()
    Image.new("RGB", (200, 300), (200, 160, 70)).save(buf, format="PNG")
    pdf = fitz.open()
    page = pdf.new_page(width=200, height=300)
    page.insert_image(page.rect, stream=buf.getvalue())
    raw_raster = pdf.tobytes()
    pdf.close()

    doc_r = parse_pdf_to_canonical_document(raw_raster, filename="scan.pdf")
    assert doc_r["classification"] == "RASTER_ONLY_PDF"
    assert doc_r["import_report"]["image_objects"] == 1
    assert doc_r["import_report"]["vector_objects"] == 0

    # Encrypted PDF
    pdf2 = fitz.open()
    pdf2.new_page(width=200, height=200)
    raw_enc = pdf2.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    pdf2.close()
    doc_e = parse_pdf_to_canonical_document(raw_enc, filename="locked.pdf")
    assert doc_e["classification"] == "ENCRYPTED_PDF"


def test_v19_api_import_inspect_auth_and_customer_workflow():
    client = app.test_client()
    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        r_unauth = client.post(
            "/api/v19/import/inspect",
            data={"file": (io.BytesIO(_sample_editable_svg()), "sachet.svg")},
            content_type="multipart/form-data",
        )
        assert r_unauth.status_code in (401, 403)

        login_resp = client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
        assert login_resp.status_code == 200

        r_ok = client.post(
            "/api/v19/import/inspect",
            data={"file": (io.BytesIO(_sample_editable_svg()), "sachet.svg"), "mode": "NATIVE_EDITABLE"},
            content_type="multipart/form-data",
        )
        assert r_ok.status_code == 200
        body = r_ok.get_json()
        assert body["success"] is True
        assert body["document"]["classification"] == "NATIVE_VECTOR_SVG"
        assert body["document"]["import_report"]["text_objects"] == 1
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf
