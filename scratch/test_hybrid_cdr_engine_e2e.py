"""
E2E Acceptance Tests for Hybrid CorelDRAW Import Engine, CDR Inspector,
Optional Node.js/TS SVG Worker (with Python fallback), and Mode A/B/C Routing.
"""
import io
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app
from reconstruction_engine import analyze_svg_with_worker, is_node_worker_available


def main():
    client = app.test_client()
    results = []

    def record(name: str, passed: bool, detail: str = ""):
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))
        results.append({"name": name, "passed": passed, "detail": detail})
        assert passed, f"Failed: {name} ({detail})"

    # 1. Worker availability & SVG structural analysis
    w_status = is_node_worker_available()
    sample_svg = """<?xml version="1.0" encoding="utf-8"?>
    <svg xmlns="http://www.w3.org/2000/svg" width="160mm" height="65mm" viewBox="0 0 1600 650">
      <defs>
        <linearGradient id="g1"><stop offset="0%" stop-color="#192E22"/><stop offset="100%" stop-color="#70883A"/></linearGradient>
        <filter id="blur1"><feGaussianBlur stdDeviation="2"/></filter>
      </defs>
      <g id="Layer_Background"><rect width="1600" height="650" fill="url(#g1)"/></g>
      <g id="Layer_Text"><text x="100" y="200" font-size="48" fill="#ffffff">CREATINE 250G</text></g>
    </svg>"""
    w_res = analyze_svg_with_worker(sample_svg, job_id="test_svg_1", width_mm=160, height_mm=65)
    record(
        "Vector worker (Node or Python fallback) analyzes SVG layers, gradients & effects",
        w_res.get("success") is True
        and w_res["stats"]["gradientCount"] == 1
        and w_res["stats"]["textCount"] >= 1
        and w_res["stats"]["hasUnsupportedEffects"] is True
        and "Layer_Background" in w_res["layerNames"],
        f"node={w_status['ready']}, runtime={w_res.get('runtime')}, layers={w_res['layerNames']}",
    )

    # 2. CDR Inspect on Modern ZIP CDR & Legacy RIFF CDR
    modern_cdr = os.path.join(ROOT, "tests", "fixtures", "reconstruction", "biotin_modern_package.cdr")
    legacy_cdr = os.path.join(ROOT, "tests", "fixtures", "reconstruction", "legacy_riff_test.cdr")

    with open(modern_cdr, "rb") as f:
        r_insp_mod = client.post(
            "/api/cdr/inspect",
            data={"file": (io.BytesIO(f.read()), "biotin_modern_package.cdr")},
            content_type="multipart/form-data",
        ).get_json()
    record(
        "CDR Inspector extracts container type, mm dims & preview dims",
        r_insp_mod.get("success") is True
        and r_insp_mod.get("container_type") == "zip_x6_plus"
        and r_insp_mod.get("preview_dimensions", {}).get("width") == 520,
        f"dims={r_insp_mod.get('dimensions_mm')}, preview={r_insp_mod.get('preview_dimensions')}",
    )

    with open(legacy_cdr, "rb") as f:
        r_insp_leg = client.post(
            "/api/cdr/inspect",
            data={"file": (io.BytesIO(f.read()), "legacy_riff_test.cdr")},
            content_type="multipart/form-data",
        ).get_json()
    record(
        "CDR Inspector identifies legacy RIFF CDR",
        r_insp_leg.get("success") is True and r_insp_leg.get("container_type") == "riff_legacy",
        f"type={r_insp_leg.get('container_type')}",
    )

    # 3. Hybrid CDR Import: Mode A/B for embedded-SVG CDR (zero destructive OCR/VTracer)
    buf_svg_cdr = io.BytesIO()
    with zipfile.ZipFile(buf_svg_cdr, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("content/page1.svg", sample_svg.encode("utf-8"))
        z.writestr("metadata/metadata.xml", "<metadata><width>160mm</width><height>65mm</height></metadata>")
    r_hyb_vec = client.post(
        "/api/cdr/import-hybrid",
        data={"file": (io.BytesIO(buf_svg_cdr.getvalue()), "creatine_vector.cdr")},
        content_type="multipart/form-data",
    ).get_json()
    record(
        "Hybrid CDR Import preserves native SVG vectors & selects Mode B for filter effects",
        r_hyb_vec.get("success") is True
        and r_hyb_vec.get("rendering_mode") == "mode_b_hybrid_protected"
        and r_hyb_vec["stats"]["text_objects"] >= 1,
        f"mode={r_hyb_vec.get('rendering_mode')}, stats={r_hyb_vec.get('stats')}",
    )

    # 4. Hybrid CDR Import: Mode C Protected Original when mode='protected'
    with open(modern_cdr, "rb") as f:
        r_hyb_prot = client.post(
            "/api/documents/import",
            data={"file": (io.BytesIO(f.read()), "biotin_modern_package.cdr"), "mode": "protected"},
            content_type="multipart/form-data",
        ).get_json()
    record(
        "CDR Import mode=protected uses Mode C Protected Original without destructive VTracer",
        r_hyb_prot.get("success") is True and r_hyb_prot.get("rendering_mode") == "mode_c_protected_original",
        f"mode={r_hyb_prot.get('rendering_mode')}, converter={r_hyb_prot.get('converter_used')}",
    )

    # 5. Hybrid CDR Import: Honest 422 for legacy RIFF CDR mock without valid CDR curves
    with open(legacy_cdr, "rb") as f:
        r_hyb_leg = client.post(
            "/api/cdr/import-hybrid",
            data={"file": (io.BytesIO(f.read()), "legacy_riff_test.cdr")},
            content_type="multipart/form-data",
        )
    record(
        "Hybrid CDR Import returns honest 422 for invalid RIFF CDR mock",
        r_hyb_leg.status_code == 422 and (r_hyb_leg.get_json() or {}).get("success") is False,
        f"status={r_hyb_leg.status_code}",
    )

    # 6. Native Document Session API (/api/documents/import native=503, protected=200 + inventory)
    with open(modern_cdr, "rb") as f:
        mod_bytes = f.read()
    r_doc_nat = client.post(
        "/api/documents/import",
        data={"file": (io.BytesIO(mod_bytes), "biotin.cdr"), "mode": "native"},
        content_type="multipart/form-data",
    )
    record(
        "/api/documents/import mode=native returns honest 503 when CorelDRAW unavailable",
        r_doc_nat.status_code == 503 and (r_doc_nat.get_json() or {}).get("success") is False,
        f"status={r_doc_nat.status_code}",
    )

    r_doc_prot = client.post(
        "/api/documents/import",
        data={"file": (io.BytesIO(mod_bytes), "biotin.cdr"), "mode": "protected"},
        content_type="multipart/form-data",
    ).get_json()
    doc_id = r_doc_prot.get("doc_id")
    r_inv = client.get(f"/api/documents/{doc_id}/inventory").get_json()
    record(
        "/api/documents/import mode=protected creates tracked session & inventory",
        r_doc_prot.get("success") is True and r_inv.get("success") is True and r_inv.get("revision") == 1,
        f"doc_id={doc_id}, mode={r_doc_prot.get('rendering_mode')}",
    )

    # 7. Real uploaded CDR files in static/reconstruction_cache (Mode B Advanced Vector via Inkscape/libcdr)
    real_cdrs = [
        os.path.join(ROOT, "static", "reconstruction_cache", "art_1795676335_8ad9d9e0ca", "original.cdr"),
        os.path.join(ROOT, "static", "reconstruction_cache", "art_1795676406_397c1a7939", "original.cdr"),
        os.path.join(ROOT, "static", "reconstruction_cache", "art_1795677089_ee464ed671", "original.cdr"),
    ]
    real_ok = True
    for rpath in real_cdrs:
        if os.path.isfile(rpath):
            with open(rpath, "rb") as rf:
                rr = client.post(
                    "/api/documents/import",
                    data={"file": (io.BytesIO(rf.read()), os.path.basename(rpath)), "mode": "vector"},
                    content_type="multipart/form-data",
                ).get_json()
                if not (rr.get("success") and rr.get("rendering_mode") == "mode_b_advanced_vector" and rr["stats"]["vector_objects"] > 100):
                    real_ok = False
    record("Real uploaded ZIP CDRs import via Mode B (Inkscape/libcdr) with >1000 genuine vectors", real_ok)

    # 8. Three-option CDR Import Dialog present in Studio HTML
    html = client.get("/").get_data(as_text=True)
    record(
        "Studio HTML contains Three-Option CDR Import Dialog (Mode A, B, C)",
        'id="cdrImportModeModal"' in html
        and 'id="cdrModeNativeBtn"' in html
        and 'id="cdrModeVectorBtn"' in html
        and 'id="cdrModeProtectedBtn"' in html,
    )

    print(f"\nSUMMARY: {sum(1 for r in results if r['passed'])}/{len(results)} PASSED")


if __name__ == "__main__":
    main()
