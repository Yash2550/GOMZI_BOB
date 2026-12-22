"""
Regression Gate for GOMZI BOB PRO Advanced Display Typography & Artwork Preservation Engine.
Fixture: 1600x800 Blue Raspberry Creatine label matching 20261214-0707-21.8379958.mp4.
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


def _make_1600x800_creatine_label(path: str) -> None:
    """Builds a 1600x800 Blue Raspberry Creatine label with display title, condensed italic subtitle, and GOMZI TM."""
    img = Image.new("RGB", (1600, 800), (218, 236, 248))
    draw = ImageDraw.Draw(img)

    # Subtle vertical blue gradient + decorative cyan wave crossing middle panel edge
    for y in range(800):
        t = y / 799.0
        r = int(215 - 30 * t)
        g = int(236 - 20 * t)
        b = int(248 - 10 * t)
        draw.line([(0, y), (1600, y)], fill=(r, g, b))

    # Bright cyan graphic wave crossing right edge of title region
    draw.polygon([(980, 260), (1120, 290), (1080, 410), (950, 380)], fill=(0, 175, 235))

    try:
        f_disp = ImageFont.truetype("C:/Windows/Fonts/impact.ttf", 108)
        f_sub = ImageFont.truetype("C:/Windows/Fonts/arialnbi.ttf", 44)
        f_logo = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 48)
        f_tm = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 18)
        f_body = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 22)
    except Exception:
        f_disp = f_sub = f_logo = f_tm = f_body = ImageFont.load_default()

    # GOMZI + TM
    draw.text((540, 120), "GOMZI", fill=(18, 45, 95), font=f_logo)
    draw.text((712, 122), "TM", fill=(18, 45, 95), font=f_tm)

    # Large dark-blue CREATINE display title
    draw.text((520, 240), "CREATINE", fill=(12, 32, 78), font=f_disp)

    # Condensed italic PURE MONOHYDRATE subtitle
    draw.text((535, 375), "PURE MONOHYDRATE", fill=(20, 55, 115), font=f_sub)

    # Blue Raspberry flavour & body text
    draw.text((540, 445), "BLUE RASPBERRY FLAVOUR", fill=(0, 120, 195), font=f_body)
    draw.text((120, 560), "Recommended Use: Mix 1 scoop with 200ml water.", fill=(20, 35, 60), font=f_body)

    img.save(path, format="PNG")


def test_display_font_matching_no_poppins_or_playfair_and_spacing(tmp_path):
    from reconstruction_engine.font_matcher import match_font_for_region
    from reconstruction_engine.display_typography_engine import (
        recover_word_spacing_from_crop,
        is_protected_brand_or_tm,
    )

    lbl_path = str(tmp_path / "creatine_1600x800.png")
    _make_1600x800_creatine_label(lbl_path)
    bgr = cv2.imread(lbl_path)

    # 1. CREATINE display title must NOT fall back to Poppins or Playfair Display
    fm_title = match_font_for_region(bgr, 515, 235, 440, 120, "CREATINE", role="product_title")
    assert fm_title["fontFamily"] not in ("Poppins", "Playfair Display", "Lora"), (
        f"CREATINE fell back to {fm_title['fontFamily']}"
    )
    assert fm_title["isDisplayTypography"] is True

    # 2. PURE MONOHYDRATE condensed italic must NOT become Playfair Display
    fm_sub = match_font_for_region(bgr, 530, 370, 420, 54, "PURE MONOHYDRATE", role="product_subtitle")
    assert fm_sub["isSerif"] is False
    assert fm_sub["fontFamily"] not in ("Playfair Display", "Lora", "Poppins"), (
        f"PURE MONOHYDRATE misclassified as {fm_sub['fontFamily']}"
    )

    # 3. Word spacing recovery splits merged PUREMONOHYDRATE -> PURE MONOHYDRATE
    sub_crop = bgr[370:425, 530:950]
    recovered = recover_word_spacing_from_crop(sub_crop, "PUREMONOHYDRATE")
    assert " " in recovered, f"Failed to recover word space: {recovered!r}"

    # 4. TM mark adjacent to GOMZI is protected
    blocks = [
        {"text": "GOMZI", "left": 540, "top": 120, "width": 160, "height": 50, "role": "brand_logo"},
        {"text": "TM", "left": 712, "top": 122, "width": 28, "height": 18, "role": "other"},
    ]
    assert is_protected_brand_or_tm("TM", 712, 122, 28, 18, blocks) is True


def test_creatine_local_repair_removes_lower_glyphs_and_protects_outside(tmp_path):
    from reconstruction_engine.local_text_repair import repair_local_text_region, verify_pixel_integrity

    lbl_path = str(tmp_path / "creatine_1600x800.png")
    _make_1600x800_creatine_label(lbl_path)
    with open(lbl_path, "rb") as fh:
        orig_bytes = fh.read()

    res = repair_local_text_region(orig_bytes, left=516, top=236, width=445, height=120, pad_px=6)
    assert res["success"] is True

    # Composite patch onto original and verify pixels outside patch bbox are 100% identical
    patch_b64 = res["patch_data_url"].split(",", 1)[1]
    patch_img = Image.open(io.BytesIO(base64.b64decode(patch_b64))).convert("RGBA")
    base_img = Image.open(io.BytesIO(orig_bytes)).convert("RGBA")
    comp = base_img.copy()
    comp.paste(patch_img, (res["patch_left"], res["patch_top"]), patch_img)
    out_io = io.BytesIO()
    comp.convert("RGB").save(out_io, format="PNG")

    integ = verify_pixel_integrity(
        orig_bytes,
        out_io.getvalue(),
        [(res["patch_left"], res["patch_top"], res["patch_width"], res["patch_height"])],
        tolerance=0,
    )
    assert integ["outside_changed_pixels"] == 0, integ

    # Verify lower 35% of CREATINE region has dark-blue letter ink removed
    comp_rgb = np.array(comp.convert("RGB"))
    lower_band = comp_rgb[315:352, 522:930]
    dark_blue_left = int(np.sum((lower_band[:, :, 0] < 35) & (lower_band[:, :, 1] < 55) & (lower_band[:, :, 2] < 105)))
    assert dark_blue_left < 25, f"Lower letter fragments still visible: {dark_blue_left} dark pixels"


def test_playwright_1600x800_creatine_dblclick_edit_tm_and_zoom(tmp_path):
    from playwright.sync_api import sync_playwright

    lbl_path = str(tmp_path / "creatine_1600x800.png")
    _make_1600x800_creatine_label(lbl_path)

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
            if cnt >= 3:
                break
            page.wait_for_timeout(400)

        res = page.evaluate("""async () => {
            await new Promise(r => setTimeout(r, 300));
            const hots = canvaCanvas.getObjects().filter(o => o.isOcrHotspot);
            const creatHot = hots.find(h => (h.ocrRegionMeta?.text || '').toUpperCase().includes('CREAT')) || hots[0];
            const tmHot = hots.find(h => /^(?:tm|™|®|©)$/i.test((h.ocrRegionMeta?.text || '').trim()));

            canvaCanvas.discardActiveObject();
            canvaCanvas.renderAll();
            const beforeDbl = canvaCanvas.toDataURL({ format: 'png' });

            // Double-click CREATINE -> zero pixel modification
            window._openQuickEditForTarget(creatHot, { enterInline: true });
            await new Promise(r => setTimeout(r, 350));
            const afterDbl = canvaCanvas.toDataURL({ format: 'png' });

            // Cancel -> zero pixel modification
            document.getElementById('quickEditCancelBtn')?.click();
            await new Promise(r => setTimeout(r, 200));
            const afterCancel = canvaCanvas.toDataURL({ format: 'png' });

            // Replace CREATINE -> GLUTAMINE
            await applyLocalTextRegionEdit(creatHot, {
                text: 'GLUTAMINE',
                fontFamily: creatHot.ocrRegionMeta.fontFamily,
                fontSize: creatHot.ocrRegionMeta.fontSize,
                fill: creatHot.ocrRegionMeta.color,
            });
            const editedObj = canvaCanvas.getObjects().find(o => o.assetType === 'editable_text' && (o.text || '').includes('GLUTAMINE'));

            // Zoom 100 -> 200 -> 400 -> 800 -> 100
            const leftBefore = editedObj?.left;
            applyViewportZoomAtPoint(2.0);
            applyViewportZoomAtPoint(4.0);
            applyViewportZoomAtPoint(8.0);
            applyViewportZoomAtPoint(1.0);
            const leftAfter = editedObj?.left;

            return {
                beforeDbl,
                afterDbl,
                afterCancel,
                creatFont: creatHot.ocrRegionMeta?.fontFamily,
                tmProtected: tmHot ? Boolean(tmHot.isProtectedBrandLogo) : true,
                editedFound: Boolean(editedObj),
                leftBefore,
                leftAfter,
            };
        }""")

        for k in ("afterDbl", "afterCancel"):
            b1 = base64.b64decode(res["beforeDbl"].split(",", 1)[1])
            b2 = base64.b64decode(res[k].split(",", 1)[1])
            im1 = np.array(Image.open(io.BytesIO(b1)).convert("RGB"), dtype=np.int16)
            im2 = np.array(Image.open(io.BytesIO(b2)).convert("RGB"), dtype=np.int16)
            assert int(np.sum(np.max(np.abs(im1 - im2), axis=2) > 0)) == 0, f"{k} altered pixels!"

        assert res["creatFont"] not in ("Poppins", "Playfair Display"), res
        assert res["tmProtected"] is True
        assert res["editedFound"] is True
        assert res["leftBefore"] == res["leftAfter"]
        browser.close()
