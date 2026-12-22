"""V20.0 Regression Tests for Confirmed Source-Code Defects (PDF-07, PDF-08, PDF-09, CDR-01, CDR-02, CDR-05)."""
import ast
import os
import sys

try:
    import pymupdf as fitz
except ImportError:
    import fitz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from reconstruction_engine.smart_importer import import_native_pdf_or_ai


def test_v20_pdf_08_two_vectors_without_images_stays_native_vector():
    """PDF-08: A PDF with 1-2 pure vector shapes and zero raster images must NOT be classified as Flattened Raster PDF."""
    pdf = fitz.open()
    page = pdf.new_page(width=200, height=200)
    page.draw_rect(fitz.Rect(20, 20, 180, 180), color=(0.2, 0.3, 0.4), fill=(0.9, 0.95, 0.8), width=2)
    raw = pdf.tobytes()
    pdf.close()

    res = import_native_pdf_or_ai(raw, filename="logo_single_rect.pdf")
    assert res["success"] is True
    assert res["native_vector_mode"] is True
    assert res["needs_hybrid_reconstruction"] is False
    assert res["stats"]["vector_objects"] == 1
    assert res["stats"]["image_extraction_errors"] == 0


def test_v20_pdf_09_zero_opacity_not_overwritten_by_or_fallback():
    """PDF-09: Vector opacity 0.0 must be preserved as 0.0, not turned into 1.0 by `or` fallback."""
    pdf = fitz.open()
    page = pdf.new_page(width=200, height=200)
    page.draw_rect(fitz.Rect(10, 10, 100, 100), fill=(1, 0, 0), fill_opacity=0.0)
    raw = pdf.tobytes()
    pdf.close()

    res = import_native_pdf_or_ai(raw, filename="transparent_vec.pdf")
    vecs = [o for o in res["raw_objects"] if o.get("type") == "svg_path_raw"]
    assert len(vecs) >= 1
    assert vecs[0]["opacity"] == 0.0


def test_v20_coreldraw_bridge_implements_layer_visibility_multipage_and_cleanup():
    """CDR-01, CDR-02, CDR-05: Verify bridge_server.py syntax and implemented handlers."""
    bridge_path = os.path.join(ROOT, "coreldraw_bridge", "bridge_server.py")
    with open(bridge_path, "r", encoding="utf-8") as f:
        src = f.read()
    # Must parse cleanly as valid Python
    ast.parse(src)
    # CDR-01: SetLayerVisibility branch exists
    assert 'if ctype == "SetLayerVisibility":' in src
    assert "found_layer.Visible = visible" in src
    # CDR-02: iterates doc.Pages across all pages
    assert "for p_i in range(1, doc.Pages.Count + 1):" in src
    # CDR-05: doc.Close() inside finally block
    assert "finally:" in src and "doc.Close()" in src
