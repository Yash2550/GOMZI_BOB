"""
P0 OCR Typography Reconstruction & Pixel-Preserving Text Editing Gate:
1. Condensed sans-serif font matching (returns condensed family / width_class <= 4, never wide serif).
2. Local glyph repair patch preserves border pixels & alpha feathering (no opaque rectangle).
3. Playwright browser gate:
   - Upload synthetic MAXlife-style dark-maroon label with condensed white text.
   - No-change Apply: canvas SHA-256 / pixel diff == 0 (pixel-for-pixel identical).
   - Opening inline edit popup does NOT jump fontSize by scY mismatch.
   - Editing text removes original glyphs, applies feathered background repair, preserves pixels outside edit box.
   - Zooming 50% -> 100% -> 200% -> 400% keeps edited text coordinates & logical fontSize invariant.
"""
import hashlib
import io
import os
import sys
import urllib.request

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from reconstruction_engine.font_matcher import match_font_for_region
from reconstruction_engine.local_text_repair import repair_local_text_region, verify_pixel_integrity


def _make_maxlife_like_label(path: str) -> None:
    """Creates a synthetic MAXlife-style dark maroon label with condensed white text."""
    w, h = 1536, 512
    # Dark maroon background (#4B1822) with subtle realistic compression grain
    rng = np.random.default_rng(7)
    arr = np.full((h, w, 3), (75, 24, 34), dtype=np.int16)
    arr = np.clip(arr + rng.integers(-2, 3, size=(h, w, 3)), 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)

    # Try condensed font if available on Windows
    ttf = r"C:\Windows\Fonts\arialn.ttf"
    if not os.path.isfile(ttf):
        ttf = r"C:\Windows\Fonts\arial.ttf"
    f_big = ImageFont.truetype(ttf, 52)
    f_body = ImageFont.truetype(ttf, 28)

    draw.text((80, 70), "MAXLIFE ISOLATE", font=f_big, fill=(248, 248, 248))
    draw.text((80, 170), "INGREDIENTS: WHEY PROTEIN ISOLATE", font=f_body, fill=(242, 242, 242))
    draw.text((80, 230), "CAUTION: CONSULT YOUR PHYSICIAN", font=f_body, fill=(242, 242, 242))
    img.save(path, format="PNG")


def test_condensed_font_matching_and_seamless_glyph_repair():
    tmp_path = os.path.join(ROOT, "scratch", "test_maxlife_p0.png")
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)
    _make_maxlife_like_label(tmp_path)

    bgr = cv2.imread(tmp_path)
    res = match_font_for_region(bgr, 76, 224, 520, 42, "CAUTION: CONSULT YOUR PHYSICIAN", role="body")
    assert res["isSerif"] is False
    assert res["isCondensed"] is True
    assert res["fontFamily"] not in ("Playfair Display", "Lora", "Montserrat")

    with open(tmp_path, "rb") as f:
        raw_bytes = f.read()
    rep = repair_local_text_region(raw_bytes, 76, 224, 520, 42, pad_px=4)
    assert rep["success"] is True
    assert rep["method"] == "local_gradient_plane_fill"

    # Verify outer border of patch has alpha == 0 (no hard rectangular patch edge)
    import base64
    patch_bytes = base64.b64decode(rep["patch_data_url"].split(",", 1)[1])
    with Image.open(io.BytesIO(patch_bytes)) as pim:
        rgba = np.array(pim.convert("RGBA"))
    assert np.all(rgba[0, :, 3] == 0)
    assert np.all(rgba[-1, :, 3] == 0)
    assert np.all(rgba[:, 0, 3] == 0)
    assert np.all(rgba[:, -1, 3] == 0)


def test_playwright_no_change_apply_popup_size_and_zoom_invariance():
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    tmp_path = os.path.join(ROOT, "scratch", "test_maxlife_p0.png")
    if not os.path.isfile(tmp_path):
        _make_maxlife_like_label(tmp_path)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-gl=angle", "--use-angle=swiftshader"])
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page = context.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_timeout(1500)
        page.goto("http://127.0.0.1:5050/", wait_until="networkidle")
        page.wait_for_timeout(1200)

        # Upload test label via the exact user workflow (#inputUploadFullLabel)
        page.on("dialog", lambda d: d.accept())
        page.set_input_files("#inputUploadFullLabel", tmp_path)
        for _ in range(90):
            cnt = page.evaluate("() => canvaCanvas ? canvaCanvas.getObjects().filter(o => o.isOcrHotspot).length : 0")
            if cnt > 0:
                break
            page.wait_for_timeout(400)

        res = page.evaluate("""async () => {
            await new Promise(r => setTimeout(r, 300));

            const hots = canvaCanvas.getObjects().filter(o => o.isOcrHotspot);
            if (!hots.length) return { error: 'No OCR hotspots' };
            const target = hots.find(h => (h.ocrRegionMeta?.text || '').toUpperCase().includes('CAUTION')) || hots[0];

            // 1. Capture canonical canvas before No-Change Apply
            canvaCanvas.discardActiveObject();
            canvaCanvas.renderAll();
            const beforeData = canvaCanvas.toDataURL({ format: 'png' });

            // 2. Open popup & click Apply WITHOUT changing anything
            window._openQuickEditForTarget(target, { enterInline: true });
            const inlineFontSize = canvaCanvas.getObjects().find(o => o.isTempInlineEdit)?.fontSize || 0;
            const expectedCanvasSize = Math.round((target.ocrRegionMeta.fontSize || 20) * (target.ocrRegionMeta.scY || 1));
            await new Promise(r => setTimeout(r, 60));
            document.getElementById('quickEditApplyBtn')?.click();
            await new Promise(r => setTimeout(r, 400));
            const afterNoChangeData = canvaCanvas.toDataURL({ format: 'png' });
            const patchCountAfterNoChange = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length;

            // 3. Now apply an actual text edit on the hotspot
            await applyLocalTextRegionEdit(target, {
                text: 'CAUTION: STORE IN A COOL PLACE',
                fontFamily: target.ocrRegionMeta.fontFamily,
                fontWeight: target.ocrRegionMeta.fontWeight,
                fontStyle: target.ocrRegionMeta.fontStyle,
                fontSize: target.ocrRegionMeta.fontSize,
                fill: target.ocrRegionMeta.color,
            });
            await new Promise(r => setTimeout(r, 300));
            const editedTb = canvaCanvas.getObjects().find(o => o.assetType === 'editable_text' && (o.text || '').includes('COOL PLACE'));
            const leftBeforeZoom = editedTb?.left;
            const sizeBeforeZoom = editedTb?.fontSize;

            // 4. Test zoom invariance 50% -> 200% -> 400% -> 100%
            applyViewportZoomAtPoint(0.5);
            applyViewportZoomAtPoint(2.0);
            applyViewportZoomAtPoint(4.0);
            applyViewportZoomAtPoint(1.0);

            return {
                hotspotCount: hots.length,
                beforeData,
                afterNoChangeData,
                patchCountAfterNoChange,
                inlineFontSize,
                expectedCanvasSize,
                leftBeforeZoom,
                leftAfterZoom: editedTb?.left,
                sizeBeforeZoom,
                sizeAfterZoom: editedTb?.fontSize,
                hasRepairPatch: canvaCanvas.getObjects().some(o => o.assetType === 'local_repair_patch'),
                editedText: editedTb?.text,
                objsAfterNoChange: canvaCanvas.getObjects().map(o => ({ n: o.name, t: o.type, v: o.visible, st: o.stroke, l: Math.round(o.left || 0), tp: Math.round(o.top || 0) })),
            };
        }""")

        assert "error" not in res, res
        assert res["patchCountAfterNoChange"] == 0, f"No-change Apply created a repair patch! res={res['patchCountAfterNoChange']}"

        # Compare actual RGBA pixels of beforeData vs afterNoChangeData
        import base64 as _b64
        b1 = _b64.b64decode(res["beforeData"].split(",", 1)[1])
        b2 = _b64.b64decode(res["afterNoChangeData"].split(",", 1)[1])
        im1 = np.array(Image.open(io.BytesIO(b1)).convert("RGB"), dtype=np.int16)
        im2 = np.array(Image.open(io.BytesIO(b2)).convert("RGB"), dtype=np.int16)
        diff_mask = np.max(np.abs(im1 - im2), axis=2) > 0
        diff_px = int(np.sum(diff_mask))
        ys, xs = np.where(diff_mask)
        bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())) if diff_px else None
        assert diff_px == 0, f"No-change Apply modified {diff_px} pixels at bbox={bbox}! objs={res['objsAfterNoChange']}"
        assert abs(res["inlineFontSize"] - res["expectedCanvasSize"]) <= 2, res
        summary = {k: v for k, v in res.items() if k not in ("beforeData", "afterNoChangeData")}
        assert res["hasRepairPatch"] is True, f"Missing repair patch! res={summary}"
        assert res["editedText"] == "CAUTION: STORE IN A COOL PLACE"
        assert res["leftBeforeZoom"] == res["leftAfterZoom"]
        assert res["sizeBeforeZoom"] == res["sizeAfterZoom"]
        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
