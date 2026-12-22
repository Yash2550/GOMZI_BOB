# GOMZI BOB PRO V14.0 — Engineering Checkpoint

- **Branch**: `main`
- **Build ID**: `v14.0` (`static/js/gomzi_3d_core.js`, `templates/ai_generator.html`, `templates/customer/portal.html`)
- **Active Local Server**: `http://127.0.0.1:5050` (HTTP 200 OK on `/login`)
- **External Missing Inputs**: Screen recording `20261218-0939-23.6701671.mp4` is not present on local disk.

## Completed & Verified
- **G3D-001 / G3D-002 (P0)**: Carton-to-Jar mismatch fixed via `renderPackagingLibrary()` click rebuild + strict category dispatch (`jar`, `bottle`, `pouch`, `sachet`, `box`).
- **G3D-003 (P0)**: Async blank viewport fixed via monotonic `buildToken` transactional swap + `Gomzi3DCore.validateGroup()`.
- **G3D-004 (P1)**: `Box3` projected camera fitting (`fitObjectToCamera`) targeting ~78–84% viewport occupancy.
- **G3D-008/009/016 (P1)**: Nondestructive `createFittedLabelTexture()` preventing wide `3:1` artwork stretching on narrow bottles, pouches, sachets, stick packs, and cartons.
- **G3D-012 / G3D-013 (P1)**: Dedicated `parametric_bottle_engine.js` (`packer_bottle`, `liquid_bottle`, `dropper_bottle`) and `parametric_carton_engine.js` (`CartonSixPanelBody` + fold creases).
- **G3D-020 (P0)**: Sachet `sideSealMm = NaN` root cause fixed across all 9 capacities (`2g`–`100g`).
- **G3D-021 (P1)**: Added offline procedural `PMREMGenerator` studio environment (`createStudioEnvironment`, dark sweep `0x1f241f` + softboxes), `ACESFilmicToneMapping` (`exposure = 0.88`), and `SRGBColorSpace` output colour management in `ai_generator.js`.
- **G3D-022 (P1)**: Added `webglcontextlost` and `webglcontextrestored` recovery handlers in `ai_generator.js`.

## Verified Test Evidence
- `task-6779`: `tests/test_customer_portal_e2e_v11.py` passed (`1 passed`).
- `task-6796`: `tests/test_v13_unified_3d_engine.py` passed (`1 passed in 65.73s`), including all 8 packaging categories, `buildId == 'v14.0'`, `gold_foil` PBR render, and **100-transition rapid switching stress test** with bounded GPU geometry count (`<= geom_before + 15`).
- Visual proof artifacts: `v14_sachet_gold_foil.png`, `v14_dropper_bottle.png`, `v14_carton_box.png`, `v14_sachet.png`.

## Remaining / External Blockers
- Original video file `20261218-0939-23.6701671.mp4` not present locally (`G3D-023`).
- Vendor STEP CAD files and remote deployment are outside this local environment.
