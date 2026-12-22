"""
Renders real 3D WebGL studio thumbnails (512x512 PNG) directly from each
commercial digital twin GLB file via Three.js GLTFLoader + Playwright, plus
a UV calibration grid verification render.
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from services.packaging_digital_twin_registry import COMMERCIAL_DIGITAL_TWINS


def _create_uv_calibration_png(out_path: str, w: int = 1024, h: int = 512) -> None:
    """Generates a numbered UV calibration grid with Front/Back/Left/Right/Seam markers."""
    img = Image.new("RGB", (w, h), (248, 250, 245))
    draw = ImageDraw.Draw(img)
    # Color blocks & grid
    cols = 12
    rows = 6
    cw, ch = w // cols, h // rows
    for r in range(rows):
        for c in range(cols):
            x0, y0 = c * cw, r * ch
            bg = (229, 239, 203) if (r + c) % 2 == 0 else (255, 255, 255)
            draw.rectangle([x0, y0, x0 + cw, y0 + ch], fill=bg, outline=(155, 192, 40), width=2)
            draw.text((x0 + 8, y0 + 8), f"{c+1},{r+1}", fill=(48, 56, 42))

    # Orientation markers (0.0=SEAM-L, 0.25=LEFT, 0.50=FRONT, 0.75=RIGHT, 1.0=SEAM-R)
    markers = [
        (24, h // 2, "SEAM-L"),
        (int(w * 0.25), h // 2, "LEFT"),
        (int(w * 0.50), h // 2, "FRONT ^"),
        (int(w * 0.75), h // 2, "RIGHT"),
        (w - 90, h // 2, "SEAM-R"),
    ]
    for mx, my, label in markers:
        draw.rectangle([mx - 10, my - 24, mx + 95, my + 12], fill=(24, 36, 16))
        draw.text((mx, my - 16), label, fill=(255, 255, 255))

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img.save(out_path)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main() -> None:
    thumb_dir = os.path.join(ROOT_DIR, "static", "models", "packaging", "thumbnails", "twins")
    os.makedirs(thumb_dir, exist_ok=True)
    cal_path = os.path.join(ROOT_DIR, "static", "models", "packaging", "twins", "uv_calibration_grid.png")
    _create_uv_calibration_png(cal_path)

    port = _find_free_port()

    class QuietHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=ROOT_DIR, **kwargs)

        def log_message(self, format, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), QuietHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    html_harness = os.path.join(ROOT_DIR, "static", "models", "packaging", "twins", "_thumb_renderer.html")
    with open(html_harness, "w", encoding="utf-8") as f:
        f.write(
            """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8"/>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/loaders/GLTFLoader.js"></script>
</head>
<body style="margin:0;background:#F8FAF5;">
<canvas id="c" width="512" height="512" style="width:512px;height:512px;display:block;"></canvas>
<script>
window.renderGlbThumbnail = async function(glbUrl, calTexUrl) {
  const canvas = document.getElementById('c');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true, alpha: false });
  renderer.setSize(512, 512, false);
  renderer.outputEncoding = THREE.sRGBEncoding;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#F8FAF5');

  const key = new THREE.DirectionalLight(0xffffff, 1.45);
  key.position.set(2.2, 3.4, 3.0);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xeaf4ff, 0.75);
  fill.position.set(-2.5, 1.8, 2.0);
  scene.add(fill);
  const rim = new THREE.DirectionalLight(0x9bc028, 0.55);
  rim.position.set(0.0, 2.5, -3.0);
  scene.add(rim);
  scene.add(new THREE.HemisphereLight(0xffffff, 0xdbe3d0, 0.85));

  const loader = new THREE.GLTFLoader();
  const gltf = await new Promise((resolve, reject) => loader.load(glbUrl, resolve, undefined, reject));
  const root = gltf.scene;

  if (calTexUrl) {
    const texLoader = new THREE.TextureLoader();
    const tex = await new Promise((resolve, reject) => texLoader.load(calTexUrl, resolve, undefined, reject));
    tex.encoding = THREE.sRGBEncoding;
    tex.flipY = false;
    root.traverse(obj => {
      if (obj.isMesh && (obj.name || '').toLowerCase().includes('label')) {
        obj.material = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.35, metalness: 0.0 });
      }
    });
  }

  scene.add(root);
  const box = new THREE.Box3().setFromObject(root);
  const center = box.getCenter(new THREE.Vector3());
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  const radius = Math.max(0.02, sphere.radius);

  const camera = new THREE.PerspectiveCamera(34, 1.0, 0.005, 50);
  const dist = (radius / Math.sin((34 * Math.PI / 180) * 0.5)) * 1.18;
  camera.position.set(center.x + dist * 0.24, center.y + dist * 0.20, center.z + dist * 0.95);
  camera.lookAt(center);
  renderer.render(scene, camera);
  return true;
};
</script>
</body>
</html>"""
        )

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="chrome",
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader"],
            )
            page = browser.new_page(viewport={"width": 512, "height": 512})
            for twin in COMMERCIAL_DIGITAL_TWINS:
                page.goto(f"http://127.0.0.1:{port}/static/models/packaging/twins/_thumb_renderer.html", wait_until="load")
                glb_url = f"/static/models/packaging/{twin['web_glb_path']}"
                page.evaluate("([u, c]) => window.renderGlbThumbnail(u, c)", [glb_url, None])
                page.wait_for_timeout(120)
                out_png = os.path.join(thumb_dir, f"{twin['asset_id']}.png")
                page.screenshot(path=out_png)
                print("Rendered thumbnail:", out_png, os.path.getsize(out_png))
            # Also render UV calibration verification shot for Pranil BPJ1000
            page.goto(f"http://127.0.0.1:{port}/static/models/packaging/twins/_thumb_renderer.html", wait_until="load")
            page.evaluate(
                "([u, c]) => window.renderGlbThumbnail(u, c)",
                ["/static/models/packaging/twins/pranil_bpj1000.glb", "/static/models/packaging/twins/uv_calibration_grid.png"],
            )
            page.wait_for_timeout(120)
            uv_cal_out = r"C:\Users\yashm\.gemini\antigravity\brain\e529363d-7411-4e87-8c9c-104126767c8b\uv_calibration_pranil_bpj1000.png"
            page.screenshot(path=uv_cal_out)
            print("Rendered UV calibration proof:", uv_cal_out, os.path.getsize(uv_cal_out))
            browser.close()
    finally:
        httpd.shutdown()
        if os.path.exists(html_harness):
            os.remove(html_harness)


if __name__ == "__main__":
    main()
