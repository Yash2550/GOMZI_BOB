# GOMZI BOB PRO V14.0 — Bug Register

| Bug ID | Severity | Area | Root Cause | Status |
|---|---|---|---|---|
| G3D-001 | P0 | AI Studio `/ai-design-generator` | `renderPackagingLibrary()` card click handler did not invoke `rebuild3DPackagingMesh()` | VERIFIED |
| G3D-002 | P0 | `buildSingleContainerMesh()` | Missing dispatch for `bottle`, `dropper_bottle`, `stick_pack`, `carton`; fell through to `GomziParametricJars` | VERIFIED |
| G3D-003 | P0 | `rebuild3DPackagingMesh()` | Cleared `t.group` before async `TextureLoader.load()` finished; no request token | VERIFIED |
| G3D-004 | P1 | `fitGroupToCamera()` | Sphere-based distance left tall/wide models ~50% of viewport | VERIFIED |
| G3D-008/009/016 | P1 | Artwork UV mapping | Raw 3:1 wide label stretched on narrow bottles/pouches/sachets/cartons | VERIFIED |
| G3D-012 | P1 | Bottles / Dropper | Rendered via jar builder instead of bottle/dropper geometry | VERIFIED |
| G3D-013 | P1 | Carton Box | Rendered via plain box + 2 floating planes | VERIFIED |
| G3D-020 | P0 | Sachet 9 sizes | `Number(undefined) ?? fallback` evaluated to `NaN` in `flexible_packaging_engine.js` | VERIFIED |
| G3D-021 | P1 | AI Studio PBR lighting | `ai_generator.js` lacked `PMREMGenerator` studio env map, `ACESFilmicToneMapping`, and `SRGBColorSpace` output | VERIFIED |
| G3D-022 | P1 | AI Studio WebGL reliability | `ai_generator.js` lacked `webglcontextlost` / `webglcontextrestored` recovery handlers | VERIFIED |
| G3D-023 | P2 | External video audit | `20261218-0939-23.6701671.mp4` not found on local disk | BLOCKED |
