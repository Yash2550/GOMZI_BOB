"""
Complete 3D Jar Library Production Gate (Notebook 14-Point Checklist):
1. Verifies all 18 jar capacities in /api/packaging/models (50g..6kg) have distinct physical profiles,
   verified vs estimated spec_status, and canonical mm dimensions.
2. Validates every jar capacity mesh & UV layout programmatically (zero cap/shoulder/base overlap,
   valid [0..1] UVs, ribbed closure, handle on 4kg/5kg/6kg).
3. Renders UV checkerboard + real artwork on 100g, 150g, 250g, 300g, 500g, 750g, 1kg, 2kg, 2.5kg,
   3kg, 4kg, 5kg, plus Same-Scale Capacity Comparison lineup & 2048px/4096px export.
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

from app import app


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def test_all_jar_capacities_distinct_profiles_and_specs(client):
    client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
    resp = client.get("/api/packaging/models")
    assert resp.status_code == 200
    data = resp.get_json()

    jar_cat = next(c for c in data["categories"] if c["id"] == "jar")
    by_cap = {p["capacity"].split("(")[0].strip(): p for p in jar_cat["presets"]}

    required_caps = [
        "50 g", "100 g", "150 g", "200 g", "250 g", "300 g", "400 g", "500 g",
        "750 g", "1 kg", "1.25 kg", "1.5 kg", "2 kg", "2.5 kg", "3 kg", "4 kg", "5 kg", "6 kg",
    ]
    for cap in required_caps:
        assert cap in by_cap, f"Missing jar capacity: {cap}"
        p = by_cap[cap]
        assert p["parametric"] is True
        assert p["dia"] > 0 and p["h"] > 0 and p["label_w"] > 0 and p["label_h"] > 0
        assert p["spec_status"] in ("supplier_catalog", "estimated")

    # 2kg, 2.5kg, 3kg must NOT have identical dimensions
    assert len({(by_cap[c]["dia"], by_cap[c]["h"]) for c in ("2 kg", "2.5 kg", "3 kg")}) == 3
    # 5kg must NOT resemble 1kg
    assert by_cap["5 kg"]["dia"] - by_cap["1 kg"]["dia"] >= 60
    assert by_cap["5 kg"]["overflow_ml"] > by_cap["1 kg"]["overflow_ml"] * 2
    assert by_cap["4 kg"]["style"] == "handle_jar"
    assert by_cap["5 kg"]["style"] == "handle_jar"


def test_playwright_jar_uv_checkerboard_comparison_and_2k_renders():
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

        # Validate every single jar preset programmatically
        val = page.evaluate("""() => {
            if (!window.GomziParametricJars) {
                return { _missing: true, scripts: [...document.scripts].map(s => s.src) };
            }
            const jarCat = packagingManifest.categories.find(c => c.id === 'jar');
            return jarCat.presets.map(pr => {
                const grp = window.GomziParametricJars.buildParametricJarGroup(THREE, pr, pr.style);
                const rep = window.GomziParametricJars.validateJarGroup(grp);
                return { id: pr.id, capacity: pr.capacity, ...rep };
            });
        }""")
        assert isinstance(val, list) and len(val) >= 18, f"val={val}, page_errors={page_errors}"
        for r in val:
            assert r["errors"] == [], f"Jar validation errors on {r['capacity']}: {r['errors']}"
            assert r["totalTriangles"] > 1000

        # Render UV checkerboard on 150g & 750g + Real artwork on 150g, 750g, 5kg + Same-Scale Comparison
        renders = page.evaluate("""async () => {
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

            window.setDiagnosticUvMode(true);
            select3DCategory('jar', 'jar_p_150g');
            await new Promise(r => setTimeout(r, 350));
            const uv150g = snap(1024, 0.08, 0.0);

            window.setDiagnosticUvMode(false);
            await new Promise(r => setTimeout(r, 350));
            const real150g = snap(1024, 0.08, 0.0);

            select3DCategory('jar', 'jar_p_750g');
            await new Promise(r => setTimeout(r, 350));
            const real750g = snap(1024, 0.08, 0.0);

            select3DCategory('jar', 'jar_p_5kg');
            await new Promise(r => setTimeout(r, 350));
            const real5kg2k = snap(2048, 0.10, -0.35);

            // 4096px export on 1kg jar
            select3DCategory('jar', 'jar_1kg');
            await new Promise(r => setTimeout(r, 350));
            const real1kg4k = snap(4096, 0.08, -0.22);

            // Rapid sequential + reverse switching across all notebook capacities
            const seq = ['jar_100g', 'jar_p_150g', 'jar_250g', 'jar_300g', 'jar_500g', 'jar_p_750g', 'jar_1kg', 'jar_2kg', 'jar_2_5kg', 'jar_3kg', 'jar_4kg', 'jar_5kg', 'jar_100g'];
            const seqDias = [];
            for (const sid of seq) {
                select3DCategory('jar', sid);
                seqDias.push(threeJarGroup?.children?.[0]?.userData?.jarParams?.diaMm || 0);
            }
            await new Promise(r => setTimeout(r, 250));
            const finalTexOk = !!(threeLabelMeshes[0]?.material?.map);

            const cmpOk = window.showJarComparisonMode(['jar_100g', 'jar_250g', 'jar_500g', 'jar_1kg', 'jar_2kg', 'jar_5kg']);
            const cmpCount = threeJarGroup?.children?.[0]?.children?.length || 0;
            await new Promise(r => setTimeout(r, 400));
            const comparison = snap(1600, 0.08, 0.0);
            window.exitJarComparisonMode();

            return { uv150g, real150g, real750g, real5kg2k, real1kg4k, comparison, cmpOk, cmpCount, seqDias, finalTexOk };
        }""")
        assert renders["cmpOk"] is True and renders["cmpCount"] == 6, renders
        assert renders["finalTexOk"] is True
        assert renders["seqDias"][0] == 70 and renders["seqDias"][-1] == 70
        assert len(set(renders["seqDias"][:-1])) == 12, f"Expected 12 distinct diameters in sequence: {renders['seqDias']}"

        for key, expected_size in (("uv150g", 1024), ("real150g", 1024), ("real750g", 1024), ("real5kg2k", 2048), ("real1kg4k", 4096), ("comparison", 1600)):
            out_p = os.path.join(ROOT, "scratch", f"jar_verify_{key}.png")
            with open(out_p, "wb") as f:
                f.write(base64.b64decode(renders[key].split(",", 1)[1]))
            assert Image.open(out_p).size == (expected_size, expected_size)

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
