"""
Regression Gate for GOMZI BOB PRO Nutrition Table Isolation, Glyph Masking,
Font-Size Preservation (no 15->7 shrink), and Pixel Protection Verification.
Fixture: 1600x422 IGNITE PRO Nutrition & Ingredients label.
"""

import base64
import io
import os
import sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _make_1600x422_ignite_nutrition_label(path: str) -> None:
    """Creates a 1600x422 IGNITE PRO label with tight Nutrition Facts rows + green Allergen Advice."""
    img = Image.new("RGB", (1600, 422), (248, 250, 246))
    draw = ImageDraw.Draw(img)
    try:
        f_hdr = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 22)
        f_row = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 16)
        f_bold = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 16)
    except Exception:
        f_hdr = f_row = f_bold = ImageFont.load_default()

    # Left: Supplement Facts table (x=40..560) with tight 24px rows & 1px horizontal lines
    draw.rectangle([40, 28, 560, 340], outline=(35, 42, 35), width=2)
    draw.text((54, 36), "Supplement Facts", fill=(20, 25, 20), font=f_hdr)
    draw.line([(40, 68), (560, 68)], fill=(35, 42, 35), width=2)

    nutrients = [
        ("L-Arginine", "1500mg"),
        ("Creatine", "1000mg"),
        ("Taurine", "1000mg"),
        ("Caffeine", "200mg"),
        ("L-Tyrosine", "500mg"),
        ("Green Tea Extract", "150mg"),
    ]
    y = 76
    for name, val in nutrients:
        draw.text((54, y), name, fill=(18, 22, 18), font=f_row)
        draw.text((465, y), val, fill=(18, 22, 18), font=f_row)
        draw.line([(40, y + 24), (560, y + 24)], fill=(140, 148, 140), width=1)
        y += 30

    # Right: Green ALLERGEN ADVICE + black description
    draw.text((1040, 80), "ALLERGEN ADVICE:", fill=(22, 130, 48), font=f_bold)
    draw.text((1210, 80), "Manufactured in facility.", fill=(20, 24, 20), font=f_row)

    img.save(path, format="PNG")


def test_nutrition_rows_isolated_and_green_tea_repair_preserves_l_tyrosine_and_lines(tmp_path):
    from reconstruction_engine.hybrid_ocr_layout import _structure_paragraphs_and_nutrition_tables
    from reconstruction_engine.local_text_repair import repair_local_text_region, verify_pixel_integrity

    lbl_path = str(tmp_path / "ignite_1600x422.png")
    _make_1600x422_ignite_nutrition_label(lbl_path)
    bgr = cv2.imread(lbl_path)
    with open(lbl_path, "rb") as fh:
        orig_bytes = fh.read()

    # Test A & B: Single-column or multi-column nutrient rows under Supplement Facts MUST stay separate
    blocks = [
        {"text": "Supplement Facts", "left": 54, "top": 36, "width": 195, "height": 24, "angle": 0, "color": "#141914"},
        {"text": "L-Arginine", "left": 54, "top": 76, "width": 90, "height": 16, "angle": 0, "color": "#121612"},
        {"text": "Creatine", "left": 54, "top": 106, "width": 75, "height": 16, "angle": 0, "color": "#121612"},
        {"text": "Taurine", "left": 54, "top": 136, "width": 65, "height": 16, "angle": 0, "color": "#121612"},
        {"text": "Caffeine", "left": 54, "top": 166, "width": 70, "height": 16, "angle": 0, "color": "#121612"},
        {"text": "L-Tyrosine", "left": 54, "top": 196, "width": 85, "height": 16, "angle": 0, "color": "#121612"},
        {"text": "Green Tea Extract", "left": 54, "top": 226, "width": 145, "height": 16, "angle": 0, "color": "#121612"},
    ]
    structured, tables = _structure_paragraphs_and_nutrition_tables(blocks, 1600, 422, img_bgr=bgr)
    assert len(structured) == 7, f"Nutrients were merged into multiline region: {[b['text'] for b in structured]}"
    assert all(b.get("isTableCell") for b in structured)

    # Test A: Local repair on Green Tea Extract (y=226, h=16) MUST NOT touch L-Tyrosine (y=196..214) or separator line (y=220)
    res = repair_local_text_region(orig_bytes, left=52, top=225, width=150, height=18, pad_px=4)
    assert res["success"] is True
    patch_img = Image.open(io.BytesIO(base64.b64decode(res["patch_data_url"].split(",", 1)[1]))).convert("RGBA")
    base_img = Image.open(io.BytesIO(orig_bytes)).convert("RGBA")
    comp = base_img.copy()
    comp.paste(patch_img, (res["patch_left"], res["patch_top"]), patch_img)
    out_io = io.BytesIO()
    comp.convert("RGB").save(out_io, format="PNG")

    # Verify L-Tyrosine + divider line above y=222 are 100% pixel-identical
    orig_arr = np.array(base_img.convert("RGB"), dtype=np.int16)
    comp_arr = np.array(comp.convert("RGB"), dtype=np.int16)
    tyrosine_diff = int(np.sum(np.max(np.abs(orig_arr[190:222, 40:250] - comp_arr[190:222, 40:250]), axis=2) > 2))
    assert tyrosine_diff == 0, f"L-Tyrosine / divider line damaged by Green Tea Extract repair: {tyrosine_diff} px"

    integ = verify_pixel_integrity(
        orig_bytes, out_io.getvalue(),
        [(res["patch_left"], res["patch_top"], res["patch_width"], res["patch_height"])],
        tolerance=0,
    )
    assert integ["outside_changed_pixels"] == 0, integ


def test_playwright_ignite_nutrition_pixel_verified_no_shrink_10x_edit_and_zoom(tmp_path):
    from playwright.sync_api import sync_playwright

    lbl_path = str(tmp_path / "ignite_1600x422.png")
    _make_1600x422_ignite_nutrition_label(lbl_path)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url("http://127.0.0.1:5050/", timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(800)

        page.on("dialog", lambda d: d.accept())
        page.set_input_files("#inputUploadFullLabel", lbl_path)
        for _ in range(90):
            cnt = page.evaluate("() => canvaCanvas ? canvaCanvas.getObjects().filter(o => o.isOcrHotspot).length : 0")
            if cnt >= 4:
                break
            page.wait_for_timeout(400)

        res = page.evaluate("""async () => {
            await new Promise(r => setTimeout(r, 300));
            const hots = canvaCanvas.getObjects().filter(o => o.isOcrHotspot);
            const greenHot = hots.find(h => (h.ocrRegionMeta?.text || '').toLowerCase().includes('green tea')) || hots[0];

            // Test E: Open & Cancel -> 0 pixels changed
            canvaCanvas.discardActiveObject();
            canvaCanvas.renderAll();
            const beforeCancel = canvaCanvas.toDataURL({ format: 'png' });
            window._openQuickEditForTarget(greenHot, { enterInline: true });
            await new Promise(r => setTimeout(r, 200));
            document.getElementById('quickEditCancelBtn')?.click();
            await new Promise(r => setTimeout(r, 200));
            const afterCancel = canvaCanvas.toDataURL({ format: 'png' });

            // Test A + C: Replace Green Tea Extract -> sds without font shrinking to 7
            const origFs = greenHot.ocrRegionMeta.fontSize || 15;
            await applyLocalTextRegionEdit(greenHot, {
                text: 'sds',
                fontFamily: greenHot.ocrRegionMeta.fontFamily,
                fontSize: origFs,
                fill: greenHot.ocrRegionMeta.color,
            });
            const pixelVerified = window._lastEditPixelVerified;
            const pixelDebug = window._lastPixelVerifyDebug;
            const editedObj = canvaCanvas.getObjects().find(o => o.assetType === 'editable_text' && o.text === 'sds');
            const fsAfter = editedObj?.fontSize || 0;

            // Test F: Edit the same region 10 consecutive times -> 1 text object, 1 repair patch
            for (let i = 1; i <= 10; i++) {
                await applyLocalTextRegionEdit(editedObj, { text: `sds_${i}` });
            }
            const editableCount = canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text' && (o.text || '').startsWith('sds')).length;
            const patchCount = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch').length;

            // Test G: Zoom 100 -> 400 -> 800 -> 1100 -> 100 without coordinate drift
            const leftBefore = editedObj.left;
            applyViewportZoomAtPoint(4.0);
            applyViewportZoomAtPoint(8.0);
            applyViewportZoomAtPoint(11.0);
            applyViewportZoomAtPoint(1.0);
            const leftAfter = editedObj.left;

            return {
                beforeCancel,
                afterCancel,
                pixelVerified,
                pixelDebug,
                origFs,
                fsAfter,
                editableCount,
                patchCount,
                leftBefore,
                leftAfter,
            };
        }""")

        b1 = base64.b64decode(res["beforeCancel"].split(",", 1)[1])
        b2 = base64.b64decode(res["afterCancel"].split(",", 1)[1])
        im1 = np.array(Image.open(io.BytesIO(b1)).convert("RGB"), dtype=np.int16)
        im2 = np.array(Image.open(io.BytesIO(b2)).convert("RGB"), dtype=np.int16)
        assert int(np.sum(np.max(np.abs(im1 - im2), axis=2) > 0)) == 0
        import json as _json
        assert res["pixelVerified"] is True, _json.dumps(res["pixelDebug"])
        assert res["fsAfter"] >= 9 and abs(res["fsAfter"] - res["origFs"]) <= 3, res
        assert res["editableCount"] == 1
        assert res["patchCount"] == 1
        assert res["leftBefore"] == res["leftAfter"]
        browser.close()
