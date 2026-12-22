"""
Independent Parser & E2E Acceptance Tests for GOMZI BOB PRO OCR Editable Export Engine:
  - Editable SVG (<text>/<tspan> via lxml, no path conversion, transparent ocr_only)
  - Editable PDF (selectable text via PyMuPDF fitz, no image in ocr_only)
  - Layered Photoshop PSD (genuine TySh Type layers & semantic groups via psd-tools)
  - Complete ZIP Package (CorelDRAW/, Photoshop/, Typography/, Preview/, Quality/, README.txt)
  - Playwright E2E via #smartToolDownloadOcrBtn -> #ocrExportManagerModal -> /api/canva/export-ocr-package
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import zipfile

import fitz
from lxml import etree
from PIL import Image
from psd_tools import PSDImage

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def _sample_regions():
    return [
        {
            "id": "reg_title",
            "original_text": "WHEY PROTEIN",
            "current_text": "CREATINE",
            "left": 58,
            "top": 52,
            "width": 240,
            "height": 48,
            "font_size_px": 40,
            "font_family": "Impact",
            "font_weight": "700",
            "font_style": "normal",
            "fill": "#D49B2A",
            "alignment": "left",
            "rotation": 0,
            "role": "product_title",
        },
        {
            "id": "reg_nutri",
            "original_text": "Protein 24g",
            "current_text": "Protein 24g",
            "left": 600,
            "top": 120,
            "width": 160,
            "height": 22,
            "font_size_px": 16,
            "font_family": "Arial",
            "font_weight": "700",
            "font_style": "normal",
            "fill": "#202820",
            "alignment": "left",
            "rotation": 0,
            "role": "nutrition_cell",
        },
        {
            "id": "reg_batch",
            "original_text": "BATCH NO. : GX-24",
            "current_text": "BATCH NO. : GX-24",
            "left": 60,
            "top": 280,
            "width": 190,
            "height": 18,
            "font_size_px": 14,
            "font_family": "Arial",
            "font_weight": "400",
            "font_style": "normal",
            "fill": "#202820",
            "alignment": "left",
            "rotation": 0,
            "role": "batch_info",
        },
    ]


def _sample_bg_data_url() -> str:
    im = Image.new("RGB", (960, 480), (245, 244, 238))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def test_editable_svg_pdf_psd_and_zip_ocr_only_and_full():
    from services.ocr_export_service import export_ocr_package

    regs = _sample_regions()
    bg_url = _sample_bg_data_url()

    # 1. SVG (ocr_only): genuine <text>, no <image>
    svg_bytes, mime, _ = export_ocr_package(regs, 960, 480, 160.0, 80.0, mode="ocr_only", fmt="svg")
    assert mime == "image/svg+xml"
    root = etree.fromstring(svg_bytes)
    texts = root.xpath("//svg:text", namespaces={"svg": "http://www.w3.org/2000/svg"})
    imgs = root.xpath("//svg:image", namespaces={"svg": "http://www.w3.org/2000/svg"})
    assert len(texts) == 3 and len(imgs) == 0, f"Expected 3 <text> and 0 <image> in ocr_only SVG, got {len(texts)}, {len(imgs)}"
    assert [t.text for t in texts] == ["CREATINE", "Protein 24g", "BATCH NO. : GX-24"]

    # 2. PDF (ocr_only): genuine selectable text via PyMuPDF, 0 images
    pdf_bytes, mime_pdf, _ = export_ocr_package(regs, 960, 480, 160.0, 80.0, mode="ocr_only", fmt="pdf")
    assert mime_pdf == "application/pdf"
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_txt = doc[0].get_text("text")
    assert "CREATINE" in page_txt and "Protein 24g" in page_txt and "BATCH NO. : GX-24" in page_txt, page_txt
    assert len(doc[0].get_images()) == 0, "ocr_only PDF must contain 0 raster background images"

    # 3. PSD (ocr_only): genuine TySh Type layers in semantic groups
    psd_bytes, _, _ = export_ocr_package(regs, 960, 480, 160.0, 80.0, mode="ocr_only", fmt="psd")
    psd = PSDImage.open(io.BytesIO(psd_bytes))
    assert psd.size == (960, 480)
    type_texts = []
    for grp in psd:
        assert grp.kind == "group", f"Expected semantic group, got {grp.kind} ({grp.name})"
        for ch in grp:
            assert ch.kind == "type", f"Expected genuine Photoshop Type layer, got {ch.kind} ({ch.name})"
            assert ch.engine_dict and ch.engine_dict.get("StyleRun"), "Missing EngineData StyleRun"
            type_texts.append(ch.text.strip())
    assert set(type_texts) == {"CREATINE", "Protein 24g", "BATCH NO. : GX-24"}, type_texts

    # 4. PSD (full_editable): includes hidden Original Reference + Background Artwork + Type layers
    psd_full_bytes, _, _ = export_ocr_package(
        regs, 960, 480, 160.0, 80.0, mode="full_editable", fmt="psd",
        background_data_url=bg_url, original_reference_data_url=bg_url,
    )
    psd_full = PSDImage.open(io.BytesIO(psd_full_bytes))
    names = [l.name for l in psd_full]
    assert "Original Reference (Locked)" in names and "Background Artwork" in names, names

    # 5. Complete ZIP Package
    zip_bytes, mime_zip, _ = export_ocr_package(
        regs, 960, 480, 160.0, 80.0, mode="ocr_only", fmt="zip"
    )
    assert mime_zip == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        znames = set(zf.namelist())
        expected = {
            "CorelDRAW/ocr-editable.svg",
            "CorelDRAW/ocr-editable.pdf",
            "CorelDRAW/ocr-outlined-proof.svg",
            "Photoshop/ocr-editable.psd",
            "Photoshop/gomzi_photoshop_uxp_importer.js",
            "Typography/ocr-layout.json",
            "Typography/font-manifest.json",
            "Typography/detected-text.txt",
            "Typography/detected-text.csv",
            "Preview/ocr-preview.png",
            "Quality/export-validation.json",
            "Quality/font-matching-report.json",
            "Quality/compatibility-report.json",
            "README.txt",
        }
        assert expected.issubset(znames), f"Missing ZIP entries: {expected - znames}"
        layout = json.loads(zf.read("Typography/ocr-layout.json"))
        assert len(layout["regions"]) == 3
        assert layout["regions"][0]["font_status"] in ("EXACT_NATIVE_FONT", "HIGH_CONFIDENCE_VISUAL_MATCH", "APPROXIMATE_MATCH")
        compat = json.loads(zf.read("Quality/compatibility-report.json"))
        assert compat["external_app_roundtrip"] == "NATIVE_APPLICATION_TEST_PENDING"
        assert len(compat["psd_providers"]) == 4


def test_playwright_ocr_export_manager_modal_and_downloads():
    from playwright.sync_api import sync_playwright

    base_url = "http://127.0.0.1:5050"
    bg_url = _sample_bg_data_url()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{base_url}/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url(f"{base_url}/", timeout=15000)
        page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && canvaCanvas !== null", timeout=20000)

        page.evaluate("""async (u) => {
            await new Promise((res) => {
                fabric.Image.fromURL(u, (im) => {
                    canvaCanvas.clear();
                    canvaCanvas.setWidth(960);
                    canvaCanvas.setHeight(480);
                    canvaCanvas._logicalWidth = 960;
                    canvaCanvas._logicalHeight = 480;
                    canvaCanvas._physicalWidthMm = 160;
                    canvaCanvas._physicalHeightMm = 80;
                    canvaCanvas._originalReferenceUrl = u;
                    im.set({ left: 0, top: 0, selectable: false, evented: false, assetType: 'full_label_artwork' });
                    canvaCanvas.add(im);
                    canvaCanvas.add(new fabric.Rect({
                        left: 58, top: 52, width: 220, height: 48,
                        originX: 'left', originY: 'top',
                        fill: 'rgba(0,0,0,0.001)', stroke: 'transparent',
                        isOcrHotspot: true,
                        ocrRegionMeta: {
                            region_id: 'reg_exp_1', text: 'CREATINE',
                            left: 58, top: 52, width: 220, height: 48,
                            fontSize: 38, fontFamily: 'Impact', fontWeight: '700',
                            color: '#D49B2A', align: 'left', scX: 1, scY: 1, role: 'product_title'
                        }
                    }));
                    canvaCanvas.renderAll();
                    res(true);
                });
            });
        }""", bg_url)

        # Open OCR Export Manager via Smart Edit -> Download OCR Text
        page.evaluate("() => window.openOcrExportManager()")
        page.wait_for_selector("#ocrExportManagerModal", state="visible", timeout=5000)
        summary = page.inner_text("#ocrExportRegionSummary")
        assert "1 editable text region" in summary, summary

        # Verify live API download for SVG, PDF, PSD, and ZIP from browser session
        for fmt, magic in (("svg", "<svg"), ("pdf", "%PDF"), ("psd", "8BPS"), ("zip", "PK")):
            res = page.evaluate("""async (fmt) => {
                const r = await fetch('/api/canva/export-ocr-package', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        mode: 'ocr_only',
                        format: fmt,
                        width_px: 960, height_px: 480,
                        width_mm: 160, height_mm: 80,
                        regions: [{ id: 'reg_exp_1', current_text: 'CREATINE', left: 58, top: 52, width: 220, height: 48, font_size_px: 38, font_family: 'Impact', fill: '#D49B2A', role: 'product_title' }]
                    })
                });
                const buf = await r.arrayBuffer();
                const head = new TextDecoder('latin1').decode(new Uint8Array(buf.slice(0, 120)));
                return { status: r.status, size: buf.byteLength, head };
            }""", fmt)
            assert res["status"] == 200 and res["size"] > 100 and magic in res["head"], (fmt, res)

        browser.close()
