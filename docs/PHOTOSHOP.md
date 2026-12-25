# Photoshop in GOMZI Studio

## Windows desktop, including original multi-GB PSB files

1. Install the licensed desktop application through [Adobe Creative Cloud](https://helpx.adobe.com/download-install/apps/download-install-apps/creative-cloud-apps/download-creative-cloud-apps.html). Open Photoshop once and sign in. Check that the document has finished downloading or syncing to this PC. Keep an untouched backup.
2. With the existing GOMZI Windows environment installed, stop any previous local instance on the same port. Run Start-Photoshop-Studio.cmd from the repository. This starts the normal local app with the optional picker for this process. It does not install Adobe, register a protocol, mount an ISO or change global settings.
3. On this PC, open http://127.0.0.1:5050/design-studio (adjust for PORT) and sign in with an active admin or authorized designer account. Open Import or Export → Photoshop (PSD / PSB) → Open local PSD / PSB in Photoshop. Select the trusted document in the Windows file dialog. The same picker can open a Studio PSD saved in Downloads.
4. Work in Photoshop. Use Save As to keep the original safe. Retain PSB when the file exceeds PSD limits. To update Studio, export an RGB PNG copy and use Add Photoshop file. The native document stays on the workstation. There is no automatic sync.

Only use desktop mode for a private PC running the app interactively on loopback. The picker requires Windows Python with Tk, a standard Program Files/Adobe/Adobe Photoshop */Photoshop.exe installation, and same-origin access without a proxy. The bridge checks installation location, not license status. If multiple installations exist the last matching folder by name is used. The endpoint only requests a picker, with no confirmation that Photoshop opened the file. No web paths or artwork are accepted. The helper checks the file signature and version in six bytes, then gives Photoshop the path. This is not a full document integrity check. To disable, stop the launcher and start the app normally with GOMZI_PHOTOSHOP_DESKTOP unset.

## Studio browser workflow for customers and admins

Open **Export → Photoshop (PSD / PSB) → Download layered PSD**. Open the downloaded file in Photoshop. Each visible top-level object or group exports as a raster layer at the Studio artboard's pixel size. Text is rasterized. The original Studio project and existing OCR text export remain available. Save the project separately. The exchange is intended for editing copies, not color-managed print masters.

From **Import → Photoshop (PSD / PSB) → Add Photoshop file**, choose a compatible 8-bit RGB document with a saved composite, or PNG. The merged preview becomes a new layer fitted to the current page. It can cover the original layers. Toggle its visibility or undo. Studio's regular save workflow stores these image layers. The browser decoder itself does not upload the PSD/PSB. Select **Import separate pixel layers** to add visible simple normal-blend raster layers as one undo step. The importer checks the combined pixels against the saved composite, rejects incompatible results, and assigns safe generic layer names. Use desktop Photoshop for masks, groups, live type, adjustments, smart objects, native effects, other color modes and very large documents. Keep the native master separately.

Use a desktop browser with Worker and OffscreenCanvas. Import limits are 64 MiB, 8192 px per side and 16 MP. Separate import supports up to 80 visible layers and 16 MP total decoded layer area. Layered export supports up to 150 layers, with 32 million pixels budgeted across full artboards including the composite. These memory limits apply only to this exchange. There is no minimum HD requirement. A large PSB should go directly to Photoshop. A hosted customer uses their own Photoshop through download and re-import. The optional PC picker is never exposed to remote customers.

## Verification

From the project environment run:

    python -m unittest discover -s tests -p "test_photoshop_bridge.py" -v

For the browser test use a separate test environment with jinja2, playwright, psd-tools and Chromium. Set CHROMIUM to a browser executable if needed. Run:

    python tests/photoshop_browser.py

The browser test renders the Studio template and scripts with unrelated endpoints stubbed. The independent PSD reader validates the composite and pixel layers. The bridge tests mock Windows process launch. For final Windows verification check native Cancel, a small trusted PSD, a large local PSB, Save As and a PNG return layer. Verify native file access stays unavailable on the shared server. Keep the desktop flag off in hosted deployments.

The worker loads only a local bundle. To reproduce it in an isolated npm workspace install ag-psd@34.2.9 and esbuild@0.25.12 and run:

    npx --no-install esbuild node_modules/ag-psd/dist/index.js --bundle --platform=browser --global-name=agPsd --minify --outfile=static/js/vendor/ag-psd-34.2.9.min.js

Retain the adjacent third-party license notices. No npm install is required for runtime.
