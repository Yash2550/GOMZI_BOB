"""
Phase 1 — Small Commercial Supplement Jars (25g - 500g) Quality Gate:
1. Full Phase 1 capacity coverage (25g..500g including 275g, 300g Creatine/Pre-Workout, 500g Creatine/BCAA).
2. /api/packaging/qc-report & UI #threeSelectProductType density-aware resolution.
3. Closure library (tamper_evident, wide_mouth, short_ribbed, smooth_cap) & UV checkerboard renders.
4. Phase 1 same-scale lineup (50g through 500g BCAA).
"""
import base64
import os
import sys
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.packaging_catalogue_service import resolve_container_for_product


def test_phase1_small_jar_coverage_and_product_resolution():
    r300c = resolve_container_for_product("creatine", 300)
    r300p = resolve_container_for_product("preworkout", 300)
    r500c = resolve_container_for_product("creatine", 500)
    r500b = resolve_container_for_product("bcaa", 500)

    assert r300c["recommended_profile"]["preset_id"] == "jar_300g_creatine"
    assert r300p["recommended_profile"]["id"] == "p_300g"
    assert r300c["recommended_profile"]["h"] < r300p["recommended_profile"]["h"]
    assert r500c["recommended_profile"]["preset_id"] == "jar_500g_creatine"
    assert r500b["recommended_profile"]["preset_id"] == "jar_500g_bcaa"
    assert r500b["recommended_profile"]["overflow_ml"] > r500c["recommended_profile"]["overflow_ml"]


def test_playwright_phase1_ui_product_selector_uv_and_lineup():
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

        # Check QC report endpoint & UI Product Type selector
        qc = page.evaluate("""async () => {
            const r = await (await fetch('/api/packaging/qc-report', { cache: 'no-store' })).json();
            return { p1Count: r.phase1_count, gramsSet: [...new Set(r.phase1_small_jars.map(x => x.grams))] };
        }""")
        for g in (25, 50, 75, 100, 125, 150, 175, 195, 200, 205, 225, 250, 275, 300, 350, 400, 450, 500):
            assert g in qc["gramsSet"], f"Missing Phase 1 weight {g}g"

        # Test UI Product Type selector switching 250g Pre-Workout <-> 250g Creatine
        page.evaluate("select3DCategory('jar', 'jar_250g')")
        page.wait_for_timeout(200)
        page.select_option("#threeSelectProductType", "creatine")
        page.wait_for_timeout(450)
        cre_sel = page.evaluate("currentPackagingPreset")
        assert cre_sel == "jar_250g_creatine", f"Expected jar_250g_creatine, got {cre_sel}"

        page.select_option("#threeSelectProductType", "preworkout")
        page.wait_for_timeout(450)
        pre_sel = page.evaluate("currentPackagingPreset")
        assert pre_sel == "jar_250g", f"Expected jar_250g, got {pre_sel}"

        # Render Phase 1 key small jars (100g UV/empty, 300g Creatine, 300g Pre-Workout, 500g BCAA) + 10-jar lineup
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
            window.setDiagnosticUvMode(true);
            select3DCategory('jar', 'jar_p_100g');
            await new Promise(r => setTimeout(r, 250));
            res.uv100 = snap(800, 800, 0.08, 0.0);
            window.setDiagnosticUvMode(false);
            threeLabelMeshes.forEach(m => { m.visible = false; });
            res.empty100 = snap(800, 800, 0.10, -0.22);
            threeLabelMeshes.forEach(m => { m.visible = true; });

            for (const [k, pid] of [['300c', 'jar_300g_creatine'], ['300p', 'jar_300g'], ['500b', 'jar_500g_bcaa']]) {
                select3DCategory('jar', pid);
                await new Promise(r => setTimeout(r, 250));
                threeLabelMeshes.forEach(m => { m.visible = false; });
                res[`empty_${k}`] = snap(800, 800, 0.10, -0.22);
                threeLabelMeshes.forEach(m => { m.visible = true; });
                res[`label_${k}`] = snap(800, 800, 0.08, -0.18);
            }

            const cmpOk = window.showJarComparisonMode([
                'jar_p_50g', 'jar_p_100g', 'jar_p_150g', 'jar_p_195g', 'jar_p_205g',
                'jar_250g_creatine', 'jar_250g', 'jar_300g_creatine', 'jar_300g', 'jar_500g_bcaa'
            ]);
            const cmpCount = threeJarGroup?.children?.[0]?.children?.length || 0;
            await new Promise(r => setTimeout(r, 350));
            res.phase1_lineup = snap(1920, 900, 0.08, 0.0);
            window.exitJarComparisonMode();
            return { res, cmpOk, cmpCount };
        }""")
        assert out["cmpOk"] is True and out["cmpCount"] == 10
        for name, data_url in out["res"].items():
            out_p = os.path.join(ROOT, "scratch", f"phase1_{name}.png")
            with open(out_p, "wb") as f:
                f.write(base64.b64decode(data_url.split(",", 1)[1]))
            assert os.path.getsize(out_p) > 5000

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
