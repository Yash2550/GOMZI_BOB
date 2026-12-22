"""
Comprehensive V4 Regression Gate covering all 15+ Import, Print, Security, Job Queue,
CDR Dimension, and 3D Manifest defects reproduced in the deep repository audit.
"""
from __future__ import annotations

import io
import json
import os
import sys
import time

import fitz
from PIL import Image

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def test_svg_transforms_cascade_tspan_tail_6px_use_and_vertical_gradient():
    from reconstruction_engine.smart_importer import _parse_svg_transform, _apply_pt, import_native_svg

    # 1. rotate(90) on (10, 0) -> (0, 10)
    m_rot = _parse_svg_transform("rotate(90)")
    rx, ry = _apply_pt(m_rot, 10.0, 0.0)
    assert abs(rx - 0.0) < 1e-4 and abs(ry - 10.0) < 1e-4, (rx, ry)

    # 2. translate(10, 20) matrix(1,0,0,1,3,5) on (0, 0) -> (13, 25)
    m_mul = _parse_svg_transform("translate(10, 20) matrix(1,0,0,1,3,5)")
    mx, my = _apply_pt(m_mul, 0.0, 0.0)
    assert abs(mx - 13.0) < 1e-4 and abs(my - 25.0) < 1e-4, (mx, my)

    # 3. skewX(45) on (0, 10) -> (10, 10)
    m_sk = _parse_svg_transform("skewX(45)")
    sx, sy = _apply_pt(m_sk, 0.0, 10.0)
    assert abs(sx - 10.0) < 1e-4 and abs(sy - 10.0) < 1e-4, (sx, sy)

    # 4-8. Inline tspan+tail, 6px font, <use>, CSS cascade, vertical gradient
    svg = b"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1536" height="512" viewBox="0 0 1536 512">
      <defs>
        <linearGradient id="vgrad" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#ff0000"/>
          <stop offset="100%" stop-color="#0000ff"/>
        </linearGradient>
        <rect id="protoRect" x="0" y="0" width="20" height="10" fill="url(#vgrad)"/>
      </defs>
      <text x="10" y="30" font-size="6" fill="#0000ff" style="fill:#ff0000">A<tspan>B</tspan>C</text>
      <use xlink:href="#protoRect" x="40" y="50"/>
    </svg>"""
    res = import_native_svg(svg, filename="test.svg")
    objs = res["raw_objects"]
    texts = [o for o in objs if o.get("type") == "textbox"]
    rects = [o for o in objs if o.get("type") == "rect"]
    assert len(texts) == 1
    assert texts[0]["text"] == "ABC", f"Expected 'ABC', got {texts[0]['text']!r}"
    assert texts[0]["fontSize"] <= 6.5, f"6px font must not enlarge to 10px: {texts[0]['fontSize']}"
    assert texts[0]["fill"].lower() == "#ff0000", f"Inline style must win CSS cascade: {texts[0]['fill']}"
    assert len(rects) == 1, "Referenced <use> rect must be imported"
    assert isinstance(rects[0]["fill"], dict) and rects[0]["fill"]["coords"]["y2"] == 1.0 and rects[0]["fill"]["coords"]["x2"] == 0.0, rects[0]["fill"]


def test_pdf_paint_order_and_courier_font_preservation():
    from reconstruction_engine.smart_importer import import_native_pdf_or_ai

    doc = fitz.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((50, 80), "COVERED", fontname="cour", fontsize=18)
    page.draw_rect(fitz.Rect(40, 50, 180, 100), color=(1, 0, 0), fill=(1, 0, 0))
    pdf_bytes = doc.tobytes()

    res = import_native_pdf_or_ai(pdf_bytes, filename="order.pdf")
    objs = res["raw_objects"]
    t_idx = next(i for i, o in enumerate(objs) if o.get("type") == "textbox")
    v_idx = next(i for i, o in enumerate(objs) if o.get("type") == "svg_path_raw")
    assert t_idx < v_idx, f"Covered text (idx={t_idx}) must remain before covering rect (idx={v_idx}) in paint order"
    assert "cour" in objs[t_idx]["fontFamily"].lower(), f"Courier font must not become Inter: {objs[t_idx]}"


def test_security_strict_cdr_and_svg_root_event_sanitization():
    from reconstruction_engine.smart_importer import detect_file_type_strict
    from reconstruction_engine.security_validator import sanitize_svg_strict

    assert detect_file_type_strict(b"not a cdr file at all", "fake.cdr") == "unknown"
    clean_svg, warns = sanitize_svg_strict('<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect width="10" height="10"/></svg>')
    assert "onload" not in clean_svg.lower() and any("onload" in w for w in warns), clean_svg


def test_print_exporter_physical_dimensions_and_1200_dpi_bleed():
    from reconstruction_engine.print_exporter import render_print_export

    im = Image.new("RGB", (600, 300), (255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    raw = buf.getvalue()

    # 1. 600 mm @ 600 DPI -> must negotiate effective_dpi so physical width remains 600 mm
    _, _, _, meta600 = render_print_export(raw, fmt="png", dpi=600, width_mm=600.0, height_mm=300.0, bleed_mm=0.0)
    actual_w_mm = meta600["pixel_width"] * 25.4 / meta600["effective_dpi"]
    assert abs(actual_w_mm - 600.0) <= 2.0, f"Physical width drifted: {actual_w_mm} mm ({meta600})"

    # 2. 1200 DPI with 5 mm bleed -> bleed added outside trim without stretching trim
    _, _, _, meta1200 = render_print_export(raw, fmt="png", dpi=1200, width_mm=100.0, height_mm=50.0, bleed_mm=5.0)
    actual_total_w_mm = meta1200["pixel_width"] * 25.4 / meta1200["effective_dpi"]
    assert abs(actual_total_w_mm - 110.0) <= 0.5, f"1200 DPI bleed width wrong: {actual_total_w_mm} mm ({meta1200})"


def test_job_queue_cache_filename_and_failed_status():
    from reconstruction_engine.job_queue import submit_reconstruction_job, get_job_status

    def _ok_runner(b, fn, use_vision=False, progress_cb=None):
        return {"success": True, "filename": fn, "text_blocks": []}

    payload = b"unique_bytes_" + os.urandom(8)
    jid1 = submit_reconstruction_job(payload, "first_name.png", False, _ok_runner)
    for _ in range(40):
        st1 = get_job_status(jid1)
        if st1["status"] == "completed":
            break
        time.sleep(0.05)
    jid2 = submit_reconstruction_job(payload, "second_name.png", False, _ok_runner)
    for _ in range(40):
        st2 = get_job_status(jid2)
        if st2["status"] == "completed":
            break
        time.sleep(0.05)
    assert st2["result"]["filename"] == "second_name.png", st2["result"]

    def _fail_runner(b, fn, use_vision=False, progress_cb=None):
        return {"success": False, "error": "converter failed"}

    jid_fail = submit_reconstruction_job(b"fail_bytes_" + os.urandom(8), "bad.cdr", False, _fail_runner)
    for _ in range(40):
        stf = get_job_status(jid_fail)
        if stf["status"] in ("failed", "completed"):
            break
        time.sleep(0.05)
    assert stf["status"] == "failed", stf


def test_cdr_svg_wrapped_dimensions_and_3d_manifest_completeness():
    from reconstruction_engine.cdr_inspector import import_cdr_hybrid

    svg_cdr = b'<svg xmlns="http://www.w3.org/2000/svg" width="315mm" height="110mm" viewBox="0 0 315 110"><rect width="315" height="110" fill="#fff"/></svg>'
    res = import_cdr_hybrid(svg_cdr, filename="wrap_315x110.cdr")
    dims = res["cdr_inspection"]["dimensions_mm"]
    assert abs(dims["width"] - 315.0) < 1.0 and abs(dims["height"] - 110.0) < 1.0, dims

    m = json.load(open(os.path.join(ROOT_DIR, "static", "models", "packaging", "manifest.json"), "r", encoding="utf-8"))
    all_presets = [p for c in m["categories"] for p in c["presets"]]
    files = {p["file"] for p in all_presets if p.get("file")}
    for req in (
        "creatine/creatine_100g.glb", "creatine/creatine_250g.glb",
        "creatine/creatine_300g.glb", "creatine/creatine_500g.glb",
        "preworkout/preworkout_150g.glb", "preworkout/preworkout_300g.glb",
        "preworkout/preworkout_500g.glb", "pouches/standup_5kg.glb",
    ):
        assert req in files, f"Missing GLB in manifest: {req}"
    for p in all_presets:
        lw = float(p.get("label_w") or p.get("w") or 100)
        lh = float(p.get("label_h") or p.get("h") or 100)
        expected_r = lw / lh
        parts = [float(x) for x in p["recommended_ratio"].split(":")]
        actual_r = parts[0] / parts[1]
        assert abs(actual_r - expected_r) / expected_r <= 0.02, f"Ratio mismatch on {p['id']}: {p['recommended_ratio']} vs {lw}/{lh}"
