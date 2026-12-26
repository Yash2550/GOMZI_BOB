# Native Photo Studio integration

## Scope and provenance

This branch is based on PR #5 (feature/label-review-studio, 5ce851c796d56f3f03a2441bdcc6f97bc0addd8a).
The supplied GOMZI HTML editor is hosted as `static/photo_editor.html` using the
repository's existing ag-psd vendor library. The supplied screenshot is the
visual reference, not an editable source label. The remote did not contain
feature/photo-studio or the user's local uncommitted six-file patch; this
integration does not purport to recreate, overwrite or commit that patch.
PR #5 used `static/js/photo_studio.js`, not `gomzi_photo_studio.js`.

## Workflows

- Native Photo Studio opens by default for both user roles. The existing Basic
  Photo Studio remains available and preserves its original workflow.
- Open an image or editable GOMZI project directly in Native; alternatively
  open the current Design Studio canvas as a raster copy. Native editing does
  not mutate the original Design Studio canvas.
- Send an explicit PNG snapshot plus editable project to the host. Download
  the project locally, insert the PNG as a new Design Studio layer, or start
  a new OCR review document. Sending a snapshot is not saving to the server.
- Photopea opens in a separate tab only after confirmation; no artwork is
  automatically sent to a third party.
- Native project data stays in the editing session unless explicitly exported.
  Browser recents/autosave are disabled when hosted inside the application
  to avoid retaining private art across account switches.

## Capability and verification boundaries

| Area | Implemented scope | Boundary |
| --- | --- | --- |
| Editing | Supplied layer-based Canvas editor, selections, brush, clone, heal, gradients, masks, transforms, blend modes, adjustment layers, history, shapes and pen | Not every individual tool has automated coverage |
| Typography | Live editable text, character controls, custom fonts and style presets including Gold/Metal in native project | Original artwork and production font files not supplied; no guarantee of exact reconstruction or font matching |
| Inpainting | Worker-based selection restoration, constrained sampling and fail-closed donor handling; changes limited to selection | Not a replacement for missing Python multi-mask engine, independently drawn donor/exclusion masks, OCR-aware protection or model segmentation |
| Interoperability | PNG and editable GOMZI project snapshot, native PSD import/export, existing basic/editor OCR review and Photoshop workflows retained | PSD feature fidelity varies; no real Photoshop installation tested |
| Packaging | Original Design Studio integration and raster copy/layer exchange | No new live 3D texture sync, AI/CDR/EPS editing, or production CMYK/ICC/PDF certification; existing packaging pipeline not changed |
| Persistence | Explicit editable local project downloads | Account-scoped native projects and server autosave not implemented |
| Safety | Same-origin window/source checks on handoff, image/project input limits, bounded worker ROI/timeout, immutable source on worker failure | Not a complete security or large-document performance audit |

## Targeted verification

Run from repository root with Python dependencies (Playwright, Jinja2, Pillow,
psd-tools and existing application dependencies) plus a local Chromium executable.

```sh
python -m unittest discover -s tests -p 'test_label_review.py' -v
python -m unittest discover -s tests -p 'test_photoshop_bridge.py' -v
node tests/photoshop_jsx.cjs
node tests/native_photo_inpaint.cjs
CHROMIUM=/path/to/chromium python tests/native_photo_studio_browser.py
CHROMIUM=/path/to/chromium python tests/photo_studio_browser.py
CHROMIUM=/path/to/chromium PYTHONPATH=. python tests/label_review_browser.py
CHROMIUM=/path/to/chromium python tests/photoshop_browser.py
CHROMIUM_PATH=/path/to/chromium PYTHONPATH=. python tests/studio_upload_sizes.py
```

Browser tests exercise real Chromium with synthetic artwork and mocked unrelated
server endpoints. Worker and export tests execute actual editor code; the native
PSD export is parsed independently. OCR handoff tests use fixtures/stubs, not
real-world OCR accuracy benchmarks. Real-world multi-label corpus, Windows
Photoshop, production deployment and complete repository suite remain separate
acceptance gates. No merge to main is included.
