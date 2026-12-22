"""
Regression & E2E Tests for the Independent AI Design Generator Workspace:
- Separate /ai-design-generator and /design-studio routes for Customer & Admin
- Zero Three.js / WebGL / Fabric.js initialization in EMPTY / GENERATING / FAILED states
- Flat-label-first generation, multi-concept persistence, Save to My Designs, Open in Design Studio
- Conditional 3D mockup initialization ONLY after a valid label is generated + clean disposal on Clear
"""
import base64
import io
import os
import sys

import pytest
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _sample_flat_label_data_url() -> str:
    im = Image.new("RGB", (1536, 512), (32, 24, 22))
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 1496, 472], outline=(155, 192, 40), width=6)
    d.text((520, 210), "GOMZI WHEY PROTEIN 1KG", fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def test_independent_routes_and_lightweight_html():
    from app import app

    with app.test_client() as c:
        assert c.get("/ai-design-generator").status_code == 302
        assert c.get("/design-studio").status_code == 302
        assert c.get("/api/ai-generator/bootstrap").status_code == 401

        app.config["WTF_CSRF_ENABLED"] = False
        assert c.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"}).status_code == 200

        r_aig = c.get("/ai-design-generator")
        assert r_aig.status_code == 200
        html_aig = r_aig.data.decode("utf-8", errors="ignore")
        assert "Creative Studio" in html_aig
        assert "Create Packaging" in html_aig
        assert "fabric.min.js" not in html_aig
        assert "studio_core.js" not in html_aig
        assert "three.min.js" not in html_aig

        r_studio = c.get("/design-studio")
        assert r_studio.status_code == 200
        html_studio = r_studio.data.decode("utf-8", errors="ignore")
        assert "fabric.min.js" in html_studio
        assert "studio_core.js" in html_studio


def test_ai_generator_api_generate_save_and_open_in_studio(monkeypatch):
    from app import app
    import ai_provider_service

    sample_url = _sample_flat_label_data_url()
    captured_prompts = []

    def _fake_gen(prompt, **kwargs):
        captured_prompts.append(prompt)
        return {
            "success": True,
            "provider": "gemini",
            "model": "gemini-test",
            "image_url": sample_url,
        }

    monkeypatch.setattr(ai_provider_service, "generate_packaging_artwork", _fake_gen)

    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        with app.test_client() as c:
            assert c.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"}).status_code == 200

            r_boot = c.get("/api/ai-generator/bootstrap")
            assert r_boot.status_code == 200
            boot = r_boot.get_json()
            assert boot["success"] is True
            assert len(boot["packaging_library"]) >= 17
            assert len(boot["aspect_ratios"]) >= 23
            assert "previous_designs" in boot

            r_prev = c.get("/api/ai-generator/previous-designs")
            assert r_prev.status_code == 200
            assert r_prev.get_json()["success"] is True

            from ai_generator_routes import _adapt_aspect_ratio_for_provider
            assert _adapt_aspect_ratio_for_provider("12:1") == "4:1"
            assert _adapt_aspect_ratio_for_provider("4.16:1") == "4:1"
            assert _adapt_aspect_ratio_for_provider("2:3") == "2:3"

            r_gen = c.post("/api/ai-generator/generate", json={
                "prompt": "Chocolate whey protein 1kg wrap label",
                "category": "product_label",
                "style_preset": "sports_nutrition",
                "aspect_ratio": "3:1",
                "concepts_count": 2,
                "product_info": {"brand_name": "GOMZI", "product_name": "Whey Isolate", "net_weight": "1 kg"},
            })
            assert r_gen.status_code == 200
            gdata = r_gen.get_json()
            assert gdata["success"] is True
            cpts = gdata["session"]["concepts"]
            assert len(cpts) == 2
            assert cpts[0]["image_url"] != cpts[1]["image_url"]
            assert "FLAT 2D PRINT-READY PACKAGING ARTWORK" in captured_prompts[0]

            r_open = c.post("/api/ai-generator/open-in-studio", json={
                "session_id": gdata["session"]["id"],
                "title": "Whey Isolate 1kg",
                "image_url": cpts[0]["image_url"],
                "width_mm": 245,
                "height_mm": 95,
                "category": "product_label",
            })
            assert r_open.status_code == 201
            odata = r_open.get_json()
            assert odata["redirect_url"].startswith("/design-studio?project_id=")

            # Re-opening same session_id reuses the same project_id (no duplicates)
            r_open2 = c.post("/api/ai-generator/open-in-studio", json={
                "session_id": gdata["session"]["id"],
                "title": "Whey Isolate 1kg",
                "image_url": cpts[0]["image_url"],
                "width_mm": 245,
                "height_mm": 95,
            })
            assert r_open2.status_code == 201
            assert r_open2.get_json()["project_id"] == odata["project_id"]

            # Seeded templates 1..11 previews must return 200 (never 404)
            assert c.get("/api/templates/assets/1/preview").status_code == 200
            assert c.get("/api/templates/assets/11/preview").status_code == 200
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf
        import sqlite3
        from services.results_sync_service import DB_PATH, RESULTS_DIR
        with sqlite3.connect(DB_PATH, timeout=15) as conn:
            for row in conn.execute("SELECT design_id, relative_path, thumbnail_rel_path FROM results_gallery_items WHERE file_size = 5328 AND original_filename LIKE 'aigen_%'"):
                for rel in (row[1], row[2]):
                    if rel:
                        fp = os.path.join(RESULTS_DIR, rel.replace("/", os.sep))
                        if os.path.isfile(fp):
                            os.remove(fp)
            conn.execute("DELETE FROM results_gallery_items WHERE file_size = 5328 AND original_filename LIKE 'aigen_%'")
            conn.commit()


def test_playwright_conditional_3d_and_studio_bridge():
    import urllib.request
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    sample_url = _sample_flat_label_data_url()

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "customer@gomzi.local")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "customer123")
        page.click("button[type='submit']")
        page.wait_for_url("**/customer/**", timeout=15000)

        # Open independent AI Design Generator workspace
        page.goto("http://127.0.0.1:5050/ai-design-generator", wait_until="networkidle")
        page.wait_for_timeout(800)

        # 1. EMPTY state assertions: NO Three.js, NO Fabric.js, NO 3D canvas
        init_state = page.evaluate("""() => ({
            lifecycle: window.__aigLifecycleState,
            hasThree: typeof window.THREE !== 'undefined',
            hasFabric: typeof window.fabric !== 'undefined',
            resultsVisible: document.getElementById('aigResultsWorkspace')?.classList.contains('visible'),
            canvas3dCount: document.querySelectorAll('#aig3dViewport canvas').length,
        })""")
        assert init_state["lifecycle"] == "EMPTY"
        assert init_state["hasThree"] is False
        assert init_state["hasFabric"] is False
        assert init_state["resultsVisible"] is False
        assert init_state["canvas3dCount"] == 0

        # 2. Failed generation must NOT initialize 3D
        page.route("**/api/ai-generator/generate", lambda route: route.fulfill(
            status=502,
            content_type="application/json",
            body='{"success": false, "error": "Simulated provider failure"}',
        ))
        page.fill("#aigPromptInput", "Test chocolate whey label")
        page.click("#aigGenerateBtn")
        page.wait_for_timeout(800)
        fail_state = page.evaluate("""() => ({
            lifecycle: window.__aigLifecycleState,
            hasThree: typeof window.THREE !== 'undefined',
            canvas3dCount: document.querySelectorAll('#aig3dViewport canvas').length,
        })""")
        assert fail_state["lifecycle"] == "FAILED"
        assert fail_state["hasThree"] is False
        assert fail_state["canvas3dCount"] == 0

        # 3. Successful generation -> flat label shown AND conditional 3D initializes
        page.unroute("**/api/ai-generator/generate")
        page.route("**/api/ai-generator/generate", lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=__import__("json").dumps({
                "success": True,
                "session": {
                    "id": "aigen_pw_test",
                    "title": "Whey Isolate Chocolate",
                    "category": "product_label",
                    "aspect_ratio": "3:1",
                    "width_mm": 245,
                    "height_mm": 95,
                    "selected_concept_id": "cpt_1",
                    "concepts": [
                        {"concept_id": "cpt_1", "image_url": sample_url, "width": 1536, "height": 512, "provider": "gemini"},
                        {"concept_id": "cpt_2", "image_url": sample_url, "width": 1536, "height": 512, "provider": "gemini"},
                    ],
                },
            }),
        ))
        page.click("#aigGenerateBtn")
        page.wait_for_function("() => document.querySelectorAll('#aig3dViewport canvas').length === 1", timeout=20000)

        gen_state = page.evaluate("""() => ({
            lifecycle: window.__aigLifecycleState,
            hasThree: typeof window.THREE !== 'undefined',
            resultsVisible: document.getElementById('aigResultsWorkspace')?.classList.contains('visible'),
            previewSrcLen: (document.getElementById('aigActivePreviewImg')?.src || '').length,
            conceptCount: document.querySelectorAll('#aigConceptsGrid .aig-concept-tile').length,
            pkgModelCount: document.querySelectorAll('#aigPackagingGrid .aig-pkg-card').length,
            ratioChipCount: document.querySelectorAll('#aigRatioChips .aig-chip').length,
            engineOptionCount: document.querySelectorAll('#aigModelSelect option:not([disabled])').length,
        })""")
        assert gen_state["resultsVisible"] is True
        assert gen_state["hasThree"] is True
        assert gen_state["previewSrcLen"] > 100
        assert gen_state["conceptCount"] == 2
        assert gen_state["pkgModelCount"] >= 17
        assert gen_state["ratioChipCount"] >= 23
        assert gen_state["engineOptionCount"] >= 11

        # 3a. Voice-to-Prompt UI panel + Gujarati transcript append preserves existing prompt
        page.click("#aigVoiceBtn")
        assert page.locator("#aigVoicePanel").evaluate("el => el.classList.contains('open')")
        page.fill("#aigVoiceTranscript", "૧ કિલો ચોકલેટ વ્હે પ્રોટીન લેબલ")
        page.click("#aigVoiceAppendBtn")
        assert "૧ કિલો ચોકલેટ વ્હે પ્રોટીન લેબલ" in page.input_value("#aigPromptInput")
        assert "Test chocolate whey label" in page.input_value("#aigPromptInput")

        # 3b. Custom dimension ratio calculation & 3D presentation mode switching
        page.fill("#aigWidthInput", "400")
        page.fill("#aigHeightInput", "100")
        page.dispatch_event("#aigWidthInput", "input")
        assert "4.00:1" in page.text_content("#aigCalculatedRatioBadge")

        page.click('#aig3dPresentationModes [data-pres="lineup"]')
        page.wait_for_timeout(200)
        assert page.locator('#aig3dPresentationModes [data-pres="lineup"]').evaluate("el => el.classList.contains('active')")

        was_expanded = page.locator("#aigResultsGrid").evaluate("el => el.classList.contains('aig-3d-expanded')")
        page.click("#aig3dExpandBtn")
        is_expanded = page.locator("#aigResultsGrid").evaluate("el => el.classList.contains('aig-3d-expanded')")
        assert is_expanded is (not was_expanded)

        # 4. Clear / New Design disposes 3D and returns to EMPTY
        page.click("#aigNewDesignBtn")
        page.wait_for_timeout(300)
        clr_state = page.evaluate("""() => ({
            lifecycle: window.__aigLifecycleState,
            resultsVisible: document.getElementById('aigResultsWorkspace')?.classList.contains('visible'),
            canvas3dCount: document.querySelectorAll('#aig3dViewport canvas').length,
        })""")
        assert clr_state["lifecycle"] == "EMPTY"
        assert clr_state["resultsVisible"] is False
        assert clr_state["canvas3dCount"] == 0

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()


def test_playwright_video_workflow_open_in_studio_and_3d_sync():
    import urllib.request
    from playwright.sync_api import sync_playwright

    try:
        urllib.request.urlopen("http://127.0.0.1:5050/login", timeout=2)
    except Exception:
        pytest.skip("Live Flask server on port 5050 is not reachable")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5050/login", wait_until="domcontentloaded")
        page.fill("input[name='identifier'], #loginIdentifier, input[type='text']", "customer@gomzi.local")
        page.fill("input[name='password'], #loginPassword, input[type='password']", "customer123")
        page.click("button[type='submit']")
        page.wait_for_url("**/customer/**", timeout=15000)

        page.goto("http://127.0.0.1:5050/ai-design-generator", wait_until="networkidle")
        page.wait_for_selector("#aigPrevDesignsGrid .aig-prev-card", timeout=10000)

        # Verify previous creation thumbnails load cleanly (naturalWidth > 0)
        thumb_stats = page.evaluate("""() => {
            const imgs = Array.from(document.querySelectorAll('#aigPrevDesignsGrid .aig-prev-thumb'));
            return {
                total: imgs.length,
                broken: imgs.filter(i => i.complete && i.naturalWidth === 0).length
            };
        }""")
        assert thumb_stats["total"] > 0
        assert thumb_stats["broken"] == 0

        # Click "3D Mockup" on first previous creation, then "Open in Design Studio"
        page.click("#aigPrevDesignsGrid .aig-prev-card:first-child [data-action='mockup']")
        page.wait_for_function("() => document.querySelectorAll('#aig3dViewport canvas').length === 1", timeout=20000)
        page.click("#aigOpenStudioBtn")
        page.wait_for_url("**/design-studio?project_id=*", timeout=15000)

        # Inside Design Studio: canvas must NOT be blank, artwork & 3D texture must be synced
        page.wait_for_function(
            "() => typeof canvaCanvas !== 'undefined' && canvaCanvas && canvaCanvas.getObjects().length > 0",
            timeout=15000,
        )
        page.wait_for_timeout(800)
        studio_state = page.evaluate("""() => {
            const objs = canvaCanvas.getObjects();
            const imgObj = objs.find(o => o.assetType === 'full_label_artwork' || o.type === 'image');
            const has3dTex = (typeof threeLabelMeshes !== 'undefined' && threeLabelMeshes.length > 0 && !!threeLabelMeshes[0]?.material?.map);
            return {
                objCount: objs.length,
                hasImageObj: !!imgObj,
                imgW: imgObj ? (imgObj.width || 0) : 0,
                has3dTex,
            };
        }""")
        assert studio_state["objCount"] > 0
        assert studio_state["hasImageObj"] is True
        assert studio_state["imgW"] > 0
        assert studio_state["has3dTex"] is True

        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()


def test_results_folder_sync_and_gallery_actions():
    import sqlite3
    import uuid
    from app import app
    from services.results_sync_service import DB_PATH, RESULTS_DIR, sync_results_folder

    # 1. Idempotent sync of all existing images in results/
    s1 = sync_results_folder(wait=True)
    assert s1["discovered"] >= 80
    assert s1["valid"] >= 80
    assert s1["corrupted"] == []

    s2 = sync_results_folder(wait=True)
    assert s2["newly_imported"] == 0

    # 2. Manually drop a new PNG into results/, sync, test gallery actions & /results-assets/, then clean up
    tmp_name = f"manual_test_{uuid.uuid4().hex[:8]}.png"
    tmp_path = os.path.join(RESULTS_DIR, tmp_name)
    im = Image.new("RGBA", (600, 300), (221, 235, 192, 255))
    im.save(tmp_path, format="PNG")

    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        with app.test_client() as c:
            assert c.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"}).status_code == 200

            r_sync = c.post("/api/ai-generator/results/sync")
            assert r_sync.status_code == 200
            assert r_sync.get_json()["stats"]["newly_imported"] >= 1

            r_prev = c.get(f"/api/ai-generator/previous-designs?q={tmp_name}")
            assert r_prev.status_code == 200
            items = r_prev.get_json()["items"]
            assert len(items) == 1
            it = items[0]
            assert it["image_url"].startswith("/results-assets/")
            assert c.get(it["image_url"]).status_code == 200
            assert c.get(it["thumbnail_url"]).status_code == 200

            did = it["design_id"]
            assert c.post(f"/api/ai-generator/results/{did}/favourite").get_json()["is_favourite"] is True
            assert c.post(f"/api/ai-generator/results/{did}/rename", json={"title": "Renamed Whey Test"}).get_json()["title"] == "Renamed Whey Test"
            assert c.post(f"/api/ai-generator/results/{did}/archive").get_json()["success"] is True

            # Verify all 80 existing designs show in Previous Creations with 100% HTTP 200 image & thumbnail URLs
            r_all = c.get("/api/ai-generator/previous-designs?limit=60&page=1")
            assert r_all.status_code == 200
            d1 = r_all.get_json()
            assert d1["total"] == 80
            r_all2 = c.get("/api/ai-generator/previous-designs?limit=60&page=2")
            all_items = d1["items"] + r_all2.get_json()["items"]
            assert len(all_items) == 80
            for item in all_items:
                assert item["image_url"].startswith("/results-assets/")
                assert c.get(item["thumbnail_url"]).status_code == 200
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf
        if os.path.isfile(tmp_path):
            os.remove(tmp_path)
        with sqlite3.connect(DB_PATH, timeout=15) as conn:
            conn.execute("DELETE FROM results_gallery_items WHERE original_filename = ?", (tmp_name,))
            conn.commit()


def test_ai_engine_registry_and_voice_transcription(monkeypatch):
    from app import app
    import ai_generator_routes

    class _FakeResp:
        status_code = 200
        def json(self):
            return {
                "candidates": [{
                    "content": {"parts": [{"text": "મારે ૧ કિલો ચોકલેટ વ્હે પ્રોટીન લેબલ બનાવવું છે"}]}
                }]
            }

    monkeypatch.setenv("GEMINI_API_KEY", "test_key_never_exposed")
    monkeypatch.setattr(ai_generator_routes.requests, "post", lambda *a, **kw: _FakeResp())

    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        with app.test_client() as c:
            assert c.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"}).status_code == 200

            r_prov = c.get("/api/ai-generator/providers")
            assert r_prov.status_code == 200
            provs = r_prov.get_json()["providers"]
            non_text_models = [
                m["id"] for p in provs if p["id"] != "auto"
                for m in p.get("models", []) if m.get("type") != "text"
            ]
            for expected_mid in (
                "gemini-2.5-flash-image", "gemini-3-pro-image",
                "gpt-image-2.5-sunburst", "gpt-image-2.6-sunburst", "gpt-image-2.6-flare", "dall-e-3",
                "recraftv3", "reve-digitize",
                "gpt-image-2.5-flare", "nano-banana-2-lite", "edenai-openai",
            ):
                assert expected_mid in non_text_models
            assert "test_key_never_exposed" not in r_prov.get_data(as_text=True)

            # REVE Layout Digitizer returns clear 400 capability restriction for text-to-image
            r_reve = c.post("/api/ai-generator/generate", json={
                "prompt": "test", "provider": "reve", "model": "reve-digitize",
            })
            assert r_reve.status_code == 400
            assert "digitization" in r_reve.get_json()["error"].lower()

            # Manual routing strictly forwards exact provider & model (e.g. openai / gpt-image-2.6-sunburst)
            import ai_provider_service
            routed = {}
            def _fake_routed(**kw):
                routed.update(kw)
                return {"success": True, "provider": kw["provider_id"], "model": kw["model_id"], "image_url": _sample_flat_label_data_url()}
            monkeypatch.setattr(ai_provider_service, "generate_packaging_artwork", _fake_routed)
            r_gpt = c.post("/api/ai-generator/generate", json={
                "prompt": "whey isolate label", "provider": "openai", "model": "gpt-image-2.6-sunburst", "aspect_ratio": "3:1", "concepts_count": 1,
            })
            assert r_gpt.status_code == 200
            assert routed["provider_id"] == "openai"
            assert routed["model_id"] == "gpt-image-2.6-sunburst"

            # Manual invalid provider rejection
            r_bad = c.post("/api/ai-generator/generate", json={"prompt": "test", "provider": "nonexistent_engine"})
            assert r_bad.status_code == 400

            # Empty audio rejected cleanly
            r_empty = c.post("/api/ai-generator/transcribe", data={})
            assert r_empty.status_code == 400

            # Valid Gujarati audio transcription fallback
            fake_audio = (io.BytesIO(b"RIFF" + b"\x00" * 400), "voice.webm", "audio/webm")
            r_tr = c.post("/api/ai-generator/transcribe", data={"audio": fake_audio, "language": "gu-IN"}, content_type="multipart/form-data")
            assert r_tr.status_code == 200
            tdata = r_tr.get_json()
            assert tdata["success"] is True
            assert "ચોકલેટ" in tdata["transcript"]
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf
        import sqlite3
        from services.results_sync_service import DB_PATH, RESULTS_DIR
        with sqlite3.connect(DB_PATH, timeout=15) as conn:
            for row in conn.execute("SELECT design_id, relative_path, thumbnail_rel_path FROM results_gallery_items WHERE file_size = 5328 AND original_filename LIKE 'aigen_%'"):
                for rel in (row[1], row[2]):
                    if rel:
                        fp = os.path.join(RESULTS_DIR, rel.replace("/", os.sep))
                        if os.path.isfile(fp):
                            os.remove(fp)
            conn.execute("DELETE FROM results_gallery_items WHERE file_size = 5328 AND original_filename LIKE 'aigen_%'")
            conn.commit()
