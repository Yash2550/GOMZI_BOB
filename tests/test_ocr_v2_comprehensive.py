"""
Comprehensive Regression Suite for GOMZI BOB PRO v2.0 OCR, Typography,
Nutrition Table, Non-Destructive Repair, Zoom, Popup & 3D Sync.
"""
import base64
import os
import sys

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from reconstruction_engine.font_matcher import match_font_for_region
from reconstruction_engine.hybrid_ocr_layout import _structure_paragraphs_and_nutrition_tables
from services.font_registry_service import resolve_font_face


def _make_industrial_metallic_preworkout_crop() -> np.ndarray:
    """Renders bold industrial sans-serif 'WORKOUT' with metallic vertical gradient + shadow on maroon bg."""
    im = Image.new("RGB", (460, 120), (88, 16, 28))
    draw = ImageDraw.Draw(im)
    face = resolve_font_face(family="Impact", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=700)
    font = ImageFont.truetype(face["file_path"], 68) if face else ImageFont.load_default()
    # Drop shadow
    draw.text((28, 22), "WORKOUT", font=font, fill=(18, 4, 8))
    # Bright metallic top + mid highlight
    draw.text((24, 18), "WORKOUT", font=font, fill=(235, 240, 248))
    arr = np.array(im)
    # Apply subtle vertical metallic gradient inside bright glyph pixels
    fg = (arr[:, :, 0] > 180) & (arr[:, :, 2] > 180)
    for y in range(arr.shape[0]):
        factor = 0.68 + 0.32 * abs(np.sin(y / 18.0))
        arr[y, fg[y]] = np.clip(arr[y, fg[y]] * factor, 0, 255).astype(np.uint8)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def test_industrial_sans_serif_not_replaced_with_serif_and_effects_detected():
    bgr = _make_industrial_metallic_preworkout_crop()
    res = match_font_for_region(bgr, 15, 10, 420, 96, "WORKOUT", role="product_title")
    assert res["isSerif"] is False, f"Industrial sans-serif misclassified as serif: {res}"
    assert "playfair" not in res["fontFamily"].lower()
    assert "lora" not in res["fontFamily"].lower()
    fx = res.get("textEffects") or {}
    assert fx.get("fillType") in ("metallic", "gradient"), f"Expected metallic/gradient detection, got {fx}"
    assert fx.get("gradientColors") and len(fx["gradientColors"]) == 3


def test_nutrition_table_cells_and_multiline_paragraph_structuring():
    raw_blocks = [
        # Nutrition table
        {"text": "NUTRITION FACTS", "left": 40, "top": 20, "width": 220, "height": 22, "color": "#FFFFFF", "angle": 0, "conf": 0.96},
        {"text": "Protein", "left": 40, "top": 54, "width": 80, "height": 16, "color": "#FFFFFF", "angle": 0, "conf": 0.94},
        {"text": "24 g", "left": 210, "top": 54, "width": 45, "height": 16, "color": "#FFFFFF", "angle": 0, "conf": 0.95},
        {"text": "L-Citrulline", "left": 40, "top": 78, "width": 110, "height": 16, "color": "#FFFFFF", "angle": 0, "conf": 0.92},
        {"text": "3000 mg", "left": 195, "top": 78, "width": 60, "height": 16, "color": "#FFFFFF", "angle": 0, "conf": 0.93},
        # Multiline paragraph (Ingredients)
        {"text": "Ingredients: Whey Protein Isolate,", "left": 340, "top": 30, "width": 260, "height": 14, "color": "#EAEAEA", "angle": 0, "conf": 0.91},
        {"text": "Cocoa Powder, Natural Flavour,", "left": 340, "top": 48, "width": 250, "height": 14, "color": "#EAEAEA", "angle": 0, "conf": 0.90},
        {"text": "Sucralose and Digestive Enzymes.", "left": 340, "top": 66, "width": 255, "height": 14, "color": "#EAEAEA", "angle": 0, "conf": 0.92},
    ]
    structured, tables = _structure_paragraphs_and_nutrition_tables(raw_blocks, 800, 300)
    assert len(tables) == 1
    assert tables[0]["row_count"] >= 3

    table_cells = [b for b in structured if b.get("isTableCell")]
    assert len(table_cells) == 5
    val_cells = [b for b in table_cells if b.get("tableRole") == "value"]
    assert len(val_cells) == 2
    assert all(c["align"] == "right" for c in val_cells)

    paras = [b for b in structured if b.get("isParagraph")]
    assert len(paras) == 1
    assert paras[0]["lineCount"] == 3
    assert "\n" in paras[0]["text"]


def test_playwright_v2_font_dropdown_no_rect_patch_zoom_and_popup_nonoverlap():
    from playwright.sync_api import sync_playwright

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
        page.wait_for_timeout(1000)

        res = page.evaluate("""async () => {
            if (!canvaCanvas) return { err: 'no canvaCanvas' };

            // 1. Add a synthetic OCR hotspot with a dynamic font not in static <select> + metallic effects
            const hot = new fabric.Rect({
                left: 600, top: 220, originX: 'center', originY: 'center',
                width: 180, height: 54, fill: 'rgba(0,0,0,0)', stroke: 'transparent',
                selectable: true, evented: true, isOcrHotspot: true, assetType: 'ocr_hotspot',
                ocrRegionMeta: {
                    text: 'PRE', left: 510, top: 193, width: 180, height: 54,
                    centerX: 600, centerY: 220, scX: 1, scY: 1,
                    fontFamily: 'Bebas Neue', fontWeight: '800', fontStyle: 'normal',
                    fontSize: 42, color: '#EAEFF5', align: 'center',
                    textEffects: { fillType: 'metallic', gradientColors: ['#FFFFFF', '#BAC4D0', '#6E7A88'], shadow: { color: 'rgba(0,0,0,0.55)', blur: 6, offsetX: 2, offsetY: 3 } }
                }
            });
            canvaCanvas.add(hot);
            canvaCanvas.setActiveObject(hot);

            // 2. Open quick edit popover & check font dropdown + non-overlap
            window._openQuickEditForTarget(hot, { enterInline: true });
            await new Promise(r => setTimeout(r, 120));

            const fontVal = document.getElementById('quickEditFontSelect')?.value || '';
            const hasOpaqueMaskRect = canvaCanvas.getObjects().some(o => o.isTempInlineMask && o.type === 'rect');

            // Check popup bounding rect vs hotspot bounding rect
            const pop = document.getElementById('quickEditTextPopover');
            const popRect = pop.getBoundingClientRect();
            const cEl = canvaCanvas.getElement().getBoundingClientRect();
            const vpt = canvaCanvas.viewportTransform;
            const b = hot.getBoundingRect(true, true);
            const hLeft = cEl.left + b.left * vpt[0] + vpt[4];
            const hTop = cEl.top + b.top * vpt[3] + vpt[5];
            const hRight = hLeft + b.width * vpt[0];
            const hBot = hTop + b.height * vpt[3];
            const popOverlapsObj = !(popRect.right <= hLeft || popRect.left >= hRight || popRect.bottom <= hTop || popRect.top >= hBot);

            // Cancel and ensure original hotspot remains visible & unchanged
            document.getElementById('quickEditCancelBtn')?.click();
            await new Promise(r => setTimeout(r, 80));

            // 3. Test Zoom levels (48%, 65%, 119%, 216%, 395%) -> doc coords must remain invariant
            const coordsBefore = { left: hot.left, top: hot.top };
            for (const z of [0.48, 0.65, 1.19, 2.16, 3.95, 1.0]) {
                applyViewportZoomAtPoint(z);
            }
            const coordsAfter = { left: hot.left, top: hot.top };

            return { fontVal, hasOpaqueMaskRect, popOverlapsObj, coordsBefore, coordsAfter };
        }""")
        browser.close()

    assert "err" not in res, res
    assert res["fontVal"] == "Bebas Neue", f"Font dropdown was empty or wrong: {res['fontVal']}"
    assert res["hasOpaqueMaskRect"] is False, "Opaque tempMaskRect should not exist during inline edit!"
    assert res["popOverlapsObj"] is False, "QuickEdit popover overlapped the selected text object!"
    assert res["coordsBefore"] == res["coordsAfter"]


def test_playwright_highres_zoom_quality_modes_and_vector_sharpness():
    from playwright.sync_api import sync_playwright

    scratch_dir = r"C:\Users\yashm\.gemini\antigravity\brain\e529363d-7411-4e87-8c9c-104126767c8b\scratch"
    os.makedirs(scratch_dir, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url("http://127.0.0.1:5050/", timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        res = page.evaluate("""async () => {
            const qSel = document.getElementById('canvaPreviewQualitySelect');
            const fitBtn = document.getElementById('canvaZoomFitBtn');
            if (!qSel || !fitBtn || !canvaCanvas) return { err: 'Missing quality/fit controls' };

            // Test quality modes actually alter rendering flags
            window.setPreviewQualityMode('performance');
            const perfRetina = canvaCanvas.enableRetinaScaling;
            window.setPreviewQualityMode('original');
            const origRetina = canvaCanvas.enableRetinaScaling;
            window.setPreviewQualityMode('high');
            const highRetina = canvaCanvas.enableRetinaScaling;
            const smoothQ = canvaCanvas.getContext().imageSmoothingQuality;

            // Add sharp vector editable text & verify 50%..1600% zoom levels
            const tb = new fabric.Textbox('PRE-WORKOUT', {
                left: 500, top: 220, originX: 'center', originY: 'center',
                fontSize: 44, fontFamily: 'Montserrat', fontWeight: '800', fill: '#FFFFFF',
                assetType: 'editable_text',
            });
            canvaCanvas.add(tb);
            const startCoords = { left: tb.left, top: tb.top };

            const zoomResults = [];
            for (const z of [0.50, 1.0, 2.0, 3.95, 4.0, 8.0, 16.0]) {
                applyViewportZoomAtPoint(z);
                zoomResults.push({
                    z,
                    readout: document.getElementById('canvaZoomVal')?.textContent,
                    objCaching: tb.objectCaching,
                    left: tb.left,
                    top: tb.top,
                });
            }

            // Capture 400% zoom crisp vector screenshot
            applyViewportZoomAtPoint(4.0);
            canvaCanvas.renderAll();
            const zoom400Url = canvaCanvas.lowerCanvasEl.toDataURL('image/png');
            fitBtn.click();

            return { perfRetina, origRetina, highRetina, smoothQ, startCoords, zoomResults, zoom400Url };
        }""")
        browser.close()

    assert "err" not in res, res
    assert res["perfRetina"] is False
    assert res["origRetina"] is True
    assert res["highRetina"] is True
    assert res["smoothQ"] == "high"
    for zr in res["zoomResults"]:
        assert zr["objCaching"] is False, f"Vector text should never use 1x bitmap cache at {zr['z']}x"
        assert (zr["left"], zr["top"]) == (res["startCoords"]["left"], res["startCoords"]["top"])

    raw = base64.b64decode(res["zoom400Url"].split(",", 1)[1])
    with open(os.path.join(scratch_dir, "zoom_400_vector_crisp.png"), "wb") as f:
        f.write(raw)


def test_isolate_peach_bliss_orientation_erasure_and_overflow_fit():
    from reconstruction_engine.local_text_repair import repair_local_text_region
    from playwright.sync_api import sync_playwright

    # 1. Verify vertical PEACH BLISS FLAVOUR and horizontal ISOLATE never merge
    blocks = [
        {"text": "ISOLATE", "left": 560, "top": 180, "width": 260, "height": 68, "oriented_width": 260, "oriented_height": 68, "angle": 0.0, "color": "#FFFFFF", "conf": 0.96},
        {"text": "PEACH BLISS FLAVOUR", "left": 830, "top": 90, "width": 34, "height": 280, "oriented_width": 280, "oriented_height": 34, "angle": -90.0, "color": "#F5B971", "conf": 0.94},
    ]
    structured, _ = _structure_paragraphs_and_nutrition_tables(blocks, 1600, 528)
    assert len(structured) == 2, f"Vertical PEACH BLISS merged with horizontal ISOLATE: {structured}"

    # 2. Verify local_text_repair completely erases tight '24g' / 'PROTEIN' / 'Gomzi' strokes
    im = Image.new("RGB", (220, 80), (96, 20, 34))
    draw = ImageDraw.Draw(im)
    face = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=700)
    fnt = ImageFont.truetype(face["file_path"], 34) if face else ImageFont.load_default()
    draw.text((24, 20), "24g PROTEIN", font=fnt, fill=(248, 248, 248))
    buf = __import__("io").BytesIO()
    im.save(buf, format="PNG")
    rep = repair_local_text_region(buf.getvalue(), 20, 18, 185, 42, pad_px=4)
    assert rep["success"] is True
    patch_bytes = base64.b64decode(rep["patch_data_url"].split(",", 1)[1])
    patch_rgba = np.array(Image.open(__import__("io").BytesIO(patch_bytes)).convert("RGBA"))
    # Composite patch onto original and confirm bright white text (>200) is 100% gone
    orig_arr = np.array(im)
    px, py, pw, ph = rep["patch_left"], rep["patch_top"], rep["patch_width"], rep["patch_height"]
    alpha = patch_rgba[:, :, 3:4].astype(np.float32) / 255.0
    comp = orig_arr[py:py+ph, px:px+pw].astype(np.float32) * (1.0 - alpha) + patch_rgba[:, :, :3].astype(np.float32) * alpha
    assert int(np.sum(np.min(comp, axis=2) > 190)) == 0, "Original white glyph pixels remained visible!"

    # 3. Playwright check on 1600x528 canvas: overflow fit prevents width=3760/fontSize=248 & no duplicate objects
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url("http://127.0.0.1:5050/", timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        res = page.evaluate("""async (imgDataUrl) => {
            openImageAsFullLabel(imgDataUrl, 'GOMZI_ISOLATE_Peach_Bliss.png', { skipConfirm: true });
            await new Promise(r => setTimeout(r, 500));
            const hot = new fabric.Rect({
                left: 112, top: 39, originX: 'center', originY: 'center',
                width: 185, height: 42, fill: 'rgba(0,0,0,0)', stroke: 'transparent',
                selectable: true, evented: true, isOcrHotspot: true, assetType: 'ocr_hotspot',
                ocrRegionMeta: {
                    text: '24g PROTEIN', left: 20, top: 18, width: 185, height: 42,
                    oriented_width: 185, oriented_height: 42,
                    centerX: 112, centerY: 39, scX: 1, scY: 1,
                    fontFamily: 'Montserrat', fontWeight: '700', fontStyle: 'normal',
                    fontSize: 30, color: '#F8F8F8', align: 'left',
                }
            });
            canvaCanvas.add(hot);
            await applyLocalTextRegionEdit(hot, {
                text: '24g ULTRA HYDROLYZED WHEY PROTEIN ISOLATE',
                fontFamily: 'Montserrat',
                fontSize: 248,
                fill: '#F8F8F8',
            });
            const editedObjs = canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text');
            const tb = editedObjs[0];
            const w = tb ? tb.getScaledWidth() : 9999;
            const fs = tb ? tb.fontSize : 9999;

            // Zoom invariance check
            const beforeZ = { left: tb.left, top: tb.top, fontSize: tb.fontSize };
            for (const z of [0.5, 0.88, 1.0, 2.0, 4.0, 8.0]) applyViewportZoomAtPoint(z);
            const afterZ = { left: tb.left, top: tb.top, fontSize: tb.fontSize };

            return { count: editedObjs.length, w, fs, beforeZ, afterZ };
        }""", "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
        browser.close()

    assert res["count"] == 1
    assert res["w"] <= 220, f"Text overflowed bounds: width={res['w']}"
    assert res["fs"] < 60, f"Font size blew up to {res['fs']}"
    assert res["beforeZ"] == res["afterZ"]


def test_ocr_detection_pipeline_isolate_exif_stale_guard_and_split():
    import io
    from PIL import Image, ImageDraw, ImageFont
    from reconstruction_engine.hybrid_ocr_layout import analyze_label_text_and_structure
    from playwright.sync_api import sync_playwright

    # 1. Build 1600x528 GOMZI ISOLATE Peach Bliss label & run full offline OCR pipeline
    im = Image.new("RGB", (1600, 528), (64, 14, 26))
    draw = ImageDraw.Draw(im)
    f_bold = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=700)
    f_big = ImageFont.truetype(f_bold["file_path"], 64) if f_bold else ImageFont.load_default()
    f_med = ImageFont.truetype(f_bold["file_path"], 34) if f_bold else ImageFont.load_default()
    f_sm = ImageFont.truetype(f_bold["file_path"], 18) if f_bold else ImageFont.load_default()

    draw.text((80, 48), "NUTRITION", font=f_med, fill=(245, 245, 245))
    draw.text((80, 120), "Protein", font=f_sm, fill=(235, 235, 235))
    draw.text((260, 120), "24g", font=f_sm, fill=(245, 210, 120))
    draw.text((620, 42), "Gomzi", font=f_med, fill=(255, 255, 255))
    draw.text((540, 190), "ISOLATE", font=f_big, fill=(235, 240, 248))
    draw.text((600, 290), "PROTEIN", font=f_med, fill=(245, 245, 245))
    draw.text((1120, 80), "Ingredients: Whey Protein Isolate,", font=f_sm, fill=(240, 240, 240))
    draw.text((1120, 110), "Peach Flavour, Sucralose.", font=f_sm, fill=(240, 240, 240))

    # Vertical PEACH BLISS text on right of ISOLATE
    v_txt = Image.new("RGBA", (280, 44), (0, 0, 0, 0))
    vd = ImageDraw.Draw(v_txt)
    vd.text((10, 4), "PEACH BLISS", font=f_med, fill=(248, 195, 130, 255))
    v_rot = v_txt.rotate(90, expand=True)
    im.paste(v_rot, (900, 110), v_rot)

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    out = analyze_label_text_and_structure(buf.getvalue(), use_vision=False)
    blocks = out.get("text_blocks") or []
    assert len(blocks) >= 5
    assert all("region_id" in b for b in blocks)
    joined = " | ".join(b["text"].upper() for b in blocks)
    assert "ISOLATE" in joined and "NUTRITION" in joined and "PROTEIN" in joined

    # 2. Verify EXIF Orientation=6 (90 deg CW stored as portrait 528x1600) is transposed to 1600x528
    rot_im = im.rotate(90, expand=True)
    exif = rot_im.getexif()
    exif[274] = 6  # Orientation = 6
    exif_buf = io.BytesIO()
    rot_im.save(exif_buf, format="JPEG", exif=exif.tobytes())
    exif_out = analyze_label_text_and_structure(exif_buf.getvalue(), use_vision=False)
    assert exif_out["image_width"] == 1600 and exif_out["image_height"] == 528

    # 3. Verify Stale OCR docId isolation & manual splitOcrTextRegion in browser
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url("http://127.0.0.1:5050/", timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        res = page.evaluate("""async (imgDataUrl) => {
            openImageAsFullLabel(imgDataUrl, 'LabelA.png', { skipConfirm: true });
            await new Promise(r => setTimeout(r, 400));
            const docA = canvaCanvas._activeDocId;
            const merged = new fabric.Rect({
                left: 600, top: 200, originX: 'center', originY: 'center',
                width: 240, height: 60, fill: 'rgba(0,0,0,0)', stroke: 'transparent',
                isOcrHotspot: true, assetType: 'ocr_hotspot',
                ocrRegionMeta: { text: 'ISOLATE\\nPEACH BLISS', left: 480, top: 170, width: 240, height: 60, scX: 1, scY: 1 }
            });
            canvaCanvas.add(merged);
            const splitRes = window.splitOcrTextRegion(merged);
            const splitTexts = splitRes.map(s => s.ocrRegionMeta.text);

            // Upload Label B -> docId must change & previous hotspots must be cleared
            openImageAsFullLabel(imgDataUrl, 'LabelB.png', { skipConfirm: true });
            await new Promise(r => setTimeout(r, 400));
            const docB = canvaCanvas._activeDocId;
            const remainingHotspots = canvaCanvas.getObjects().filter(o => o.isOcrHotspot).length;
            return { docA, docB, splitCount: splitRes.length, splitTexts, remainingHotspots };
        }""", "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
        browser.close()

    assert res["docA"] != res["docB"]
    assert res["splitCount"] == 2
    assert res["splitTexts"] == ["ISOLATE", "PEACH BLISS"]
    assert res["remainingHotspots"] == 0


def test_daily_build_whey_pro_grouping_multicolor_and_no_overlap():
    from playwright.sync_api import sync_playwright

    # 1. Verify THE + DAILY BUILD and CONCENTRATE - ISOLATE + BLEND stay separate
    blocks = [
        {"text": "THE", "left": 560, "top": 60, "width": 60, "height": 16, "oriented_width": 60, "oriented_height": 16, "angle": 0.0, "color": "#FFFFFF", "conf": 0.95},
        {"text": "DAILY BUILD", "left": 560, "top": 80, "width": 320, "height": 48, "oriented_width": 320, "oriented_height": 48, "angle": 0.0, "color": "#FFFFFF", "conf": 0.96},
        {"text": "CONCENTRATE - ISOLATE", "left": 560, "top": 220, "width": 260, "height": 22, "oriented_width": 260, "oriented_height": 22, "angle": 0.0, "color": "#FFFFFF", "conf": 0.94},
        {"text": "BLEND", "left": 560, "top": 248, "width": 120, "height": 34, "oriented_width": 120, "oriented_height": 34, "angle": 0.0, "color": "#9BC028", "conf": 0.95},
    ]
    structured, _ = _structure_paragraphs_and_nutrition_tables(blocks, 1600, 528)
    assert len(structured) == 4, f"Expected 4 separate regions, got {len(structured)}: {[b['text'] for b in structured]}"

    # 2. Playwright test: multicolor tagline edit preserves colorRuns + zero overflow + 1 committed object
    im = Image.new("RGB", (1600, 528), (24, 30, 26))
    draw = ImageDraw.Draw(im)
    f_bold = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=700)
    f_tag = ImageFont.truetype(f_bold["file_path"], 24) if f_bold else ImageFont.load_default()
    draw.text((540, 320), "Protein for everyone;", font=f_tag, fill=(255, 255, 255))
    draw.text((805, 320), "not just Athletes.", font=f_tag, fill=(155, 192, 40))
    buf = __import__("io").BytesIO()
    im.save(buf, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url("http://127.0.0.1:5050/", timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        res = page.evaluate("""async (url) => {
            openImageAsFullLabel(url, 'DAILY_BUILD_WHEY_PRO.png', { skipConfirm: true });
            await new Promise(r => setTimeout(r, 500));
            const hot = new fabric.Rect({
                left: 770, top: 332, originX: 'center', originY: 'center',
                width: 480, height: 32, fill: 'rgba(0,0,0,0)', stroke: 'transparent',
                selectable: true, evented: true, isOcrHotspot: true, assetType: 'ocr_hotspot',
                ocrRegionMeta: {
                    text: 'Protein for everyone; not just Athletes.',
                    left: 535, top: 316, width: 480, height: 32,
                    oriented_width: 480, oriented_height: 32,
                    centerX: 775, centerY: 332, scX: 1, scY: 1,
                    fontFamily: 'Montserrat', fontWeight: '700', fontStyle: 'normal',
                    fontSize: 22, color: '#FFFFFF', align: 'left',
                    colorRuns: [
                        { start: 0, end: 21, color: '#FFFFFF' },
                        { start: 22, end: 40, color: '#9BC028' }
                    ]
                }
            });
            canvaCanvas.add(hot);
            await applyLocalTextRegionEdit(hot, {
                text: 'Protein for everyone; built for Champions.',
                fontFamily: 'Montserrat',
                fontSize: 22,
                fill: '#FFFFFF',
            });
            const edited = canvaCanvas.getObjects().filter(o => o.assetType === 'editable_text');
            const patches = canvaCanvas.getObjects().filter(o => o.assetType === 'local_repair_patch');
            const tb = edited[0];
            const style25 = tb?.styles?.[0]?.[25]?.fill || '';
            return { editedCount: edited.length, patchCount: patches.length, w: tb?.getScaledWidth(), style25 };
        }""", data_url)
        browser.close()

    assert res["editedCount"] == 1
    assert res["patchCount"] == 1
    assert res["w"] <= 510
    assert res["style25"].upper() == "#9BC028"


def test_preworkout_1kg_black_on_red_banner_font_and_popup_zoom_sync():
    from reconstruction_engine.hybrid_ocr_layout import _sample_text_ink_color
    from reconstruction_engine.local_text_repair import repair_local_text_region
    from playwright.sync_api import sync_playwright

    # 1. Black 'PRE-WORKOUT' on red banner (195,22,32) surrounded by beige (242,234,218)
    im = Image.new("RGB", (520, 140), (242, 234, 218))
    draw = ImageDraw.Draw(im)
    draw.rectangle([30, 32, 490, 108], fill=(195, 22, 32))
    f_cond = resolve_font_face(family="Impact", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=700)
    fnt = ImageFont.truetype(f_cond["file_path"], 52) if f_cond else ImageFont.load_default()
    draw.text((52, 42), "PRE-WORKOUT", font=fnt, fill=(14, 14, 16))

    bgr = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    fg_hex = _sample_text_ink_color(bgr, 46, 38, 420, 62)
    r_v, g_v, b_v = int(fg_hex[1:3], 16), int(fg_hex[3:5], 16), int(fg_hex[5:7], 16)
    assert max(r_v, g_v, b_v) < 75, f"Black PRE-WORKOUT misclassified as light/white: {fg_hex}"

    # 2. Font matcher must NOT pick Playfair Display on condensed sans-serif or italic slogan
    fm_pre = match_font_for_region(bgr, 46, 38, 420, 62, "PRE-WORKOUT", role="product_title")
    assert fm_pre["isSerif"] is False
    assert "playfair" not in fm_pre["fontFamily"].lower()

    # 3. Red banner preservation during local_text_repair (no beige bleed into red banner)
    buf = __import__("io").BytesIO()
    im.save(buf, format="PNG")
    rep = repair_local_text_region(buf.getvalue(), 46, 38, 420, 62, pad_px=4)
    assert rep["success"] is True
    patch_bytes = base64.b64decode(rep["patch_data_url"].split(",", 1)[1])
    patch_rgba = np.array(Image.open(__import__("io").BytesIO(patch_bytes)).convert("RGBA"))
    orig_arr = np.array(im)
    px, py, pw, ph = rep["patch_left"], rep["patch_top"], rep["patch_width"], rep["patch_height"]
    alpha = patch_rgba[:, :, 3:4].astype(np.float32) / 255.0
    comp = orig_arr[py:py+ph, px:px+pw].astype(np.float32) * (1.0 - alpha) + patch_rgba[:, :, :3].astype(np.float32) * alpha
    center_row = comp[ph // 2, 20:-20]
    assert float(np.mean(center_row[:, 0])) > 140 and float(np.mean(center_row[:, 1])) < 65, "Red banner damaged by repair!"

    # 4. Playwright check: popup repositions cleanly during zoom & clears contextTop
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "admin@123")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "admin123")
        page.click("button[type='submit']")
        page.wait_for_url("http://127.0.0.1:5050/", timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        zres = page.evaluate("""async () => {
            const hot = new fabric.Rect({
                left: 500, top: 200, originX: 'center', originY: 'center',
                width: 240, height: 50, fill: 'rgba(0,0,0,0)', stroke: 'transparent',
                selectable: true, evented: true, isOcrHotspot: true, assetType: 'ocr_hotspot',
                ocrRegionMeta: { text: 'PRE-WORKOUT', left: 380, top: 175, width: 240, height: 50, centerX: 500, centerY: 200, scX: 1, scY: 1, fontFamily: 'Oswald', fontSize: 38, color: '#0E0E10' }
            });
            canvaCanvas.add(hot);
            window._openQuickEditForTarget(hot, { enterInline: false });
            await new Promise(r => setTimeout(r, 80));
            const pop = document.getElementById('quickEditTextPopover');
            const p1 = pop.getBoundingClientRect().top;
            applyViewportZoomAtPoint(2.2);
            await new Promise(r => setTimeout(r, 50));
            const p2 = pop.getBoundingClientRect().top;
            document.getElementById('quickEditCancelBtn')?.click();
            return { p1, p2 };
        }""")
        browser.close()
    assert zres["p1"] != zres["p2"], "Popup did not reposition during zoom!"
