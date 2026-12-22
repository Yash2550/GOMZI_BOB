"""
Playwright E2E Regression Tests for Smart Edit Pipeline:
1. Detect Text leaves base artwork pixels 100% unmodified.
2. No-Change Apply on an OCR hotspot is a strict no-op.
3. Editing rotated text ("WHEY PROTEIN" @ -15 deg) preserves center & rotation angle with zero duplicates.
4. Delete Text on an OCR hotspot erases raster glyphs via /api/canva/repair-text-region.
5. Undo / Redo restores and re-applies cleanly.
"""
import os
import sys
import urllib.request

import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.font_registry_service import resolve_font_face


def _render_rotated_label_fixture(path: str):
    face = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700)
    if not face:
        face = resolve_font_face(is_serif=False, italic=False, weight=400)
    assert face is not None, "No sans-serif font found in registry"

    w, h = 900, 480
    bg = Image.new("RGBA", (w, h), (244, 246, 240, 255))

    # Draw rotated headline onto a transparent layer and composite
    txt_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d_rot = ImageDraw.Draw(txt_layer)
    fnt_big = ImageFont.truetype(face["file_path"], 52)
    d_rot.text((220, 130), "WHEY PROTEIN", font=fnt_big, fill=(20, 32, 24, 255))
    rotated = txt_layer.rotate(15, resample=Image.BICUBIC, center=(420, 160))
    bg = Image.alpha_composite(bg, rotated)

    # Draw upright secondary line
    d_up = ImageDraw.Draw(bg)
    fnt_sub = ImageFont.truetype(face["file_path"], 34)
    d_up.text((280, 330), "24G PROTEIN", font=fnt_sub, fill=(45, 55, 48, 255))

    bg.convert("RGB").save(path)


def test_playwright_rotated_edit_noop_delete_and_undo_redo():
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    tmp_path = os.path.join(ROOT, "scratch", "test_rotated_whey_e2e.png")
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)
    _render_rotated_label_fixture(tmp_path)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = context.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_timeout(1500)
        page.goto("http://127.0.0.1:5050/", wait_until="networkidle")
        page.wait_for_timeout(1000)

        page.on("dialog", lambda d: d.accept())
        page.set_input_files("#inputUploadFullLabel", tmp_path)

        for _ in range(90):
            cnt = page.evaluate("() => canvaCanvas ? canvaCanvas.getObjects().filter(o => o.isOcrHotspot).length : 0")
            if cnt >= 2:
                break
            page.wait_for_timeout(500)

        res = page.evaluate("""async () => {
            const objs = canvaCanvas.getObjects();
            const hotspots = objs.filter(o => o.isOcrHotspot);
            const baseImg = objs.find(o => o.type === 'image' && o.assetType !== 'local_repair_patch');
            if (!baseImg || hotspots.length < 2) {
                return { error: 'Missing baseImg or hotspots', count: hotspots.length };
            }

            // 1. Detect Text must leave base artwork unmodified
            const baseSrcBefore = baseImg.getSrc ? baseImg.getSrc() : '';
            const patchesAfterDetect = objs.filter(o => o.assetType === 'local_repair_patch').length;
            const editsAfterDetect = objs.filter(o => o.assetType === 'editable_text').length;

            const wheyHot = hotspots.find(h => (h.ocrRegionMeta?.text || '').toUpperCase().includes('WHEY')) || hotspots[0];
            const subHot = hotspots.find(h => h !== wheyHot);

            const origLeft = wheyHot.left;
            const origTop = wheyHot.top;
            const origAngle = Number(wheyHot.angle || 0);

            // 2. No-Change Apply must be a strict no-op
            canvaCanvas.setActiveObject(wheyHot);
            await applyLocalTextRegionEdit(wheyHot, {
                text: wheyHot.ocrRegionMeta.text,
                fontFamily: wheyHot.ocrRegionMeta.fontFamily,
                fontWeight: wheyHot.ocrRegionMeta.fontWeight,
                fontStyle: wheyHot.ocrRegionMeta.fontStyle,
                fontSize: wheyHot.ocrRegionMeta.fontSize,
                fill: wheyHot.ocrRegionMeta.color,
                angle: origAngle,
            });
            const patchesAfterNoop = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length;
            const editsAfterNoop = canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text').length;

            // 3. Edit rotated headline -> preserves center & angle, no duplicate
            await applyLocalTextRegionEdit(wheyHot, {
                text: 'GOLD WHEY',
                fontFamily: wheyHot.ocrRegionMeta.fontFamily,
                fontWeight: wheyHot.ocrRegionMeta.fontWeight,
                fontStyle: wheyHot.ocrRegionMeta.fontStyle,
                fontSize: wheyHot.ocrRegionMeta.fontSize,
                fill: wheyHot.ocrRegionMeta.color,
                angle: origAngle,
            });
            const tb = canvaCanvas.getObjects().find(o => o.assetType === 'editable_text' && o.text === 'GOLD WHEY');
            const patchesAfterEdit = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length;
            const editsAfterEdit = canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text').length;
            const wheyHotStillPresent = canvaCanvas.getObjects().includes(wheyHot);

            // 4. Delete Text on second OCR hotspot -> repairs raster background
            canvaCanvas.setActiveObject(subHot);
            await deleteSelectedCanvasObjects();
            const subHotStillPresent = canvaCanvas.getObjects().includes(subHot);
            const patchesAfterDelete = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length;

            // 5. Undo & Redo
            if (typeof undoCanvas === 'function') undoCanvas();
            await new Promise(r => setTimeout(r, 250));
            const patchesAfterUndo = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length;

            if (typeof redoCanvas === 'function') redoCanvas();
            await new Promise(r => setTimeout(r, 250));
            const patchesAfterRedo = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length;

            const baseSrcAfter = baseImg.getSrc ? baseImg.getSrc() : '';
            return {
                baseUnchanged: baseSrcBefore === baseSrcAfter,
                patchesAfterDetect,
                editsAfterDetect,
                patchesAfterNoop,
                editsAfterNoop,
                origLeft,
                origTop,
                origAngle,
                tbOriginX: tb?.originX,
                tbOriginY: tb?.originY,
                tbLeft: tb?.left,
                tbTop: tb?.top,
                tbAngle: tb?.angle,
                patchesAfterEdit,
                editsAfterEdit,
                wheyHotStillPresent,
                subHotStillPresent,
                patchesAfterDelete,
                patchesAfterUndo,
                patchesAfterRedo,
            };
        }""")

        assert "error" not in res, res
        assert res["baseUnchanged"] is True
        assert res["patchesAfterDetect"] == 0
        assert res["editsAfterDetect"] == 0
        assert res["patchesAfterNoop"] == 0
        assert res["editsAfterNoop"] == 0
        assert res["tbOriginX"] == "center"
        assert res["tbOriginY"] == "center"
        assert abs(res["tbLeft"] - res["origLeft"]) <= 3.0
        assert abs(res["tbTop"] - res["origTop"]) <= 3.0
        assert abs(res["tbAngle"] - res["origAngle"]) <= 1.5
        assert res["patchesAfterEdit"] == 1
        assert res["editsAfterEdit"] == 1
        assert res["wheyHotStillPresent"] is False
        assert res["subHotStillPresent"] is False
        assert res["patchesAfterDelete"] == 2
        assert res["patchesAfterUndo"] == 1
        assert res["patchesAfterRedo"] == 2

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
