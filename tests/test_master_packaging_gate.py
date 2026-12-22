"""
Master Packaging Engine Gate:
1. Product-specific bulk density container resolution (creatine 500g != whey 500g).
2. Unlabelled empty jar renders (100g, 1kg, 5kg) for silhouette & closure inspection.
3. 100-iteration rapid capacity switching stress test (zero JS errors, zero stale state).
4. Binary GLB export validation (glTF v2 magic + valid scene nodes).
"""
import base64
import json
import os
import struct
import sys
import urllib.request

import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.packaging_catalogue_service import resolve_container_for_product


def test_product_density_resolves_different_containers_for_same_weight():
    cre = resolve_container_for_product("creatine", 500)
    whey = resolve_container_for_product("whey", 500)
    assert cre["required_container_ml"] < whey["required_container_ml"]
    assert cre["recommended_profile"]["overflow_ml"] < whey["recommended_profile"]["overflow_ml"]


def test_playwright_empty_jars_100_switch_stress_and_glb_export():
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
        page.wait_for_url("http://127.0.0.1:5050/**", timeout=15000)
        page.wait_for_load_state("networkidle", timeout=15000)
        if "/login" in page.url:
            page.goto("http://127.0.0.1:5050/", wait_until="networkidle")
        page.wait_for_timeout(1200)

        page.evaluate("""async () => {
            if (typeof ensureThreeLoaded === 'function') await ensureThreeLoaded();
            if (typeof initThreePackagingEngine === 'function') await initThreePackagingEngine();
        }""")
        page.wait_for_timeout(1000)

        # 1. Render unlabelled empty matte-black HDPE jars (100g, 205g, 250g, 1kg, 5kg) + labelled 205g
        empty_renders = page.evaluate("""async () => {
            const snapJar = async (pid, rx, ry, hideLabel) => {
                select3DCategory('jar', pid);
                await new Promise(r => setTimeout(r, 250));
                if (hideLabel) threeLabelMeshes.forEach(m => { m.visible = false; });
                if (threeJarGroup) { threeJarGroup.rotation.x = rx; threeJarGroup.rotation.y = ry; }
                const prevW = threeRenderer.domElement.width, prevH = threeRenderer.domElement.height;
                const prevAsp = threeCamera.aspect;
                threeRenderer.setSize(1024, 1024, false);
                threeCamera.aspect = 1.0;
                threeCamera.updateProjectionMatrix();
                if (typeof fitCameraToPackaging === 'function') fitCameraToPackaging();
                threeRenderer.render(threeScene, threeCamera);
                const url = threeRenderer.domElement.toDataURL('image/png');
                threeLabelMeshes.forEach(m => { m.visible = true; });
                threeRenderer.setSize(prevW, prevH, false);
                threeCamera.aspect = prevAsp;
                threeCamera.updateProjectionMatrix();
                const params = threeJarGroup?.children?.[0]?.userData?.jarParams || {};
                return { url, params };
            };
            const e100 = await snapJar('jar_100g', 0.10, -0.22, true);
            const e205 = await snapJar('jar_p_205g', 0.10, -0.22, true);
            const l205 = await snapJar('jar_p_205g', 0.10, -0.18, false);
            const e250 = await snapJar('jar_250g', 0.10, -0.22, true);
            const e1kg = await snapJar('jar_1kg', 0.10, -0.22, true);
            const e5kg = await snapJar('jar_5kg', 0.10, -0.35, true);
            return { e100, e205, l205, e250, e1kg, e5kg };
        }""")
        assert empty_renders["e205"]["params"].get("diaMm") == 92
        assert empty_renders["e205"]["params"].get("hMm") == 98
        for k in ("e100", "e205", "l205", "e250", "e1kg", "e5kg"):
            fname = "labelled_jar_205g.png" if k == "l205" else f"empty_jar_{k}.png"
            out_p = os.path.join(ROOT, "scratch", fname)
            with open(out_p, "wb") as f:
                f.write(base64.b64decode(empty_renders[k]["url"].split(",", 1)[1]))
            assert Image.open(out_p).size == (1024, 1024)

        # 2. 100-iteration rapid capacity switching stress test
        stress = page.evaluate("""() => {
            const ids = ['jar_100g', 'jar_p_150g', 'jar_250g', 'jar_300g', 'jar_500g', 'jar_p_750g', 'jar_1kg', 'jar_2kg', 'jar_2_5kg', 'jar_3kg', 'jar_p_4kg', 'jar_5kg'];
            const t0 = performance.now();
            for (let i = 0; i < 100; i++) {
                select3DCategory('jar', ids[i % ids.length]);
            }
            select3DCategory('jar', 'jar_1kg');
            const elapsedMs = performance.now() - t0;
            const finalDia = threeJarGroup?.children?.[0]?.userData?.jarParams?.diaMm || 0;
            return { elapsedMs, finalDia, meshCount: threeBodyMeshes.length + threeLidMeshes.length + threeLabelMeshes.length };
        }""")
        assert stress["finalDia"] == 138
        assert stress["meshCount"] >= 3

        # 3. Validate binary GLB export (glTF v2 magic + JSON chunk) if GLTFExporter is loaded
        glb_res = page.evaluate("""async () => {
            if (!THREE.GLTFExporter) {
                await new Promise((resolve) => {
                    const s = document.createElement('script');
                    s.src = 'https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/exporters/GLTFExporter.js';
                    s.onload = resolve;
                    s.onerror = resolve;
                    document.head.appendChild(s);
                });
            }
            if (!THREE.GLTFExporter || !threeJarGroup) return { skipped: true };
            return await new Promise((resolve) => {
                new THREE.GLTFExporter().parse(threeJarGroup, (buf) => {
                    const u8 = new Uint8Array(buf);
                    let b64 = '';
                    for (let i = 0; i < u8.length; i++) b64 += String.fromCharCode(u8[i]);
                    resolve({ skipped: false, byteLength: u8.length, b64: btoa(b64) });
                }, { binary: true });
            });
        }""")
        if not glb_res.get("skipped"):
            raw_glb = base64.b64decode(glb_res["b64"])
            assert len(raw_glb) > 10000
            magic, version, total_len = struct.unpack("<III", raw_glb[:12])
            assert magic == 0x46546C67 and version == 2 and total_len == len(raw_glb)
            json_len, json_type = struct.unpack("<II", raw_glb[12:20])
            assert json_type == 0x4E4F534A
            gltf_json = json.loads(raw_glb[20:20 + json_len].decode("utf-8"))
            node_names = [n.get("name", "") for n in gltf_json.get("nodes", [])]
            assert any("ParametricBody" in n for n in node_names)
            assert any("ParametricCap" in n for n in node_names)
            assert any("ParametricLabel" in n for n in node_names)

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()
