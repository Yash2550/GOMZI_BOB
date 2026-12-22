"""
Smart Product Filling & Internal Packaging Simulation Engine Verification:
1. 19 product profiles, bulk density math, scoop sizing, and overflow warning.
2. Live Playwright 3D Studio renders:
   - Creatine Open Cap + Transparent + Scoop
   - Pre-Workout Cross-Section + Half-Peeled Induction Seal
   - Whey Protein Exploded View + Scoop
   - Capsules GPU-Instanced X-Ray / Transparent View
   - Filling Animation execution with zero JS errors.
"""
import base64
import os
import sys
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.product_filling_service import (
    calculate_smart_fill,
    detect_product_from_text,
    get_fill_profiles_catalogue,
    solve_fill_height_mm,
)


def test_smart_fill_density_scoop_and_overflow_math():
    cat = get_fill_profiles_catalogue()
    assert len(cat["profiles"]) == 19
    assert len(cat["flavours"]) >= 18

    cre = calculate_smart_fill({"product_type": "creatine_monohydrate", "net_grams": 250, "dia": 94, "h": 76, "overflow_ml": 420})
    whey = calculate_smart_fill({"product_type": "whey_concentrate", "net_grams": 250, "dia": 94, "h": 126, "overflow_ml": 750})
    assert cre["product_volume_ml"] < whey["product_volume_ml"]
    assert cre["scoop"]["enabled"] is True and cre["scoop"]["scoop_g"] == 3.0
    assert whey["scoop"]["scoop_g"] == 30.0
    assert cre["solved_fill_height_mm"] > 0

    # Numerical volume-height solver monotonicity
    assert solve_fill_height_mm(0, 89.6, 55.0) == 0.0
    h1 = solve_fill_height_mm(150, 89.6, 55.0)
    h2 = solve_fill_height_mm(300, 89.6, 55.0)
    assert 0.0 < h1 < h2

    # Smart product detection must not confuse serving size with net weight
    det = detect_product_from_text("GOMZI Creatine Monohydrate Blue Raspberry Serving Size: 5g Net Wt: 250g")
    assert det["suggested_product_type"] == "creatine_monohydrate"
    assert det["suggested_flavour"] == "blue_raspberry"
    assert det["suggested_net_grams"] == 250.0

    # Overflow check: 500g Whey inside compact 420ml Creatine tub must trigger overflow_warning
    ov = calculate_smart_fill({"product_type": "whey_concentrate", "net_grams": 500, "dia": 94, "h": 76, "overflow_ml": 420})
    assert ov["overflow_warning"] is True
    assert ov["recommended_container"] is not None
    assert ov["recommended_container"]["overflow_ml"] > 420

    caps = calculate_smart_fill({"product_type": "capsules", "unit_count": 60, "dia": 70, "h": 80, "overflow_ml": 240})
    assert caps["form"] == "capsules" and caps["fill_pct"] > 10.0


def test_playwright_smart_fill_modes_renders_and_animation():
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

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

        page.evaluate("""async () => {
            if (typeof ensureThreeLoaded === 'function') await ensureThreeLoaded();
            if (typeof initThreePackagingEngine === 'function') await initThreePackagingEngine();
        }""")
        page.wait_for_timeout(1000)

        out = page.evaluate("""async () => {
            const snap = (w, h, rx, ry) => {
                if (threeJarGroup) { threeJarGroup.rotation.x = rx; threeJarGroup.rotation.y = ry; }
                const prevW = threeRenderer.domElement.width, prevH = threeRenderer.domElement.height;
                const prevAsp = threeCamera.aspect;
                threeRenderer.setSize(w, h, false);
                threeCamera.aspect = w / h;
                threeCamera.updateProjectionMatrix();
                if (typeof fitCameraToPackaging === 'function') fitCameraToPackaging();
                threeRenderer.render(threeScene, threeCamera);
                const url = threeRenderer.domElement.toDataURL('image/png');
                threeRenderer.setSize(prevW, prevH, false);
                threeCamera.aspect = prevAsp;
                threeCamera.updateProjectionMatrix();
                return url;
            };

            const res = {};
            // 1. 250g Creatine: Open Lifted Cap + Normal Opaque Hollow Mouth + White Powder + Scoop
            select3DCategory('jar', 'jar_250g_creatine');
            await new Promise(r => setTimeout(r, 250));
            await window.applySmartFillToActiveJar({
                enabled: true, product_type: 'creatine_monohydrate', flavour: 'unflavoured',
                auto_fill: true, cap_state: 'open_lifted', inspection_mode: 'normal',
                scoop_placement: 'inside_powder', seal_state: 'removed'
            });
            res.creatine_open = snap(900, 900, 0.58, -0.28);

            // 1b. 250g Creatine: True Top View (cap beside jar)
            await window.applySmartFillToActiveJar({
                enabled: true, product_type: 'creatine_monohydrate', flavour: 'unflavoured',
                auto_fill: true, cap_state: 'open_beside', inspection_mode: 'normal',
                scoop_placement: 'inside_powder', seal_state: 'removed'
            });
            res.creatine_top = snap(900, 900, 1.45, 0.0);

            // 1c. 250g Creatine: Crisp Transparent Inspection (non-washed-out)
            await window.applySmartFillToActiveJar({
                enabled: true, product_type: 'creatine_monohydrate', flavour: 'unflavoured',
                auto_fill: true, cap_state: 'open_lifted', inspection_mode: 'transparent',
                scoop_placement: 'inside_powder', seal_state: 'removed'
            });
            res.creatine_transparent = snap(900, 900, 0.42, -0.32);

            // 2. 250g Pre-Workout: Cross-Section + Fruit Punch + Half-Peeled Seal
            select3DCategory('jar', 'jar_250g');
            await new Promise(r => setTimeout(r, 250));
            await window.applySmartFillToActiveJar({
                enabled: true, product_type: 'preworkout', flavour: 'fruit_punch',
                auto_fill: true, cap_state: 'open_lifted', inspection_mode: 'cross_section',
                scoop_placement: 'inside_powder', seal_state: 'peeled'
            });
            res.preworkout_cross = snap(900, 900, 0.28, -0.35);

            // 3. 1kg Whey Concentrate: Exploded View + Rich Chocolate + Intact Seal
            select3DCategory('jar', 'jar_1kg');
            await new Promise(r => setTimeout(r, 250));
            await window.applySmartFillToActiveJar({
                enabled: true, product_type: 'whey_concentrate', flavour: 'rich_chocolate',
                auto_fill: true, cap_state: 'exploded', inspection_mode: 'transparent',
                scoop_placement: 'inside_powder', seal_state: 'intact'
            });
            res.whey_exploded = snap(900, 900, 0.22, -0.30);

            // 4. 100g Capsules: Transparent View + GPU-Instanced Capsules
            select3DCategory('jar', 'jar_p_100g');
            await new Promise(r => setTimeout(r, 250));
            await window.applySmartFillToActiveJar({
                enabled: true, product_type: 'capsules', flavour: 'unflavoured',
                auto_fill: true, cap_state: 'open_beside', inspection_mode: 'transparent',
                scoop_placement: 'hidden', seal_state: 'none'
            });
            res.capsules_xray = snap(900, 900, 0.25, -0.25);

            // 5. Trigger Filling Animation
            window.playSmartFillAnimation();
            await new Promise(r => setTimeout(r, 400));

            return { res, hasAttachment: !!window._lastActiveJarRoot?.getObjectByName('SmartFillAttachment') };
        }""")

        assert out["hasAttachment"] is True
        for name, data_url in out["res"].items():
            out_p = os.path.join(ROOT, "scratch", f"smart_fill_{name}.png")
            with open(out_p, "wb") as f:
                f.write(base64.b64decode(data_url.split(",", 1)[1]))
            assert os.path.getsize(out_p) > 5000

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
