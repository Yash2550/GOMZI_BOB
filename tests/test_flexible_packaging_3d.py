"""
Comprehensive Verification Suite for Universal Flexible Packaging Engine:
1. Capacity & style coverage across Stand-up, Flat-Bottom, Side-Gusset, Quad-Seal,
   4-Side/3-Side/Pillow Sachets, Stick Packs, and Custom Flexible Packaging.
2. Programmatic UV island & mesh validation (zero out-of-range UVs, zero missing faces,
   independent printable panels, no zipper/gusset on sachets).
3. Playwright 3D UV Checkerboard + Real Artwork + 2048px Export renders (Front/Back/Side/Bottom).
"""
import glob
import os
import sys
import urllib.request

import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app
from services.font_registry_service import resolve_font_face


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def _build_test_whey_label(path: str):
    """Creates a realistic Whey Protein label with chocolate bottom & light top to catch any vertical streaks."""
    im = Image.new("RGB", (900, 1350), (246, 248, 242))
    draw = ImageDraw.Draw(im)
    # Dark chocolate band at bottom 22% (if edge-streaking existed, this would smear downward!)
    draw.rectangle([0, 1020, 900, 1350], fill=(78, 42, 24))
    draw.rectangle([0, 0, 900, 110], fill=(22, 40, 28))

    face = resolve_font_face(family="Inter", is_serif=False, italic=False, weight=700) or resolve_font_face(is_serif=False, italic=False, weight=400)
    f_big = ImageFont.truetype(face["file_path"], 74) if face else ImageFont.load_default()
    f_med = ImageFont.truetype(face["file_path"], 42) if face else ImageFont.load_default()
    draw.text((130, 32), "GOMZI NUTRITION", font=f_med, fill=(210, 240, 120))
    draw.text((110, 340), "ESSENTIAL WHEY", font=f_big, fill=(20, 32, 24))
    draw.text((150, 450), "24G PROTEIN · 5.5G BCAA", font=f_med, fill=(95, 130, 30))
    draw.text((190, 1130), "BELGIAN CHOCOLATE", font=f_med, fill=(250, 235, 220))
    im.save(path)


def test_pouch_and_sachet_capacity_catalogue_and_custom_api(client):
    client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
    resp = client.get("/api/packaging/models")
    assert resp.status_code == 200
    data = resp.get_json()

    cats = {c["id"]: c for c in data["categories"]}
    assert "pouch" in cats and "sachet" in cats

    pouch_caps = {p["capacity"] for p in cats["pouch"]["presets"]}
    for req in ("50 g", "100 g", "150 g", "250 g", "500 g", "750 g", "1 kg", "1.5 kg", "2 kg", "2.5 kg", "3 kg", "5 kg"):
        assert req in pouch_caps, f"Missing stand-up pouch capacity: {req}"
    for req in ("250 g (Flat-Bottom)", "500 g (Flat-Bottom)", "1 kg (Flat-Bottom)", "2 kg (Flat-Bottom)", "5 kg (Flat-Bottom)"):
        assert req in pouch_caps, f"Missing flat-bottom pouch capacity: {req}"
    for req in ("250 g (Side-Gusset)", "500 g (Side-Gusset)", "1 kg (Side-Gusset)", "2 kg (Quad-Seal)", "5 kg (Quad-Seal)"):
        assert req in pouch_caps, f"Missing side-gusset/quad-seal capacity: {req}"

    sachet_caps = {p["capacity"] for p in cats["sachet"]["presets"]}
    for req in ("2 g", "3 g", "5 g", "8 g", "10 g", "12 g", "15 g", "20 g", "25 g", "30 g", "40 g", "50 g"):
        assert req in sachet_caps, f"Missing sachet capacity: {req}"
    for req in ("2 g (Stick Pack)", "3 g (Stick Pack)", "5 g (Stick Pack)", "8 g (Stick Pack)", "10 g (Stick Pack)", "15 g (Stick Pack)", "20 g (Stick Pack)"):
        assert req in sachet_caps, f"Missing stick pack capacity: {req}"

    # Custom flexible pouch profile
    res_custom = client.post(
        "/api/packaging/custom-profile",
        json={
            "packaging_type": "pouch",
            "style": "flat_bottom",
            "capacity": "1.25 kg",
            "w": 195,
            "h": 295,
            "depth": 105,
            "top_seal_mm": 16,
            "side_seal_mm": 8,
            "zipper": True,
        },
    )
    assert res_custom.status_code == 200
    prof = res_custom.get_json()["profile"]
    assert prof["parametric"] is True
    assert prof["label_w"] == 179.0
    assert prof["w"] == 195.0 and prof["h"] == 295.0


def test_playwright_flexible_uv_checkerboard_and_2k_renders():
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    label_path = os.path.join(ROOT, "scratch", "test_whey_pouch_label.png")
    os.makedirs(os.path.dirname(label_path), exist_ok=True)
    _build_test_whey_label(label_path)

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

        # Ensure lazy Three.js 3D engine is initialized first
        page.evaluate("""async () => {
            if (typeof ensureThreeLoaded === 'function') await ensureThreeLoaded();
            if (typeof initThreePackagingEngine === 'function') await initThreePackagingEngine();
        }""")
        page.wait_for_timeout(1200)

        # Validate all 9 pouch & sachet styles programmatically
        val_report = page.evaluate("""() => {
            if (!window.GomziFlexiblePackaging || typeof THREE === 'undefined') {
                return { _missing: true, hasFlex: !!window.GomziFlexiblePackaging, hasThree: typeof THREE, url: location.href, scripts: [...document.scripts].map(s => s.src) };
            }
            const cases = [
                { cat: 'pouch', style: 'standup_zipper', preset: { w: 100, h: 150, depth: 50, style: 'standup_zipper' } },
                { cat: 'pouch', style: 'standup_nozip', preset: { w: 200, h: 300, depth: 105, style: 'standup_nozip', zipper: false } },
                { cat: 'pouch', style: 'flat_bottom', preset: { w: 235, h: 345, depth: 130, style: 'flat_bottom' } },
                { cat: 'pouch', style: 'side_gusset', preset: { w: 150, h: 330, depth: 90, style: 'side_gusset', zipper: false } },
                { cat: 'pouch', style: 'quad_seal', preset: { w: 185, h: 395, depth: 115, style: 'quad_seal', zipper: false } },
                { cat: 'sachet', style: 'four_side_seal', preset: { w: 90, h: 140, depth: 20, style: 'four_side_seal' } },
                { cat: 'sachet', style: 'three_side_seal', preset: { w: 80, h: 125, depth: 16, style: 'three_side_seal' } },
                { cat: 'sachet', style: 'pillow_sachet', preset: { w: 105, h: 165, depth: 28, style: 'pillow_sachet' } },
                { cat: 'sachet', style: 'stick_pack', preset: { w: 30, h: 130, depth: 12, style: 'stick_pack' } },
            ];
            return cases.map(c => {
                const grp = window.GomziFlexiblePackaging.buildFlexiblePackagingGroup(THREE, c.cat, c.preset, c.style);
                const rep = window.GomziFlexiblePackaging.validatePackagingGroup(grp);
                return { cat: c.cat, style: c.style, ...rep };
            });
        }""")
        assert isinstance(val_report, list) and len(val_report) == 9, f"val_report={val_report}, page_errors={page_errors}"
        for r in val_report:
            assert r["errors"] == [], f"UV/mesh errors on {r['style']}: {r['errors']}"
            assert r["totalTriangles"] > 500
            names = {m["name"] for m in r["meshes"]}
            assert "FrontPrintablePanel" in names and "BackPrintablePanel" in names
            if r["cat"] == "pouch":
                assert "BottomGusset" in names
            if r["cat"] == "sachet":
                assert "BottomGusset" not in names
                assert not any("Zipper" in n for n in names)
            if r["style"] in ("flat_bottom", "side_gusset", "quad_seal"):
                assert "LeftSidePanel" in names and "RightSidePanel" in names

        # Upload artwork to Design Studio (skip OCR by passing via external url or full label)
        page.on("dialog", lambda d: d.accept())
        page.evaluate("""(dataUrl) => {
            window._externalLabelDataUrl = dataUrl;
            if (typeof openThreeStudioModal === 'function') openThreeStudioModal();
        }""", f"data:image/png;base64,{__import__('base64').b64encode(open(label_path, 'rb').read()).decode('ascii')}")
        page.wait_for_timeout(1200)

        # Select 1kg Stand-up Pouch, render UV Checkerboard + Real Front/Back/Side/Bottom + 2048px capture
        renders = page.evaluate("""async () => {
            if (typeof select3DCategory !== 'function') return { err: 'no select3DCategory' };
            select3DCategory('pouch', 'pouch_1kg');
            await new Promise(r => setTimeout(r, 600));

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

            // 1. UV Checkerboard
            window.setDiagnosticUvMode(true);
            await new Promise(r => setTimeout(r, 300));
            const uvChecker = snap(1024, 0.08, 0.20);

            // 2. Real Artwork 2048px Front + Back + Side + Bottom
            window.setDiagnosticUvMode(false);
            await new Promise(r => setTimeout(r, 400));
            const front2k = snap(2048, 0.06, 0.0);
            const back1k = snap(1024, 0.06, Math.PI);
            const side1k = snap(1024, 0.06, Math.PI * 0.5);
            const bottom1k = snap(1024, 1.35, 0.15);

            // 3. Sachet 30g & Stick Pack 5g
            select3DCategory('sachet', 'sachet_30g');
            await new Promise(r => setTimeout(r, 500));
            const sachetFront = snap(1024, 0.08, 0.18);

            select3DCategory('sachet', 'stickpack_5g');
            await new Promise(r => setTimeout(r, 500));
            const stickFront = snap(1024, 0.08, 0.22);

            const pkgValidation = window.validateThreePackaging();
            return { uvChecker, front2k, back1k, side1k, bottom1k, sachetFront, stickFront, pkgValidation };
        }""")
        assert "err" not in renders, renders
        assert renders["pkgValidation"]["errors"] == []

        import base64
        for key in ("uvChecker", "front2k", "back1k", "side1k", "bottom1k", "sachetFront", "stickFront"):
            url = renders[key]
            assert url and url.startswith("data:image/png;base64,")
            out_p = os.path.join(ROOT, "scratch", f"verify_{key}.png")
            with open(out_p, "wb") as f:
                f.write(base64.b64decode(url.split(",", 1)[1]))
            im = Image.open(out_p)
            if key == "front2k":
                assert im.size == (2048, 2048)

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
