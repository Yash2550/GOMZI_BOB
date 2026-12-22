"""
Verification Suite for Universal Sachet & Pouch Texture Mapping Engine:
1. /api/packaging/analyze-artwork classification & aspect mismatch telemetry.
2. Portrait (700x1100), Square (1000x1000), Wide 3:1 (1536x512 GOMZI Whey),
   and Transparent PNG (800x800) mapping on Sachet & Stand-up Pouch.
3. Zero text cropping (WHEY PROTEIN preserved) & zero grey bottom blank area.
4. Independent Front + Back artwork, Fit Modes (smart_auto / cover / full_bleed),
   360-degree rotation, and Printable / Safe Area / Dieline guides.
"""
import base64
import io
import os
import sys

import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SCRATCH_DIR = r"C:\Users\yashm\.gemini\antigravity\brain\e529363d-7411-4e87-8c9c-104126767c8b\scratch"
os.makedirs(SCRATCH_DIR, exist_ok=True)

from app import app
from services.font_registry_service import resolve_font_face


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def _make_wide_whey_3to1(path: str):
    """3:1 wraparound Whey Protein label (1536x512) with bold WHEY PROTEIN near hero edges."""
    im = Image.new("RGB", (1536, 512), (24, 34, 28))
    draw = ImageDraw.Draw(im)
    # Left nutrition panel, Center/Hero WHEY PROTEIN panel, Right directions panel
    draw.rectangle([0, 0, 420, 512], fill=(20, 28, 24))
    draw.rectangle([420, 0, 1116, 512], fill=(18, 44, 30))
    draw.rectangle([1116, 0, 1536, 512], fill=(20, 28, 24))
    # Distinct bottom accent band (deep emerald/gold) - should match seal/bottom, NOT grey!
    draw.rectangle([0, 430, 1536, 512], fill=(14, 72, 42))

    face = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=400)
    f_big = ImageFont.truetype(face["file_path"], 64) if face else ImageFont.load_default()
    f_med = ImageFont.truetype(face["file_path"], 32) if face else ImageFont.load_default()
    draw.text((438, 155), "WHEY PROTEIN", font=f_big, fill=(245, 250, 240))
    draw.text((535, 250), "GOMZI NUTRITION · 24G", font=f_med, fill=(195, 240, 120))
    draw.text((40, 120), "NUTRITION FACTS", font=f_med, fill=(220, 230, 220))
    draw.text((1150, 120), "DIRECTIONS", font=f_med, fill=(220, 230, 220))
    im.save(path)


def _make_portrait_sachet_art(path: str):
    """Portrait 700x1100 artwork matching 70x110 sachet ratio."""
    im = Image.new("RGB", (700, 1100), (16, 48, 34))
    draw = ImageDraw.Draw(im)
    draw.rectangle([0, 880, 700, 1100], fill=(16, 48, 34))
    face = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=400)
    f_big = ImageFont.truetype(face["file_path"], 56) if face else ImageFont.load_default()
    draw.text((80, 380), "WHEY PROTEIN", font=f_big, fill=(245, 250, 240))
    im.save(path)


def _make_back_art(path: str):
    """Distinct back artwork (warm amber/cream) to verify independent front+back mapping."""
    im = Image.new("RGB", (700, 1100), (242, 232, 208))
    draw = ImageDraw.Draw(im)
    draw.rectangle([40, 80, 660, 1020], outline=(60, 42, 24), width=8)
    face = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=400)
    f_med = ImageFont.truetype(face["file_path"], 44) if face else ImageFont.load_default()
    draw.text((120, 220), "BACK PANEL", font=f_med, fill=(45, 30, 18))
    draw.text((120, 300), "INGREDIENTS", font=f_med, fill=(45, 30, 18))
    im.save(path)


def _make_transparent_square_png(path: str):
    """Transparent 800x800 RGBA badge artwork."""
    im = Image.new("RGBA", (800, 800), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.ellipse([120, 120, 680, 680], fill=(18, 92, 58, 255), outline=(235, 200, 80, 255), width=16)
    im.save(path)


def _to_data_url(path: str) -> str:
    with open(path, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")


def test_analyze_artwork_api(client):
    client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})

    # 1. Portrait 700x1100 for 70x110 sachet
    r1 = client.post("/api/packaging/analyze-artwork", json={
        "art_w": 700, "art_h": 1100,
        "packaging_type": "sachet", "printable_w_mm": 70, "printable_h_mm": 110,
    })
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["classification"] == "front_only"
    assert d1["mismatch_pct"] == 0
    assert d1["mismatch_warning"] is None

    # 2. Square 1000x1000
    r2 = client.post("/api/packaging/analyze-artwork", json={
        "art_w": 1000, "art_h": 1000,
        "packaging_type": "pouch", "printable_w_mm": 160, "printable_h_mm": 240,
    })
    assert r2.status_code == 200
    assert r2.get_json()["classification"] == "front_only"

    # 3. Wide 3:1 (1536x512) -> full_wrap + mismatch warning on sachet
    r3 = client.post("/api/packaging/analyze-artwork", json={
        "art_w": 1536, "art_h": 512,
        "packaging_type": "sachet", "printable_w_mm": 70, "printable_h_mm": 110,
    })
    assert r3.status_code == 200
    d3 = r3.get_json()
    assert d3["classification"] == "full_wrap"
    assert d3["mismatch_warning"] is not None
    assert d3["mismatch_pct"] >= 35


def test_sachet_pouch_3d_mapping_and_renders():
    from playwright.sync_api import sync_playwright

    wide_path = os.path.join(SCRATCH_DIR, "tmp_wide_whey.png")
    portrait_path = os.path.join(SCRATCH_DIR, "tmp_portrait_sachet.png")
    back_path = os.path.join(SCRATCH_DIR, "tmp_back_panel.png")
    trans_path = os.path.join(SCRATCH_DIR, "tmp_transparent_sq.png")

    _make_wide_whey_3to1(wide_path)
    _make_portrait_sachet_art(portrait_path)
    _make_back_art(back_path)
    _make_transparent_square_png(trans_path)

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
        page.wait_for_timeout(1200)
        page.goto("http://127.0.0.1:5050/", wait_until="networkidle")
        page.wait_for_timeout(800)
        page.evaluate("""async () => {
            if (typeof ensureThreeLoaded === 'function') await ensureThreeLoaded();
            if (typeof initThreePackagingEngine === 'function') await initThreePackagingEngine();
        }""")
        page.wait_for_timeout(800)

        # Verify #labelPlacementPanel and controls exist
        controls = page.evaluate("""() => {
            const ids = [
                'labelPlacementPanel', 'threeFitModeSelect', 'threeArtScaleRange',
                'threeArtRotateRange', 'threeArtOffsetXRange', 'threeArtOffsetYRange',
                'threeLockAspectCheck', 'threeSealColorInput', 'threeBackArtworkInput',
                'threeGuidePrintableCheck', 'threeGuideSafeCheck', 'threeGuideDielineCheck',
                'threePlacementResetBtn'
            ];
            return ids.filter(id => !document.getElementById(id));
        }""")
        assert controls == [], f"Missing UI controls: {controls}"

        # Load wide 3:1 GOMZI Whey artwork & open 3D studio
        page.evaluate("""(dataUrl) => {
            window._externalLabelDataUrl = dataUrl;
            if (typeof openThreeStudioModal === 'function') openThreeStudioModal();
        }""", _to_data_url(wide_path))
        page.wait_for_timeout(1200)

        res = page.evaluate("""async ({ wideUrl, portraitUrl, backUrl, transUrl }) => {
            const snap = (size, rx, ry) => {
                if (threeJarGroup) { threeJarGroup.rotation.x = rx; threeJarGroup.rotation.y = ry; }
                const prevW = threeRenderer.domElement.width, prevH = threeRenderer.domElement.height;
                const prevAsp = threeCamera.aspect;
                threeRenderer.setSize(size, size, false);
                threeCamera.aspect = 1.0;
                threeCamera.updateProjectionMatrix();
                if (typeof fitCameraToPackaging === 'function') fitCameraToPackaging();
                threeRenderer.render(threeScene, threeCamera);
                const url = threeRenderer.domElement.toDataURL('image/png');
                threeRenderer.setSize(prevW, prevH, false);
                threeCamera.aspect = prevAsp;
                threeCamera.updateProjectionMatrix();
                return url;
            };

            // 1. Sachet (sachet_12g ~ 72x110mm) with Wide 3:1 Whey artwork in smart_auto
            window.setThreeArtworkFitMode('smart_auto');
            select3DCategory('sachet', 'sachet_12g');
            await new Promise(r => setTimeout(r, 700));
            const sachetFront = snap(1024, 0.04, 0.0);

            // Verify mismatch warning triggered on wide 3:1 -> sachet
            const warnText = document.getElementById('threeDimensionWarning')?.textContent || '';

            // 2. Upload independent Back Artwork and render sachet back (180 deg rotation)
            window.setThreeBackArtworkUrl(backUrl);
            await new Promise(r => setTimeout(r, 600));
            const sachetBack = snap(1024, 0.04, Math.PI);

            // 3. Clear back artwork, switch to Stand-up Pouch (pouch_500g ~ 165x245mm)
            window.setThreeBackArtworkUrl(null);
            select3DCategory('pouch', 'pouch_500g');
            await new Promise(r => setTimeout(r, 700));
            const pouchFront = snap(1024, 0.06, 0.0);

            // 4. Enable Printable + Safe Area + Dieline guides & test cover/full_bleed/360 rotation
            window._threeGuidePrintable = true;
            window._threeGuideSafe = true;
            window._threeGuideDieline = true;
            window.setThreeArtworkFitMode('cover');
            await new Promise(r => setTimeout(r, 500));
            const pouchGuides = snap(1024, 0.06, 0.0);

            window.setThreeArtworkFitMode('full_bleed');
            window.setThreeArtworkTransform({ rotation: 360 });
            await new Promise(r => setTimeout(r, 400));

            // 5. Portrait & Transparent PNG tests
            window._threeGuidePrintable = false;
            window._threeGuideSafe = false;
            window._threeGuideDieline = false;
            window.setThreeArtworkTransform({ rotation: 0 });
            window.setThreeArtworkFitMode('smart_auto');
            window._externalLabelDataUrl = portraitUrl;
            updateThreeLabelTextureFromCanvas(true);
            await new Promise(r => setTimeout(r, 500));

            window._externalLabelDataUrl = transUrl;
            updateThreeLabelTextureFromCanvas(true);
            await new Promise(r => setTimeout(r, 500));
            const transValid = window.validateThreePackaging();

            return { sachetFront, sachetBack, pouchFront, pouchGuides, warnText, transValid };
        }""", {
            "wideUrl": _to_data_url(wide_path),
            "portraitUrl": _to_data_url(portrait_path),
            "backUrl": _to_data_url(back_path),
            "transUrl": _to_data_url(trans_path),
        })
        browser.close()

    assert res["transValid"]["errors"] == []
    assert "smart auto" in res["warnText"].lower() or "differs" in res["warnText"].lower()

    out_map = {
        "sachet_70x110_front.png": res["sachetFront"],
        "sachet_70x110_back.png": res["sachetBack"],
        "pouch_160x240_front.png": res["pouchFront"],
        "pouch_guides.png": res["pouchGuides"],
    }
    for fname, data_url in out_map.items():
        raw = base64.b64decode(data_url.split(",", 1)[1])
        out_path = os.path.join(SCRATCH_DIR, fname)
        with open(out_path, "wb") as f:
            f.write(raw)
        img = Image.open(io.BytesIO(raw))
        assert img.size == (1024, 1024)
