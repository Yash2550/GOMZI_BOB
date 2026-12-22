"""
Regression tests for every defect identified in the GOMZI_BOB GitHub repository audit:
1. Installed font resolution (DejaVu Sans / Arial) via font_matcher.get_ttf_path_for_studio_font
2. Editable SVG preserves numeric fontWeight (e.g. 800), letter-spacing (charSpacing), and opacity=0
3. Outlined SVG generates non-empty glyph <path> curves
4. ocr_router falls back from failed RapidOCR -> PaddleOCR / EasyOCR and reports status='failed' when all fail
"""
from __future__ import annotations

import os
import sys
import numpy as np
from lxml import etree

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def test_font_matcher_resolves_dejavu_sans_or_arial():
    from reconstruction_engine.font_matcher import get_ttf_path_for_studio_font

    p_arial = get_ttf_path_for_studio_font("Arial", bold=True)
    assert p_arial and os.path.isfile(p_arial), f"Expected Arial TTF, got {p_arial}"

    p_dejavu = get_ttf_path_for_studio_font("DejaVu Sans", bold=False)
    # Matplotlib ships DejaVuSans.ttf in venv; if present it must resolve directly to DejaVuSans
    if p_dejavu and "dejavu" in os.path.basename(p_dejavu).lower():
        assert os.path.isfile(p_dejavu)


def test_vector_exporter_preserves_weight_spacing_zero_opacity_and_outlines():
    from reconstruction_engine.vector_exporter import build_coreldraw_svg

    scene = {
        "width": 800,
        "height": 300,
        "objects": [
            {
                "type": "textbox",
                "text": "IGNITE PRO",
                "left": 60,
                "top": 50,
                "width": 320,
                "height": 60,
                "fontFamily": "Arial",
                "fontSize": 40,
                "fontWeight": 800,
                "charSpacing": 150,
                "fill": "#182410",
                "opacity": 1.0,
            },
            {
                "type": "rect",
                "left": 10,
                "top": 10,
                "width": 100,
                "height": 40,
                "fill": "#9BC028",
                "opacity": 0,
            },
        ],
    }

    svg_edit = build_coreldraw_svg(scene, width_mm=160, height_mm=60, outline_text=False)
    root = etree.fromstring(svg_edit)
    ns = {"svg": "http://www.w3.org/2000/svg"}
    texts = root.xpath("//svg:text", namespaces=ns)
    rects = [r for r in root.xpath("//svg:rect", namespaces=ns) if r.get("id") != "Artboard_Backdrop"]
    assert len(texts) == 1
    assert texts[0].get("font-weight") == "800", texts[0].attrib
    assert texts[0].get("letter-spacing") == "6.00px", texts[0].attrib
    assert len(rects) == 1 and float(rects[0].get("opacity", "1")) == 0.0, rects[0].attrib

    svg_out = build_coreldraw_svg(scene, width_mm=160, height_mm=60, outline_text=True)
    root_out = etree.fromstring(svg_out)
    paths = root_out.xpath("//svg:g[@data-outlined-text]/svg:path", namespaces=ns)
    assert len(paths) >= 1 and len(paths[0].get("d", "")) > 20, "Outlined SVG must emit non-empty glyph paths"


def test_ocr_router_fallback_and_explicit_failure_status(monkeypatch):
    from reconstruction_engine import ocr_router

    img = np.full((120, 320, 3), 245, dtype=np.uint8)

    # 1. RapidOCR fails -> falls back to PaddleOCR when available
    monkeypatch.setattr(ocr_router, "detect_available_ocr_engines", lambda: {
        "rapidocr": True, "paddleocr": True, "easyocr": False, "tesseract": False, "tesseract_langs": []
    })
    monkeypatch.setattr(ocr_router, "_run_rapidocr", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("rapid fail")))
    monkeypatch.setattr(ocr_router, "_run_paddleocr", lambda *a, **kw: [
        ocr_router.normalize_ocr_item("CREATINE", 10, 10, 100, 24, engine="paddleocr", rec_conf=0.92)
    ])
    res1 = ocr_router.route_and_fuse_ocr(img, mode="professional")
    assert res1["status"] == "ok" and res1["items"][0]["text"] == "CREATINE"
    assert "paddleocr" in res1["engines_used"] and len(res1["errors"]) == 1

    # 2. All engines fail -> status == 'failed', never silent ok
    monkeypatch.setattr(ocr_router, "_run_paddleocr", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("paddle fail")))
    res2 = ocr_router.route_and_fuse_ocr(img, mode="professional")
    assert res2["status"] == "failed" and len(res2["items"]) == 0 and len(res2["errors"]) == 2
