"""
E2E Acceptance Tests for CorelDRAW-Independent Editing + Designer Handoff ZIP.
"""
import hashlib
import io
import json
import os
import sys
import zipfile
from xml.etree import ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app


def main():
    client = app.test_client()
    results = []

    def record(name: str, passed: bool, detail: str = ""):
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))
        results.append({"name": name, "passed": passed, "detail": detail})
        assert passed, f"Failed: {name} ({detail})"

    real_cdr = os.path.join(ROOT, "static", "reconstruction_cache", "art_1795676335_8ad9d9e0ca", "original.cdr")
    with open(real_cdr, "rb") as f:
        orig_bytes = f.read()
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()

    # 1. Import real CDR in Mode B (Independent Vector)
    imp = client.post(
        "/api/documents/import",
        data={"file": (io.BytesIO(orig_bytes), "creatine_250g.cdr"), "mode": "vector"},
        content_type="multipart/form-data",
    ).get_json()
    doc_id = imp.get("doc_id")
    record(
        "Independent Vector import succeeds on real CDR without CorelDRAW",
        imp.get("success") is True and imp["stats"]["vector_objects"] >= 1000 and bool(doc_id),
        f"doc_id={doc_id}, stats={imp.get('stats')}",
    )

    # 2. Export Designer Handoff ZIP with edit manifest
    pkg_res = client.post(
        "/api/cdr/export-designer-package",
        json={
            "fabric_json": imp["fabric_json"],
            "filename": "Creatine_250g",
            "width_mm": 160.0,
            "height_mm": 65.0,
            "doc_id": doc_id,
            "edit_manifest": [
                {"revision": 1, "operation": "replace_text", "previous_value": "250g", "new_value": "500g"}
            ],
        },
    )
    record("Export Designer Handoff ZIP returns 200 application/zip", pkg_res.status_code == 200)

    with zipfile.ZipFile(io.BytesIO(pkg_res.data)) as z:
        names = set(z.namelist())
        expected = {
            "01_Original.cdr",
            "02_Editable_Artwork.svg",
            "03_Editable_Vector.pdf",
            "04_Outlined_Artwork.svg",
            "06_Editable_Project.json",
            "07_Edit_Manifest.json",
            "08_Font_Report.json",
            "09_Layer_Report.json",
            "10_Compatibility_Report.json",
            "11_Designer_Instructions.txt",
            "12_Designer_Companion_Apply.py",
        }
        missing = sorted(expected - names)
        cdr_sha_in_zip = hashlib.sha256(z.read("01_Original.cdr")).hexdigest()
        manifest_json = json.loads(z.read("07_Edit_Manifest.json").decode("utf-8"))
        ET.fromstring(z.read("02_Editable_Artwork.svg"))
        ET.fromstring(z.read("04_Outlined_Artwork.svg"))
        pdf_ok = z.read("03_Editable_Vector.pdf").startswith(b"%PDF-")

    record(
        "Designer Handoff ZIP contains untouched 01_Original.cdr, valid SVGs, Vector PDF, Manifest & Companion",
        not missing and cdr_sha_in_zip == orig_sha and manifest_json.get("orig_sha256") == orig_sha and pdf_ok,
        f"missing={missing}, sha_match={cdr_sha_in_zip == orig_sha}",
    )

    html = client.get("/").get_data(as_text=True)
    record(
        "Studio HTML exposes Export for CorelDRAW Designer button",
        'id="canvaExportDesignerPkgBtn"' in html,
    )

    print(f"\nSUMMARY: {sum(1 for r in results if r['passed'])}/{len(results)} PASSED")


if __name__ == "__main__":
    main()
