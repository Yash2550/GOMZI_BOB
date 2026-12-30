# Vector Studio V4 — launch and verify

The Design Studio opens with the drawing ribbon, large canvas, object inspector, and collapsed optional drawer. AI artwork is a separate drawer, 3D preview is an independent inspector tab, and PSD remains in Photo Studio. The top menu shows **Vector Studio V4 · Ready** after both the native vector modules and canvas are loaded.

This release is on `recovery/design-studio-vector`. A running server from `main` will continue serving its own template and assets until the local project is updated. Refreshing the old branch cannot retrieve these changes.

## Windows: safely try the release

In the original repository, first check `git status --short`. Do not discard or overwrite uncommitted work. Stop if you have local changes and cannot safely switch branches. If clean:

```powershell
git fetch origin recovery/design-studio-vector
git switch --track origin/recovery/design-studio-vector
```

If that local branch already exists, switch to it and use `git pull --ff-only origin recovery/design-studio-vector`. Do not force reset. Run `Start-Vector-Studio.cmd` from this checkout. It uses port 5051 by default so a previous process on 5050 cannot mask the new UI. Keep the original local environment/database backed up; do not copy secrets into Git. Install missing project requirements in the Python environment if necessary.

Check `http://127.0.0.1:5051/static/studio-release.json` for `vector-4`, then open the UI and look for the visible Draw/Shaping/Text & color/Arrange & print ribbon and readiness label. Existing projects should continue to use their existing file data; the operation controls open in the editor rather than overwriting them.

## Verification

- `node tests/vector_ops_geometry.cjs`
- `node tests/vector_geometry.cjs`
- `node tests/vector_svg_node.cjs`
- `node tests/vector_ai_safety.cjs`
- `python tests/vector_workspace_release.py`
- For actual Chromium: `node tests/vector_ops_playwright.cjs` (Playwright and Chromium must be installed). Set `CHROMIUM_EXECUTABLE` to the browser binary when needed, and `GOMZI_SCREENSHOT` to save the browser fixture screenshot.

The browser fixture exercises the production command handlers but is not the full authenticated app or live AI backend. Curved boolean operations, native CDR/AI round-trip, ICC/spot-color printing, and broad real-file fidelity remain explicitly unverified.

If you have a venv in an older nested project folder, launch the updated root project, not the old app. In PowerShell from the updated root, set `$env:GOMZI_PYTHON = (Resolve-Path '.\NEWWWW - Copy - Copy\venv\Scripts\python.exe').Path` and run `.\Start-Vector-Studio.cmd`. Its working directory remains the updated root. Do not commit local credentials or database changes.
