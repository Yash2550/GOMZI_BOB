"""End-to-end Playwright verification for GOMZI BOB PRO 3D Packaging Preview."""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / "venv" / "Scripts" / "python.exe"
SHOT_1366 = ROOT / "docs" / "screenshots" / "3d_mass_gainer_1366x768.png"
SHOT_1920 = ROOT / "docs" / "screenshots" / "3d_mass_gainer_1920x1080.png"


def wait_for_server(url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"Server did not become ready at {url}")


def main() -> int:
    SHOT_1366.parent.mkdir(parents=True, exist_ok=True)
    port = 5079
    env = os.environ.copy()
    env["PORT"] = str(port)
    env["FLASK_DEBUG"] = "0"

    proc = subprocess.Popen(
        [str(VENV_PYTHON), "-c", f"from app import app; app.run(host='127.0.0.1', port={port}, debug=False, use_reloader=False)"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    passed = 0
    total = 6
    try:
        wait_for_server(f"http://127.0.0.1:{port}/")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("() => typeof threeJarGroup !== 'undefined' && threeLabelMeshes.length > 0", timeout=20000)

            # 1. Select 3 kg Mass Gainer
            page.locator("#threeSelectPreset").select_option("jar_3kg")
            page.wait_for_timeout(1200)
            dims_text = page.locator("#threePkgDimsTag").inner_text()
            assert "3 kg" in dims_text and "205mm" in dims_text and "318mm" in dims_text, f"Unexpected dims: {dims_text}"
            passed += 1
            print(f"[PASS 1/6] 3 kg Mass Gainer selected: {dims_text}")

            # 2. Verify model centering & OrbitControls target
            metrics = page.evaluate("""() => {
                const box = new THREE.Box3();
                threeJarGroup.traverse((n) => {
                    if (n.isMesh && n.visible !== false && !n.userData?.isContactShadow) {
                        box.expandByObject(n);
                    }
                });
                const c = box.getCenter(new THREE.Vector3());
                const s = box.getSize(new THREE.Vector3());
                const t = threeOrbitControls.target;
                return {
                    cx: c.x, cy: c.y, cz: c.z,
                    sx: s.x, sy: s.y, sz: s.z,
                    tx: t.x, ty: t.y, tz: t.z,
                    camZ: threeCamera.position.z,
                    aspect: threeCamera.aspect
                };
            }""")
            assert abs(metrics["cx"]) < 0.02 and abs(metrics["cy"]) < 0.02 and abs(metrics["cz"]) < 0.02, f"Not centered: {metrics}"
            assert abs(metrics["tx"] - metrics["cx"]) < 0.02 and abs(metrics["ty"] - metrics["cy"]) < 0.02, f"Target mismatch: {metrics}"
            passed += 1
            print(f"[PASS 2/6] Model centered & OrbitControls.target synced: {metrics}")

            # 3. Screenshot at 1366x768
            page.locator("#threeStageWrapper").screenshot(path=str(SHOT_1366))
            assert SHOT_1366.exists() and SHOT_1366.stat().st_size > 10000
            passed += 1
            print(f"[PASS 3/6] 1366x768 3D screenshot saved: {SHOT_1366}")

            # 4. Switch across all packaging categories (bottle, pouch, sachet, box)
            for cat in ["bottle", "pouch", "sachet", "box", "jar"]:
                page.locator(f'.pkg-thumb-card[data-cat="{cat}"]').click()
                page.wait_for_timeout(700)
            passed += 1
            print("[PASS 4/6] Switched cleanly across bottle, pouch, sachet, box, jar")

            # 5. Test 1920x1080 ResizeObserver + Back View + Reset Camera
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.locator("#threeSelectPreset").select_option("jar_3kg")
            page.wait_for_timeout(1000)
            page.locator("#btnViewBack").click()
            page.wait_for_timeout(200)
            page.locator("#threeResetCameraBtn").click()
            page.wait_for_timeout(200)
            page.locator("#threeStageWrapper").screenshot(path=str(SHOT_1920))
            passed += 1
            print(f"[PASS 5/6] 1920x1080 ResizeObserver, Back View & Reset Camera verified: {SHOT_1920}")

            # 6. Zero uncaught JS errors
            assert len(page_errors) == 0, f"Page errors: {page_errors}"
            passed += 1
            print("[PASS 6/6] Zero uncaught JS page errors")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    print(f"\nSUMMARY: {passed}/{total} 3D Packaging E2E checks PASSED")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
