# GOMZI BOB PRO V25.0 — Universal Text Editing & Template Isolation Checkpoint

## Implemented Shared Engines (Zero Label-Specific Hardcoding)
- `services/editing/text_edit_router.py`:
  - `route_text_edit()` — routes native CDR, SVG live text, PDF live text, outlined curves, raster text, and protected objects cleanly (never runs inpainting on vector text).
  - `build_pixel_locked_glyph_mask()` — tight border-ring-calibrated glyph mask protecting neighboring artwork.
  - `classify_local_background()` — classifies `solid_color`, `gradient`, or `complex_texture`.
  - `restore_local_background()` — deterministic solid fill or OpenCV `INPAINT_TELEA` strictly inside `mask`.
  - `check_old_text_residue()` — detects un-erased glyph fragments inside `mask` to prevent old/new text overlap.
- `services/templates/template_instantiator.py`:
  - `instantiate_template()` — deep-copies mutable template state into an independent customer project while retaining immutable `source_template_id`, `source_template_version`, and `original_sha256`.

## Verified Evidence
- `tests/test_v25_universal_engines.py` — **3 passed in 1.76s**.
- Existing V18–V23 baseline remains green (**24/24** backend + V22.1/V23 Playwright tests).
