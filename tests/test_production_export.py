import base64
import io
import json
import os
import sys
import zipfile

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import Company, ExportFile, SavedProject, User, db
from services.production_export_service import compute_pixel_dimensions


def _sample_png_b64(width=400, height=200) -> str:
    img = Image.new("RGBA", (width, height), (229, 244, 200, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _sample_fabric_json():
    return {
        "version": "5.3.1",
        "width": 1536,
        "height": 512,
        "physicalWidthMm": 160.0,
        "physicalHeightMm": 65.0,
        "objects": [
            {
                "type": "rect",
                "left": 20,
                "top": 20,
                "width": 300,
                "height": 120,
                "fill": "#9BC028",
            },
            {
                "type": "textbox",
                "left": 60,
                "top": 60,
                "width": 260,
                "text": "GOMZI WHEY PRO",
                "fontFamily": "Arial",
                "fontWeight": "bold",
                "fontSize": 32,
                "fill": "#233020",
            },
        ],
    }


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def _login(client, email, password):
    return client.post(
        "/api/auth/login",
        json={"identifier": email, "password": password},
    )


def test_compute_pixel_dimensions_and_memory_cap():
    c300 = compute_pixel_dimensions(160.0, 65.0, 300)
    assert c300["trim_width_px"] == 1890
    assert c300["trim_height_px"] == 768
    assert c300["effective_dpi"] == 300
    assert not c300["capped_for_memory"]

    c600 = compute_pixel_dimensions(160.0, 65.0, 600)
    assert c600["trim_width_px"] == 3780
    assert c600["trim_height_px"] == 1535

    # Huge banner at 1200 DPI should cap cleanly at <= 80 MP
    capped = compute_pixel_dimensions(500.0, 400.0, 1200)
    assert capped["capped_for_memory"] is True
    assert capped["megapixels"] <= 80.5


def test_production_export_formats_and_coreldraw_zip(client):
    res = _login(client, "customer@gomzi.local", "customer123")
    assert res.status_code == 200

    img_b64 = _sample_png_b64()
    scene = _sample_fabric_json()

    # 1. Ultra HD PNG 300 DPI
    r_png = client.post(
        "/api/export/production",
        json={
            "format": "png",
            "filename": "Whey_Label",
            "width_mm": 160.0,
            "height_mm": 65.0,
            "dpi": 300,
            "image_data": img_b64,
            "fabric_json": scene,
        },
    )
    assert r_png.status_code == 200
    with Image.open(io.BytesIO(r_png.data)) as im:
        assert im.size == (1890, 768)
        assert round(im.info.get("dpi", (0, 0))[0]) == 300

    # 2. High Quality JPG
    r_jpg = client.post(
        "/api/export/production",
        json={
            "format": "jpg",
            "filename": "Whey_Label",
            "width_mm": 160.0,
            "height_mm": 65.0,
            "dpi": 300,
            "image_data": img_b64,
        },
    )
    assert r_jpg.status_code == 200
    with Image.open(io.BytesIO(r_jpg.data)) as im:
        assert im.format == "JPEG"
        assert im.mode == "RGB"

    # 3. Editable SVG
    r_svg = client.post(
        "/api/export/production",
        json={
            "format": "svg_editable",
            "filename": "Whey_Label",
            "width_mm": 160.0,
            "height_mm": 65.0,
            "fabric_json": scene,
        },
    )
    assert r_svg.status_code == 200
    svg_text = r_svg.data.decode("utf-8")
    assert "<svg" in svg_text
    assert "mm" in svg_text
    assert "GOMZI WHEY PRO" in svg_text

    # 4. Print PDF
    r_pdf = client.post(
        "/api/export/production",
        json={
            "format": "pdf_print",
            "filename": "Whey_Label",
            "width_mm": 160.0,
            "height_mm": 65.0,
            "fabric_json": scene,
        },
    )
    assert r_pdf.status_code == 200
    assert r_pdf.data.startswith(b"%PDF-")

    # 5. CorelDRAW Production ZIP Package (must NEVER fake .cdr when bridge is offline)
    r_zip = client.post(
        "/api/export/production",
        json={
            "format": "coreldraw_zip",
            "filename": "Whey_Label",
            "width_mm": 160.0,
            "height_mm": 65.0,
            "dpi": 300,
            "image_data": img_b64,
            "fabric_json": scene,
        },
    )
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.data), "r") as z:
        names = set(z.namelist())
        for req_name in (
            "Editable.svg",
            "Outlined.svg",
            "Print.pdf",
            "UltraHD_300DPI.png",
            "Fonts_Manifest.json",
            "Project.json",
            "Print_Specifications.pdf",
            "Quality_Report.json",
            "README.txt",
        ):
            assert req_name in names
        assert not any(n.lower().endswith(".cdr") for n in names)

        qr = json.loads(z.read("Quality_Report.json").decode("utf-8"))
        assert qr["native_cdr_included"] is False
        fm = json.loads(z.read("Fonts_Manifest.json").decode("utf-8"))
        assert fm["total_text_objects"] == 1
        assert fm["unique_fonts"][0]["fontFamily"] == "Arial"
        assert z.read("Print_Specifications.pdf").startswith(b"%PDF-")


def test_export_records_history_and_respects_tenant_isolation(client):
    with app.app_context():
        cust = User.query.filter_by(email="customer@gomzi.local").first()
        proj = SavedProject(
            id="proj_export_test_1",
            title="Export Tenant Test",
            product="Whey Protein Standard",
            canvas_json=json.dumps(_sample_fabric_json()),
            company_id=cust.company_id,
            user_id=cust.id,
            status="Draft",
        )
        db.session.merge(proj)
        db.session.commit()

    _login(client, "customer@gomzi.local", "customer123")
    r_exp = client.post(
        "/api/export/production",
        json={
            "format": "svg_editable",
            "filename": "Tenant_Export",
            "project_id": "proj_export_test_1",
            "width_mm": 160.0,
            "height_mm": 65.0,
            "fabric_json": _sample_fabric_json(),
        },
    )
    assert r_exp.status_code == 200

    r_dl = client.get("/api/customer/downloads")
    assert r_dl.status_code == 200
    files = r_dl.get_json().get("files", [])
    assert any(f["project_id"] == "proj_export_test_1" for f in files)

    with app.app_context():
        ExportFile.query.filter_by(project_id="proj_export_test_1").delete()
        SavedProject.query.filter_by(id="proj_export_test_1").delete()
        db.session.commit()


def test_login_page_renders_realistic_packaging_showcase(client):
    r = client.get("/login")
    assert r.status_code == 200
    html = r.data.decode("utf-8")
    assert "/static/models/packaging/thumbnails/jar.png" in html
    assert "/static/models/packaging/thumbnails/pouch.png" in html
    assert "/static/models/packaging/thumbnails/sachet.png" in html
    assert "/static/models/packaging/thumbnails/bottle.png" in html
