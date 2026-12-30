# Design Studio V7 — launch and verify

The Design Studio opens with the drawing ribbon, large canvas, object inspector, and collapsed optional drawer. AI artwork is a dedicated fifth ribbon tab connected to the AI assistant, 3D preview is an independent inspector tab, and PSD remains in Photo Studio. The top menu shows **Design Studio V7 · Ready** after both the native vector modules and canvas are loaded.

This release is on `recovery/design-studio-vector`. A running server from `main` will continue serving its own template and assets until the local project is updated. Refreshing the old branch cannot retrieve these changes.

## Windows: safely try the release

In the original repository, first check `git status --short`. Do not discard or overwrite uncommitted work. Stop if you have local changes and cannot safely switch branches. If clean:

```powershell
git fetch origin recovery/design-studio-vector
git switch --track origin/recovery/design-studio-vector
```

If that local branch already exists, switch to it and use `git pull --ff-only origin recovery/design-studio-vector`. Do not force reset. Run `Start-Vector-Studio.cmd` from this checkout. It always uses port 5050. If a previous server is listening, the launcher prints the PID and exits without stopping it. Stop the old server in its terminal with Ctrl+C; then launch from the updated root. Do not launch the nested app.py. Keep the original local environment/database backed up; do not copy secrets into Git. Install missing project requirements in the Python environment if necessary.

Check `http://127.0.0.1:5050/static/studio-release.json` for `vector-7`, then open the UI and look for the visible Draw/Shaping/Text & color/Arrange & print/AI artwork ribbon and readiness label. Existing projects should continue to use their existing file data; the operation controls open in the editor rather than overwriting them.

## Design Studio V7 workflow

- Draw, Shaping, Text & color, Arrange & print, and AI artwork share the ribbon.
- Generate, Edit, Add, Remove, Replace and Perfect Text open the existing provider/model assistant with the requested mode. OCR, tracing, clean plate, object grab, background removal and upscale invoke existing operations.
- AI result and edit previews offer Add editable trace: reconstruct only the result into a grouped, reviewable vector/text/raster scene in the current document. Trace selected handles an image layer, preserving the source. Ungroup to edit text and shapes; check OCR and fonts.
- To curves converts simple shapes to node-editable paths; curved shaping approximates single closed curves with adjustable document-pixel tolerance and retains both originals. Compound paths use even-odd fills for straight shapes. Step and repeat creates up to 20 separate copies. The AI drawer and 3D dock open only on demand; Focus canvas hides the optional panels.
- Native SVG text uses normal Fabric text editing; OCR annotations are off until explicitly enabled to review scanned text.
- Selection zoom fits actual object bounds. The hand tool and Space/middle-button drag translate the viewport rather than scrolling a fixed canvas. Snap uses a six-screen-pixel threshold against visible bounding-box edges/centers and page edges/center. Hold Alt to temporarily bypass snapping.
- Align to selection or page with six alignment choices. A single selected object aligns to the page. Gradients have editable linear/radial geometry, angle and two independently transparent color stops.
- Property and text style changes, nudging, visibility and locking invoke the normal canvas mutation/history pathway. Protected source artwork cannot be restyled by the new property controls.
- This is an original GOMZI editor; no exact proprietary UI recreation. Bounding-box snapping is not yet node/tangent/baseline snapping. Gradients support two stops, not arbitrary imported gradient editing.
- Native CDR export depends on the Windows CorelDRAW bridge. SVG/PDF-compatible import has format-specific limitations; unsupported content must never be silently presented as fully editable.

## Verification

- `node tests/vector_workspace_geometry.cjs`
- `node tests/vector_ops_geometry.cjs`
- `node tests/vector_geometry.cjs`
- `node tests/vector_svg_node.cjs`
- `node tests/vector_ai_safety.cjs`
- `python tests/vector_workspace_release.py`
- For actual Chromium: `node tests/vector_ops_playwright.cjs` (Playwright and Chromium must be installed). Set `CHROMIUM_EXECUTABLE` to the browser binary when needed, and `GOMZI_SCREENSHOT` to save the browser fixture screenshot.

The GitHub vector-browser workflow is designed to run these checks on the recovery branch and upload a screenshot after successful browser assertions. The browser fixture exercises the production command handlers but is not the full authenticated app or live AI backend. Exact Bézier boolean operations, native CDR/AI round-trip, ICC/spot-color printing, and broad real-file fidelity remain explicitly unverified.

If you have a venv in an older nested project folder, launch the updated root project, not the old app. In PowerShell from the updated root, set `$env:GOMZI_PYTHON = (Resolve-Path '.\NEWWWW - Copy - Copy\venv\Scripts\python.exe').Path` and run `.\Start-Vector-Studio.cmd`. Its working directory remains the updated root. Do not commit local credentials or database changes.

## V7 SVG-first import and Graphite appearance

- All full-document SVG uploads use the native parser instead of OCR/reconstruction. SVG physical page dimensions are retained even when display coordinates must be normalized to fit workspace bounds. Named nested SVG groups become editable groups; independently positioned simple text spans become editable text runs. Ungroup to edit group contents.
- The renderer checks the sanitized source and staged editor appearance at up to 1200 pixels. If the sample differs or a font is unresolved, a comparison dialog offers a clearly labeled editable approximation or a protected source image (text and fill/stroke can then be edited directly through SVG source; single-source SVG export downloads modified source XML, not a flattened preview). It never silently substitutes a damaged reconstruction. Compare the original and export at print size; the sample is not a pixel-perfect guarantee.
- PDF/AI/EPS reconstruction remains approximate and explicitly requires confirmation; original appearance is the recommended option when fidelity matters. Native PDF/AI round-trip and proprietary effects still need more work.
- Graphite charcoal workspace is default, and the header theme toggle persists locally. It changes editor chrome/pasteboard only, not document colors. Local Lucide icon subset is bundled under ISC license.
