# Photo Studio

In either workspace, open **Photo Studio** immediately below **Design Studio**. On a small screen or in the customer portal, open the top-left menu first. You can also sign in and open `/design-studio#photo-studio`. The tab has its own bitmap, toolbar, preview and undo history. A link containing a project ID prioritizes the saved design.

## Bring the update to a Windows PC

The GitHub branch is `feature/label-review-studio`. A running local checkout does not update when a pull request changes. Save your work, stop the previous development server and use PowerShell from the project folder. Use the existing project Python environment. To test alongside a local version that has edits, use a separate checkout. The following commands leave the current folder alone.

```powershell
git fetch origin feature/label-review-studio
if ($LASTEXITCODE -ne 0) { throw 'Git fetch failed.' }
git worktree add --detach ..\GOMZI-PhotoStudio FETCH_HEAD
if ($LASTEXITCODE -ne 0) { throw 'Use an unused folder for the test checkout.' }
if (Test-Path .\.venv\Scripts\python.exe) { $py = (Resolve-Path .\.venv\Scripts\python.exe).Path }
elseif (Test-Path .\venv\Scripts\python.exe) { $py = (Resolve-Path .\venv\Scripts\python.exe).Path }
else { $py = (Get-Command python).Source }
Set-Location ..\GOMZI-PhotoStudio
& $py -m pip install -r requirements-labels.txt pillow-heif==1.9.0
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
$env:PORT = '5050'
$env:GOMZI_PHOTOSHOP_DESKTOP = '1'
& $py app.py
```

The parallel checkout does not copy private .env files, local SQLite data or uploaded projects. Use a development environment. The install command adds the image dependencies to the existing Python environment. For a clean Python environment install the full requirements.txt instead. Use the desktop flag only on a trusted loopback workstation. See [Photoshop setup](PHOTOSHOP.md) for the existing Windows Photoshop bridge. When the server is ready, sign in and visit [Photo Studio](http://127.0.0.1:5050/design-studio#photo-studio). If your working checkout already includes the update, start it normally or use Start-Photoshop-Studio.cmd.

## Work with a photo

- Drop an image, choose a file or take a flattened snapshot of the current design. The photo editor accepts a single image at a time. Browser-compatible files use local decoding. The existing server decoder handles TIFF, HEIC and other unsupported browser codecs where available. The 64 MiB and 32 MP limits apply to raster files. Photoshop previews require a compatible 8-bit RGB composite within the worker limits.
- Adjust brightness, contrast and saturation. Rotate, flip or center crop. Zoom changes only the preview. Use the Original toggle to compare. Undo and Redo act on the photo while this workspace is active.
- **Download PNG** stores the current result at its edited pixel dimensions. Switching tabs within the app keeps the photo in memory. A page reload loses the temporary photo.
- **Add to design as layer** preserves the existing canvas and adds a centered raster layer.
- **Edit text with OCR** sends the edited bitmap for recognition. Save the open design first. Confirm replacement to open a new, unsaved document, then choose **Check label & make layers** in Smart Edit. Review flagged text and numbers against the original before use.
- **Open local PSD in Photoshop** appears only on an eligible local admin or designer session. It opens a picker for a native working copy. Opening a PSD with **Open image** loads its merged preview.

## Regression check

Run `python tests/photo_studio_browser.py` from the repository root with Playwright Chromium, Pillow and Jinja2. Set CHROMIUM to a local browser path when needed. Optional PHOTO_QA and PSD_QA paths allow private fixtures. The test stubs unrelated services and the OCR job. No customer images are committed.
