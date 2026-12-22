import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import TemplateItem
from services.gomzi_cdr_engine import (
    convert_cdr_with_inkscape,
    find_inkscape_binary,
    normalize_svg_with_lxml,
)
from services.native_cdr_writer_research import (
    get_native_cdr_writer_status,
    inspect_cdr_container_structure,
)


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def test_inkscape_discovery_and_real_cdr_vector_conversion():
    ink = find_inkscape_binary()
    assert ink is not None and os.path.isfile(ink)

    cdr_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cdr", "Creatine  250g.cdr")
    assert os.path.isfile(cdr_path)
    with open(cdr_path, "rb") as f:
        cdr_bytes = f.read()

    res = convert_cdr_with_inkscape(cdr_bytes, "Creatine  250g.cdr", timeout_s=60)
    assert res["success"] is True
    assert res["engine"] == "inkscape_libcdr"
    assert res["editability_status"] == "vector_editable"
    assert res["stats"]["path_count"] > 0
    assert res["width_mm"] > 0 and res["height_mm"] > 0
    assert res["pdf_bytes"].startswith(b"%PDF-")
    assert len(res["png_bytes"]) > 1000

    # Verify lxml sanitization strips <script> and event handlers while keeping paths
    unsafe_svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="50mm"><script>alert(1)</script><path d="M0 0 L10 10" onload="evil()"/></svg>'
    clean_bytes, _ = normalize_svg_with_lxml(unsafe_svg)
    clean_text = clean_bytes.decode("utf-8")
    assert "<script" not in clean_text
    assert "onload" not in clean_text
    assert "<path" in clean_text


def test_native_cdr_writer_research_honest_reporting():
    st = get_native_cdr_writer_status()
    assert st["native_cdr_write_without_coreldraw"] is False
    assert st["libcdr_capability"] == "read_only"

    cdr_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cdr", "Creatine  250g.cdr")
    with open(cdr_path, "rb") as f:
        info = inspect_cdr_container_structure(f.read())
    assert info["native_writer_supported"] is False
    assert info["container"] in ("zip_modern_cdr", "riff_legacy_cdr")


def test_customer_can_fetch_converted_template_svg_asset(client):
    r_login = client.post(
        "/api/auth/login",
        json={"identifier": "customer@gomzi.local", "password": "customer123"},
    )
    assert r_login.status_code == 200

    with app.app_context():
        tpl = TemplateItem.query.filter(
            TemplateItem.svg_path != "",
            TemplateItem.publication_status == "published",
        ).first()
        assert tpl is not None
        tpl_id = tpl.id

    r_svg = client.get(f"/api/templates/assets/{tpl_id}/svg")
    assert r_svg.status_code == 200
    assert b"<svg" in r_svg.data[:4096]
