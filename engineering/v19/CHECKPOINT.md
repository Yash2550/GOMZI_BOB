# GOMZI BOB PRO V19.0 — Editable SVG & PDF Import Engine Checkpoint

## Confirmed Existing Root Causes
1. `static/js/studio_modules.js` line 221: `if (svgTooLarge && (cj.backgroundImageUrl || data.thumbnail))` silently falls back to `openImageAsFullLabel(...)` (flattening large SVGs into a single raster image).
2. `static/js/studio_modules.js` line 246: `fabric.util.groupSVGElements(objs, opts)` wraps all SVG elements into one group (only attempting ungroup for `<= 2500` objects).
3. `services/template_import_service.py` line 206 uses `page.get_pixmap(dpi=200)` for preview rendering, and previously there was no unified canonical object-level SVG/PDF inspector API returning immutable SHA-256 checksums, physical `mm` units, OCG layers, and honest content classification.

## New Production Code Added
- `services/v19_editable_import_service.py` (built on installed `lxml 6.1.3` + `pymupdf 2.2`, zero new installs):
  - `parse_svg_to_canonical_document()` — hardened XMLParser (`resolve_entities=False`, `no_network=True`, `load_dtd=False`), blocks `<script>`, `<foreignObject>`, `on*` event attributes, external URLs, and XXE/DTD declarations; preserves groups, z-order, nested transforms, inherited styles, live `<text>`, vector shapes, `<image>`, gradients, clipPaths, masks, physical `mm`/`cm`/`in`/`pt`/`pc`/`px` dimensions, and `original_sha256`.
  - `parse_pdf_to_canonical_document()` — extracts `MediaBox`/`CropBox`/`TrimBox`/`BleedBox` in `mm`, vector paths (`page.get_drawings()`), live text spans (`page.get_text("dict")`), embedded image metadata (`page.get_images(full=True)`), and OCG layers (`doc.get_ocgs()`); accurately classifies `VECTOR_PDF`, `TEXT_PDF`, `MIXED_PDF`, `RASTER_ONLY_PDF`, `OUTLINED_TEXT_PDF`, `MULTI_PAGE_PDF`, `ENCRYPTED_PDF`, and `MALFORMED_PDF`.
  - `inspect_uploaded_artwork()` — unified content-based dispatcher supporting all 4 import modes (`NATIVE_EDITABLE`, `MAXIMUM_FIDELITY`, `ADVANCED_RECONSTRUCTION`, `ORIGINAL_PRESERVATION`).
- `app.py`: Added `POST /api/v19/import/inspect` (50 MiB limit) and allowlisted `"/api/v19/"` in `shared_customer_paths` (default-deny RBAC).
- `tests/test_v19_editable_import.py`: Unit + security (XXE/XSS/SSRF) + PDF raster/encrypted + API RBAC tests.

## Verified Test Result
- `task-7008`: `tests/test_v19_editable_import.py` — **5 passed in 5.56s**.

## Notes / Limitations
- Restart `python app.py` on `http://127.0.0.1:5050` to expose `/api/v19/import/inspect` on the live process.
- Commercial dual-licensing review of PyMuPDF/Ghostscript and CorelDRAW/Illustrator proprietary fixture testing remain outside this local session.
