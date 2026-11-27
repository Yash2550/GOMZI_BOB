"""
tests/test_bulk_templates.py — Bulk Template Import, Duplicate Detection & RBAC Tests
"""

import io
import os
import sys
import time
import zipfile

import pytest
from PIL import Image

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("APP_ENV", "development")

from app import app, db  # noqa: E402
from models import TemplateImportJob, TemplateItem  # noqa: E402


@pytest.fixture
def make_client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    return lambda: app.test_client()


def test_bulk_import_zip_duplicate_detection_and_customer_isolation(make_client):
    admin = make_client()
    cust = make_client()

    assert admin.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"}).status_code == 200
    assert cust.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"}).status_code == 200

    # Customer must be blocked from Admin template management
    assert cust.get("/api/admin/templates").status_code == 403

    # Build a unique SVG + PNG + ZIP
    uid = str(int(time.time() * 1000))
    svg_bytes = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 340"><rect width="900" height="340" fill="#fff"/><text x="20" y="60">Whey {uid}</text></svg>'.encode("utf-8")

    img_buf = io.BytesIO()
    Image.new("RGB", (600, 220), color=(240, 245, 230)).save(img_buf, format="PNG")
    png_bytes = img_buf.getvalue()

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.writestr(f"creatine_300g_{uid}.svg", svg_bytes)
        zf.writestr(f"whey_1kg_{uid}.png", png_bytes)
    zip_buf.seek(0)

    res = admin.post(
        "/api/admin/templates/bulk-import",
        data={"files": (zip_buf, f"batch_{uid}.zip")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 202
    job_id = res.get_json()["job"]["id"]

    # Poll until job finishes
    job_data = None
    for _ in range(30):
        jr = admin.get(f"/api/admin/templates/import-jobs/{job_id}")
        assert jr.status_code == 200
        job_data = jr.get_json()
        if job_data["job"]["status"] in ("completed", "partial", "failed"):
            break
        time.sleep(0.15)

    assert job_data["job"]["status"] == "completed"
    assert job_data["job"]["total_files"] == 2
    assert job_data["job"]["success_count"] == 2

    # Re-uploading same SVG should trigger SHA-256 duplicate detection
    dup_res = admin.post(
        "/api/admin/templates/bulk-import",
        data={"files": (io.BytesIO(svg_bytes), f"creatine_300g_{uid}.svg")},
        content_type="multipart/form-data",
    )
    assert dup_res.status_code == 202
    dup_job_id = dup_res.get_json()["job"]["id"]
    for _ in range(30):
        jr2 = admin.get(f"/api/admin/templates/import-jobs/{dup_job_id}").get_json()
        if jr2["job"]["status"] in ("completed", "partial", "failed"):
            break
        time.sleep(0.15)
    assert jr2["job"]["duplicate_count"] == 1

    # Customer can see published template and fetch its thumbnail asset
    tpl_id = job_data["items"][0]["template_id"]
    cust_tpls = cust.get("/api/customer/templates").get_json()["templates"]
    assert any(t["id"] == tpl_id for t in cust_tpls)

    # Admin unpublishes -> Customer can no longer fetch its asset (403)
    assert admin.post(f"/api/admin/templates/{tpl_id}/unpublish", json={}).status_code == 200
    assert cust.get(f"/api/templates/assets/{tpl_id}/svg").status_code == 403

    # Cleanup
    with app.app_context():
        for item in job_data["items"]:
            if item.get("template_id"):
                TemplateItem.query.filter_by(id=item["template_id"]).delete()
        TemplateImportJob.query.filter(TemplateImportJob.id.in_([job_id, dup_job_id])).delete(synchronize_session=False)
        db.session.commit()
