"""
Real CPU/Memory Benchmark & Multi-Engine OCR / Smart Import Acceptance Suite.
Generates:
  - docs/screenshots/auto_ocr_editable_canvas.png
  - docs/examples/reconstructed_editable_sample.svg
"""
import io
import json
import os
import socket
import sys
import threading
import time
from xml.etree import ElementTree as ET

import psutil
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app
from reconstruction_engine.capability_probe import probe_system_capabilities
from reconstruction_engine.ocr_router import detect_available_ocr_engines, fuse_ocr_results, normalize_ocr_item
from reconstruction_engine.security_validator import sanitize_svg_strict, validate_uploaded_file
from reconstruction_engine.smart_importer import detect_file_type_strict


def _make_bmp_bytes() -> bytes:
    im = Image.new("RGB", (600, 220), (245, 242, 232))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, 580, 200], fill=(37, 55, 42))
    d.text((40, 60), "GOMZI BIOTIN 15 MG", fill=(255, 255, 255))
    d.text((40, 110), "60 CAPSULES | MRP Rs.999", fill=(230, 240, 200))
    buf = io.BytesIO()
    im.save(buf, format="BMP")
    return buf.getvalue()


def main():
    os.makedirs(os.path.join(ROOT, "docs", "screenshots"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "docs", "examples"), exist_ok=True)

    proc = psutil.Process(os.getpid())
    client = app.test_client()
    results = []

    def record(name: str, passed: bool, detail: str = ""):
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))
        results.append({"name": name, "passed": passed, "detail": detail})
        assert passed, f"Failed: {name} ({detail})"

    # 1. Capability & OCR engine probe
    engines = detect_available_ocr_engines()
    caps = probe_system_capabilities(force_refresh=True)
    record(
        "Runtime OCR engine & capability probe",
        (engines["rapidocr"] or engines["easyocr"]) and "ocr_engines" in caps,
        f"engines={engines}",
    )

    # 2. OCR Fusion unit test (deduplication + numeric preservation)
    p = [normalize_ocr_item("15 mg", 10, 10, 80, 24, "rapidocr", 0.62)]
    s = [normalize_ocr_item("15 mg", 12, 11, 78, 23, "easyocr_tiled", 0.91)]
    fused = fuse_ocr_results(p, s)
    record(
        "Multi-engine OCR fusion deduplicates overlapping detections",
        len(fused) == 1 and fused[0]["conf"] == 0.91 and "rapidocr+easyocr_tiled" in fused[0]["engine"],
        f"fused={fused}",
    )

    # 3. Malformed SVG rejection (no unsafe regex fallback)
    bad_svg = "<svg><g><unclosed\x00\x07"
    malformed_blocked = False
    try:
        sanitize_svg_strict(bad_svg)
    except ValueError:
        malformed_blocked = True
    record("Malformed SVG with control chars cleanly rejected", malformed_blocked)

    # 4. BMP format detection & import
    bmp_bytes = _make_bmp_bytes()
    det_bmp = detect_file_type_strict(bmp_bytes, "biotin_test.bmp")
    val_bmp = validate_uploaded_file(bmp_bytes, "biotin_test.bmp")
    r_bmp = client.post(
        "/api/canva/import-design",
        data={"file": (io.BytesIO(bmp_bytes), "biotin_test.bmp"), "use_vision": "false"},
        content_type="multipart/form-data",
    )
    bmp_json = r_bmp.get_json() or {}
    record(
        "BMP magic detection & Smart Import",
        det_bmp == "bmp" and val_bmp["pixel_width"] == 600 and r_bmp.status_code == 200 and bmp_json.get("success") is True,
        f"objs={len((bmp_json.get('fabric_json') or {}).get('objects', []))}",
    )

    # 5. Benchmark real product labels (CPU time, RSS memory, editable objects)
    benchmarks = []
    for fname in ("label_essential_whey.jpg", "label_gomzi_creatine.jpg", "label_volt_preworkout.jpg"):
        fpath = os.path.join(ROOT, "tests", "fixtures", fname)
        with open(fpath, "rb") as f:
            raw = f.read()
        rss_before = proc.memory_info().rss / (1024 * 1024)
        t0 = time.perf_counter()
        resp = client.post(
            "/api/canva/import-design",
            data={"file": (io.BytesIO(raw), fname), "use_vision": "false"},
            content_type="multipart/form-data",
        )
        dt = time.perf_counter() - t0
        rss_after = proc.memory_info().rss / (1024 * 1024)
        dj = resp.get_json() or {}
        st = dj.get("stats") or {}
        benchmarks.append({
            "file": fname,
            "elapsed_s": round(dt, 2),
            "rss_mb": round(rss_after, 1),
            "rss_delta_mb": round(rss_after - rss_before, 1),
            "total_objects": st.get("total_objects", 0),
            "text_objects": st.get("text_objects", 0),
            "engines": dj.get("ocr_engines_used", []),
        })
        record(
            f"Benchmark {fname}",
            resp.status_code == 200 and dj.get("success") is True and st.get("text_objects", 0) >= 3,
            f"time={dt:.2f}s, rss={rss_after:.1f}MB, objs={st.get('total_objects')}, texts={st.get('text_objects')}, engines={dj.get('ocr_engines_used')}",
        )

    # 6. Export example editable SVG & validate XML
    sample_resp = client.post(
        "/api/canva/import-design",
        data={"file": (open(os.path.join(ROOT, "tests", "fixtures", "label_essential_whey.jpg"), "rb"), "label_essential_whey.jpg"), "use_vision": "false"},
        content_type="multipart/form-data",
    ).get_json()
    svg_resp = client.post(
        "/api/canva/export-vector",
        json={"fabric_json": sample_resp["fabric_json"], "format": "svg_editable", "width_mm": 160, "height_mm": 65, "filename": "reconstructed_editable_sample"},
    )
    svg_path = os.path.join(ROOT, "docs", "examples", "reconstructed_editable_sample.svg")
    with open(svg_path, "wb") as sf:
        sf.write(svg_resp.data)
    svg_root = ET.fromstring(svg_resp.data)
    text_elems = [el for el in svg_root.iter() if el.tag.endswith("text")]
    record(
        "Example Editable SVG export valid XML with <text> nodes",
        svg_resp.status_code == 200 and len(text_elems) >= 3,
        f"text_elements={len(text_elems)}, saved={svg_path}",
    )

    # 7. Playwright Screenshot of Automatic OCR + Edited Text
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    live_port = sock.getsockname()[1]
    sock.close()
    live_srv = make_server("127.0.0.1", live_port, app, threaded=True)
    threading.Thread(target=live_srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("dialog", lambda d: d.accept())
            page.goto(f"http://127.0.0.1:{live_port}/", wait_until="domcontentloaded")
            page.wait_for_function("() => typeof canvaCanvas !== 'undefined' && canvaCanvas && typeof runAutoSmartReconstruct === 'function'", timeout=25000)

            page.set_input_files("#inputUploadFullLabel", os.path.join(ROOT, "tests", "fixtures", "label_essential_whey.jpg"))
            page.wait_for_function(
                "() => typeof canvaCanvas !== 'undefined' && canvaCanvas && canvaCanvas.getObjects().some(o => o.assetType === 'original_reference')",
                timeout=90000,
            )
            # Select first editable text object and verify editing changes canvas cleanly
            edit_info = page.evaluate("""() => {
                const objs = canvaCanvas.getObjects();
                const t = objs.find(o => o.type === 'textbox' || o.type === 'i-text');
                if (!t) return null;
                const before = t.text;
                t.set('text', before + ' (EDITED)');
                canvaCanvas.setActiveObject(t);
                canvaCanvas.renderAll();
                return { before, after: t.text, total: objs.length };
            }""")
            shot_path = os.path.join(ROOT, "docs", "screenshots", "auto_ocr_editable_canvas.png")
            page.screenshot(path=shot_path)
            record(
                "Playwright automatic OCR + live text edit + screenshot",
                edit_info is not None and "(EDITED)" in edit_info["after"],
                f"edit={edit_info}, screenshot={shot_path}",
            )
            browser.close()
    finally:
        live_srv.shutdown()

    bench_path = os.path.join(ROOT, "docs", "benchmark_results.json")
    with open(bench_path, "w", encoding="utf-8") as bf:
        json.dump({"engines": engines, "benchmarks": benchmarks, "results": results}, bf, indent=2)

    print(f"\nSUMMARY: {sum(1 for r in results if r['passed'])}/{len(results)} PASSED")


if __name__ == "__main__":
    main()
