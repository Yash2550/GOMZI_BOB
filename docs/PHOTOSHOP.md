# Photoshop in GOMZI Studio

## Edit inside Studio on an existing Windows Photoshop workstation

1. Use the local Windows machine with Photoshop already installed and activated. Ensure the source has finished downloading or syncing. Have enough free space for a second full file, Photoshop scratch space and a temporary merged duplicate. Prefer a private local folder. The working copy is created **beside the selected file**, so anything saved there may also sync if you choose a shared directory.
2. Run Start-Photoshop-Studio.cmd in the project folder with the existing Python environment. Stop any old local server already using this port first. Open http://127.0.0.1:5050/design-studio (adjust for PORT) as an active local admin or designer.
3. Go to **Import → Photoshop (PSD / PSB) → Edit a local PSD / PSB inside Studio**. Choose your trusted file in the Windows dialog. Studio opens a new GOMZI-… PSD or PSB copy in the installed Photoshop, which may briefly take focus. Keep Photoshop running. Return to Studio for the preview, layer search, show/hide, opacity, native text replacement, Undo, Refresh and Save copy. Complex mixed text formatting may change on replacement. Check layout before saving. Locked, background and long text layers have restricted controls.
4. **Save copy** saves the native full-size document in Photoshop. **Add preview to Studio** adds a separate raster layer up to 1800 pixels on the long side. This preview is for layout, not print output. Save the Studio project separately. Closing the panel leaves the working document open. Resume it from the same menu before refreshing the browser. A new tab, logout, process restart or four hours of inactivity may require reopening the saved file. Review and close working copies in Photoshop when finished. If an operation times out, inspect the existing copy before retrying.

This is a custom Studio panel controlling Photoshop via Windows COM and a fixed local JSX script. The entire Photoshop window, filters and advanced tool interfaces are not embedded. The original file is never modified by the in-Studio session. Browser requests supply only allowlisted operations. They cannot name a local path or send a script. A session is tied to one account and browser session, a random key, the copy path and the Photoshop document ID. Each change generates a flattened PNG proof locally. Only the preview and layer metadata return to the local browser. Previewing very large files can take time. Support is bounded at 2,000 layers, group depth 64 and 4,096 characters for inline text.

Use desktop mode only for a private interactive Windows PC, single process, direct loopback and same-origin access without a proxy. It requires Python with Tk, Windows PowerShell, a standard Program Files/Adobe/Adobe Photoshop */Photoshop.exe installation and working Photoshop.Application COM registration. The status probe checks installation location, not license or live COM availability. If multiple versions are installed, COM uses the registered version. For a manual fallback, **Open local PSD / PSB in Photoshop** sends the selected file directly to desktop Photoshop, without creating a copy. To disable desktop controls, stop the launcher and start the app normally with GOMZI_PHOTOSHOP_DESKTOP unset.

## Studio browser workflow for customers and admins

Open **Export → Photoshop (PSD / PSB) → Download layered PSD**. Open the downloaded file in Photoshop. Each visible top-level object or group exports as a raster layer at the Studio artboard's pixel size. Text is rasterized. The original Studio project and existing OCR text export remain available. Save the project separately. The exchange is intended for editing copies, not color-managed print masters.

From **Import → Photoshop (PSD / PSB) → Add Photoshop file**, choose a compatible 8-bit RGB document with a saved composite, or PNG. The merged preview becomes a new layer fitted to the current page. It can cover the original layers. Toggle its visibility or undo. Studio's regular save workflow stores these image layers. The browser decoder itself does not upload the PSD/PSB. Select **Import separate pixel layers** to add visible simple normal-blend raster layers as one undo step. The importer checks the combined pixels against the saved composite, rejects incompatible results, and assigns safe generic layer names. Use desktop Photoshop for masks, groups, live type, adjustments, smart objects, native effects, other color modes and very large documents. Keep the native master separately.

Use a desktop browser with Worker and OffscreenCanvas. Import limits are 64 MiB, 8192 px per side and 16 MP. Separate import supports up to 80 visible layers and 16 MP total decoded layer area. Layered export supports up to 150 layers, with 32 million pixels budgeted across full artboards including the composite. These memory limits apply only to this exchange. There is no minimum HD requirement. A large PSB should go directly to Photoshop. A hosted customer uses their own Photoshop through download and re-import. The optional PC picker is never exposed to remote customers.

## Verification

From the project environment run:

    python -m unittest discover -s tests -p "test_photoshop_bridge.py" -v

For the browser test use a separate test environment with jinja2, playwright, psd-tools and Chromium. Set CHROMIUM to a browser executable if needed. Run:

    python tests/photoshop_browser.py

Run node tests/photoshop_jsx.cjs for the simulated ExtendScript DOM contract. The browser test renders the Studio template and scripts with unrelated endpoints stubbed. The independent PSD reader validates the composite and pixel layers. The bridge tests mock Windows process launch. For final Windows verification check native Cancel, a small trusted PSD and a large local PSB. Check the original against a backup, edit a layer, verify the preview and Undo, save the copy, reopen that copy independently, and test adding the preview to Studio. Verify native file access stays unavailable on the shared server. Keep the desktop flag off in hosted deployments.

The worker loads only a local bundle. To reproduce it in an isolated npm workspace install ag-psd@34.2.9 and esbuild@0.25.12 and run:

    npx --no-install esbuild node_modules/ag-psd/dist/index.js --bundle --platform=browser --global-name=agPsd --minify --outfile=static/js/vendor/ag-psd-34.2.9.min.js

Retain the adjacent third-party license notices. No npm install is required for runtime.
