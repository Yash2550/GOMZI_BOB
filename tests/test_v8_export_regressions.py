"""GOMZI BOB PRO V8 — Export Engine Regression Tests (SVG, PDF, AssetResolver)."""
from __future__ import annotations

import io
import os
import sys

import fitz  # PyMuPDF
from lxml import etree
from PIL import Image
import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from reconstruction_engine.vector_exporter import (
    build_coreldraw_svg,
    build_vector_pdf_from_fabric,
)


def _ensure_static_cdr_asset(tmp_path, monkeypatch) -> str:
    # Git checkouts can contain a Git LFS pointer at the tracked sample PNG path.
    # Generate an actual PNG in an isolated static root instead of trusting or
    # overwriting that checkout file. Exercise the real asset resolver.
    from reconstruction_engine import asset_resolver
    static_root = tmp_path / "static"
    path = static_root / "cdr_assets" / "v8_test_fixture" / "test_badge.png"
    path.parent.mkdir(parents=True)
    Image.new("RGB", (32, 32), (220, 40, 40)).save(path, format="PNG")
    monkeypatch.setattr(asset_resolver, "_STATIC_DIR", str(static_root))
    return "/static/cdr_assets/v8_test_fixture/test_badge.png"


def test_v8_zero_opacity_hidden_in_svg_and_pdf():
    scene = {
        "width": 200,
        "height": 100,
        "background": "#ffffff",
        "objects": [
            {"type": "rect", "left": 20, "top": 20, "width": 160, "height": 60, "fill": "#ff0000", "opacity": 0.0},
        ],
    }
    svg_bytes = build_coreldraw_svg(scene, width_mm=100, height_mm=50)
    root = etree.fromstring(svg_bytes)
    rects = [el for el in root.xpath(".//*[local-name()='rect']") if el.attrib.get("id") != "Artboard_Backdrop"]
    # Zero opacity must either be omitted or have opacity="0.000"
    for r in rects:
        assert float(r.attrib.get("opacity", "1")) <= 0.001

    pdf_bytes = build_vector_pdf_from_fabric(scene, width_mm=100, height_mm=50)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pix = doc[0].get_pixmap()
    # Since the red rect had opacity=0, every pixel on the white page must remain white!
    samples = pix.samples
    assert min(samples) >= 250, "Zero-opacity object rendered visibly in PDF!"


def test_v8_svg_preserves_exact_z_order_across_layers():
    scene = {
        "width": 200,
        "height": 100,
        "objects": [
            {"type": "rect", "name": "bg_1", "layerCategory": "Background", "left": 10, "top": 10, "width": 50, "height": 50, "fill": "#111111"},
            {"type": "textbox", "name": "txt_mid", "layerCategory": "Text", "left": 15, "top": 15, "width": 80, "height": 20, "text": "MID", "fill": "#ffffff"},
            {"type": "rect", "name": "bg_2", "layerCategory": "Background", "left": 20, "top": 20, "width": 50, "height": 50, "fill": "#222222"},
        ],
    }
    svg_bytes = build_coreldraw_svg(scene, width_mm=100, height_mm=50)
    svg_str = svg_bytes.decode("utf-8")
    idx_rect1 = svg_str.find("#111111")
    idx_txt = svg_str.find("MID")
    idx_rect2 = svg_str.find("#222222")
    assert 0 < idx_rect1 < idx_txt < idx_rect2, "SVG layer grouping broke original z-order!"


def test_v8_pdf_multi_stop_gradient_and_polygon_and_evenodd_and_managed_asset(tmp_path, monkeypatch):
    asset_url = _ensure_static_cdr_asset(tmp_path, monkeypatch)
    scene = {
        "width": 300,
        "height": 150,
        "objects": [
            {
                "type": "rect",
                "left": 10,
                "top": 10,
                "width": 120,
                "height": 40,
                "fill": {
                    "type": "linear",
                    "coords": {"x1": 0, "y1": 0, "x2": 1, "y2": 0},
                    "colorStops": [
                        {"offset": 0.0, "color": "#ff0000"},
                        {"offset": 0.33, "color": "#00ff00"},
                        {"offset": 0.66, "color": "#0000ff"},
                        {"offset": 1.0, "color": "#ffff00"},
                    ],
                },
            },
            {
                "type": "polygon",
                "left": 140,
                "top": 10,
                "width": 40,
                "height": 40,
                "points": [{"x": 0, "y": 40}, {"x": 20, "y": 0}, {"x": 40, "y": 40}],
                "fill": "#00aa88",
            },
            {
                "type": "path",
                "left": 200,
                "top": 10,
                "width": 40,
                "height": 40,
                "fillRule": "evenodd",
                "fill": "#333333",
                "path": [["M", 0, 0], ["L", 40, 0], ["L", 40, 40], ["L", 0, 40], ["Z"], ["M", 10, 10], ["L", 30, 10], ["L", 30, 30], ["L", 10, 30], ["Z"]],
            },
            {
                "type": "image",
                "left": 250,
                "top": 10,
                "width": 32,
                "height": 32,
                "src": asset_url,
            },
        ],
    }

    svg_bytes = build_coreldraw_svg(scene, width_mm=150, height_mm=75)
    root = etree.fromstring(svg_bytes)
    assert len(root.xpath(".//*[local-name()='polygon']")) == 1, "Polygon missing in SVG!"
    paths = root.xpath(".//*[local-name()='path']")
    assert any(p.attrib.get("fill-rule") == "evenodd" for p in paths), "fill-rule='evenodd' missing in SVG!"
    imgs = root.xpath(".//*[local-name()='image']")
    assert len(imgs) == 1, "Managed image asset skipped in SVG!"

    pdf_bytes = build_vector_pdf_from_fabric(scene, width_mm=150, height_mm=75)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    assert len(page.get_images()) >= 1, "Managed image asset skipped in PDF!"
    # Render PDF and verify polygon (#00aa88) and 3rd gradient stop (#0000ff) are actually drawn
    pix = page.get_pixmap()
    arr = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    colors = list(arr.getdata())
    has_blue_stop = any(b > 180 and r < 80 and g < 80 for (r, g, b) in colors)
    has_poly_teal = any(g > 130 and b > 100 and r < 50 for (r, g, b) in colors)
    assert has_blue_stop, "4-stop gradient 3rd stop (#0000ff) missing in PDF!"
    assert has_poly_teal, "Polygon (#00aa88) missing in PDF!"
    # Verify the managed image's actual rendered position, not merely the resource list.
    image_center = arr.getpixel((round(pix.width * 266 / 300), round(pix.height * 26 / 150)))
    assert image_center[0] > 150 and image_center[1] < 100 and image_center[2] < 100


def test_pdf_missing_managed_asset_fails_instead_of_silently_dropping_artwork():
    scene = {"width": 100, "height": 100, "objects": [
        {"type": "image", "left": 0, "top": 0, "width": 20, "height": 20,
         "src": "/static/cdr_assets/missing-gomzi-test-fixture.png"}
    ]}
    with pytest.raises(ValueError, match="image asset could not be resolved"):
        build_vector_pdf_from_fabric(scene)
