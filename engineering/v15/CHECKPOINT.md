# GOMZI BOB PRO V15.0 — Checkpoint & Release Summary

- **Branch**: `main`
- **Build ID**: `v15.0` (`static/js/gomzi_3d_core.js`, `templates/ai_generator.html`, `templates/customer/portal.html`)
- **Active Local Server**: `http://127.0.0.1:5050` (HTTP 200 OK on `/login`)

## Completed in V15.0 Pass
- **GPU Resource Disposal Hardening** (`static/js/gomzi_3d_core.js`): Upgraded `disposeObject3D()` with `Set`-deduplicated disposal across geometries, materials, and texture maps (`map`, `normalMap`, `roughnessMap`, `metalnessMap`, `alphaMap`, `emissiveMap`, `aoMap`, `bumpMap`, `clearcoatNormalMap`), plus safe `ImageBitmap.close()` cleanup for detached/loaded bitmaps.
- **Packaging Registry Inventory** (`engineering/v15/PACKAGING_REGISTRY_AUDIT.md`): Verified `91` enriched presets (`jar`: 39, `pouch`: 25, `sachet`: 19, `bottle`: 5, `box`: 3).
- **Cache-Busting**: Updated `gomzi_3d_core.js?v=15.0` in `templates/ai_generator.html` and `templates/customer/portal.html`.

## Prior Verified Foundation (V12–V14)
- Sachet 9-capacity `sideSealMm = NaN` fix (`flexible_packaging_engine.js`).
- Strict category dispatch + Carton-to-Jar fix + transactional `buildToken` swapping (`ai_generator.js`).
- Dedicated `parametric_bottle_engine.js` & `parametric_carton_engine.js` (6-panel carton).
- `Box3` projected camera fitting & nondestructive `createFittedLabelTexture()`.
- Offline `PMREMGenerator` studio environment (`0x1f241f`), `ACESFilmicToneMapping` (`exposure = 0.88`), `SRGBColorSpace`, and `webglcontextlost`/`webglcontextrestored` recovery.

## Executed Test Results
- `task-6834`: `tests/test_v13_unified_3d_engine.py` — **1 passed in 95.30s** (`buildId == 'v15.0'`, all 8 packaging categories, `gold_foil` PBR, and 100-transition rapid switching stress test with bounded GPU geometry count).
- `task-6853`: `tests/test_ai_generator_workspace.py` + `tests/test_ocr_pipeline_benchmark.py` — **10 passed in 234.05s** (after updating `#aig3dExpandBtn` toggle assertion to match Signature Studio default-expanded `3d` mode).
- `task-6813`: `test_csrf_security_recovery.py`, `test_openai_integration.py`, `test_digital_twin_registry.py`, `test_parametric_packaging.py`, `test_mockup_selector_modal.py`, `test_platform_e2e.py`, `test_system_health_and_ci.py` — all passed (the 1 earlier failure in `test_ai_generator_workspace.py` is now fixed & verified in `task-6853`).

## External / Remaining Items
- Screen recording `20261218-0939-23.6701671.mp4` is not present on local disk.
- Vendor STEP CAD files, paid live AI generation, and remote deployment are outside this local environment.
