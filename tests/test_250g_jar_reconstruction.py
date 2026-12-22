"""
250g Commercial Jar Reconstruction Verification & Visual Gate:
1. Verifies 8 product-specific 250g profiles & density-aware /api/packaging/resolve-container.
2. Renders empty & GOMZI-labelled 250g Creatine, Pre-Workout, BCAA (Original GOMZI), and Whey Protein
   across Front, Side, Top, and 3/4 views.
3. Renders same-scale comparison of 100g, 150g, 200g, 205g, 250g, 300g, 500g.
"""
import base64
import os
import sys
import urllib.request

import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.packaging_catalogue_service import resolve_container_for_product


def test_250g_product_specific_profiles_and_density_resolution():
    cre = resolve_container_for_product("creatine", 250)
    pre = resolve_container_for_product("preworkout", 250)
    bcaa = resolve_container_for_product("bcaa", 250)
    eaa = resolve_container_for_product("eaa", 250)
    whey = resolve_container_for_product("whey", 250)
    iso = resolve_container_for_product("whey_isolate", 250)
    mg = resolve_container_for_product("mass_gainer", 250)
    col = resolve_container_for_product("collagen", 250)

    assert cre["recommended_profile"]["preset_id"] == "jar_250g_creatine"
    assert pre["recommended_profile"]["preset_id"] == "jar_250g"
    assert bcaa["recommended_profile"]["preset_id"] == "jar_250g_bcaa"
    assert eaa["recommended_profile"]["preset_id"] == "jar_250g_eaa"
    assert whey["recommended_profile"]["preset_id"] == "jar_250g_whey"
    assert iso["recommended_profile"]["preset_id"] == "jar_250g_whey_isolate"
    assert mg["recommended_profile"]["preset_id"] == "jar_250g_mass_gainer"
    assert col["recommended_profile"]["preset_id"] == "jar_250g_collagen"

    # Creatine (94x76) & Pre-Workout (94x87) must be wide-mouth (dia > h), Whey (94x126) taller
    assert cre["recommended_profile"]["dia"] > cre["recommended_profile"]["h"]
    assert pre["recommended_profile"]["dia"] > pre["recommended_profile"]["h"]
    assert whey["recommended_profile"]["h"] > whey["recommended_profile"]["dia"]


def test_playwright_250g_variants_multiview_and_same_scale_comparison():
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

        # Verify API /api/packaging/resolve-container & /api/packaging/models
        api_chk = page.evaluate("""async () => {
            const m = await (await fetch('/api/packaging/models', { cache: 'no-store' })).json();
            const rCre = await (await fetch('/api/packaging/resolve-container?product_type=creatine&net_grams=250')).json();
            const rPre = await (await fetch('/api/packaging/resolve-container?product_type=preworkout&net_grams=250')).json();
            return {
                candCount: (m.candidate_250g_containers || []).length,
                jarPresets250: (m.categories.find(c => c.id === 'jar')?.presets || []).filter(x => x.grams === 250).map(x => x.id),
                creId: rCre.recommended_profile?.preset_id,
                preId: rPre.recommended_profile?.preset_id,
            };
        }""")
        assert api_chk["candCount"] == 6
        assert len(api_chk["jarPresets250"]) == 8
        assert api_chk["creId"] == "jar_250g_creatine"
        assert api_chk["preId"] == "jar_250g"

        # Render Front, Side, Top, 3/4 views for 250g Creatine, Pre-Workout, BCAA, Whey + Same-Scale Comparison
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

            const results = {};
            const targets = [
                ['creatine', 'jar_250g_creatine'],
                ['preworkout', 'jar_250g'],
                ['bcaa', 'jar_250g_bcaa'],
                ['whey', 'jar_250g_whey'],
            ];
            for (const [key, pid] of targets) {
                select3DCategory('jar', pid);
                await new Promise(r => setTimeout(r, 250));
                threeLabelMeshes.forEach(m => { m.visible = false; });
                results[`${key}_empty_front`] = snap(800, 800, 0.05, 0.0);
                results[`${key}_empty_3q`] = snap(800, 800, 0.14, -0.45);
                results[`${key}_empty_side`] = snap(800, 800, 0.05, 1.57);
                results[`${key}_empty_top`] = snap(800, 800, 1.25, 0.0);
                threeLabelMeshes.forEach(m => { m.visible = true; });
                results[`${key}_label_front`] = snap(800, 800, 0.08, -0.18);
            }

            // Same-Scale Comparison: 100g, 150g, 200g, 205g, 250g (Pre-Workout), 300g, 500g
            const cmpOk = window.showJarComparisonMode([
                'jar_p_100g', 'jar_p_150g', 'jar_p_200g', 'jar_p_205g', 'jar_250g', 'jar_300g', 'jar_500g'
            ]);
            const cmpCount = threeJarGroup?.children?.[0]?.children?.length || 0;
            await new Promise(r => setTimeout(r, 350));
            results['same_scale_100_to_500'] = snap(1600, 900, 0.08, 0.0);
            window.exitJarComparisonMode();

            return { results, cmpOk, cmpCount };
        }""")

        assert out["cmpOk"] is True and out["cmpCount"] == 7
        for name, data_url in out["results"].items():
            out_p = os.path.join(ROOT, "scratch", f"jar250_{name}.png")
            with open(out_p, "wb") as f:
                f.write(base64.b64decode(data_url.split(",", 1)[1]))
            assert os.path.getsize(out_p) > 5000

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
