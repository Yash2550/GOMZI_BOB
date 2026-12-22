"""V18.0 Integrated Production Pipeline Tests (Print Preflight, Capacity Science, Prompt Compiler)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app
from services.v18_pipeline_service import (
    calculate_packaging_capacity,
    compile_packaging_prompt,
    run_print_preflight,
)


def test_v18_print_preflight_exact_math_and_rules():
    # Sachet 63x83 mm @ 300 DPI -> 744x980 px
    ok = run_print_preflight({
        "width_mm": 63,
        "height_mm": 83,
        "dpi": 300,
        "bleed_mm": 3.0,
        "image_width_px": 744,
        "image_height_px": 980,
        "icc_profile_embedded": True,
        "fonts_embedded": True,
    })
    assert ok["print_ready"] is True
    assert ok["required_trim_px"] == [744, 980]
    assert ok["effective_dpi"] >= 299.0
    assert ok["raw_rgba_buffer_mib"] > 0

    # Low effective DPI + aspect mismatch + unembedded fonts -> NOT print_ready
    bad = run_print_preflight({
        "width_mm": 63,
        "height_mm": 83,
        "dpi": 300,
        "bleed_mm": 1.0,
        "image_width_px": 300,
        "image_height_px": 100,
        "icc_profile_embedded": False,
        "fonts_embedded": False,
    })
    assert bad["print_ready"] is False
    rule_ids = {f["rule_id"] for f in bad["findings"]}
    assert "PRINT_DPI_TOO_LOW" in rule_ids
    assert "PRINT_FONTS_NOT_EMBEDDED" in rule_ids
    assert "ARTWORK_ASPECT_MISMATCH" in rule_ids
    assert "PRINT_BLEED_LOW" in rule_ids
    assert "PRINT_ICC_MISSING" in rule_ids


def test_v18_capacity_science_distinguishes_creatine_vs_whey():
    creatine = calculate_packaging_capacity({"product_category": "creatine", "net_mass_g": 300})
    whey = calculate_packaging_capacity({"product_category": "whey", "net_mass_g": 300})

    assert creatine["density_source"] == "ESTIMATED_DEFAULT"
    assert creatine["powder_volume_ml"] < whey["powder_volume_ml"]
    assert creatine["required_container_volume_ml"] < whey["required_container_volume_ml"]
    assert whey["recommended_container"]["volume_ml"] >= creatine["recommended_container"]["volume_ml"]

    measured = calculate_packaging_capacity({
        "product_category": "creatine",
        "net_mass_g": 300,
        "bulk_density_g_ml": 0.65,
        "scoop_displacement_ml": 15,
    })
    assert measured["density_source"] == "MEASURED_SAMPLE"
    assert measured["recommended_container"]["supplier"] == "Berlin Packaging"


def test_v18_prompt_compiler_enforces_flat_label_and_blank_logo():
    res = compile_packaging_prompt({
        "product_name": "Whey Isolate",
        "brand_name": "GOMZI",
        "flavour": "Chocolate",
        "net_weight": "1 kg",
        "packaging_type": "jar",
        "width_mm": 300,
        "height_mm": 100,
        "approved_text": ["24g Protein", "Zero Added Sugar"],
        "leave_logo_area_blank": True,
        "flat_label_mode": True,
    })
    p = res["compiled_prompt"]
    assert res["aspect_ratio"] == "3.0:1"
    assert "no physical jar" in p
    assert "straight bottom panels" in p
    assert "Leave clean blank space" in p
    assert "24g Protein" in p
    assert "Brand: GOMZI" not in p


def test_v18_api_endpoints_auth_and_validation():
    client = app.test_client()

    # Unauthenticated request must be rejected (CSRF 400 or Auth 401/403)
    r_unauth = client.post("/api/v18/print/preflight", json={"width_mm": 63, "height_mm": 83})
    assert r_unauth.status_code in (400, 401, 403)

    prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_ENABLED"] = False
    try:
        # Unauthenticated with CSRF disabled must still hit auth guard (401/403)
        r_no_auth = client.post("/api/v18/print/preflight", json={"width_mm": 63, "height_mm": 83})
        assert r_no_auth.status_code in (401, 403)

        # Authenticate as seeded customer
        login_resp = client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
        assert login_resp.status_code == 200

        # Valid calls
        r_pre = client.post("/api/v18/print/preflight", json={"width_mm": 63, "height_mm": 83, "dpi": 300})
        assert r_pre.status_code == 200
        assert r_pre.get_json()["report"]["required_trim_px"] == [744, 980]

        r_cap = client.post("/api/v18/packaging/capacity", json={"product_category": "creatine", "net_mass_g": 300})
        assert r_cap.status_code == 200
        assert r_cap.get_json()["capacity"]["recommended_container"]["supplier"] == "Berlin Packaging"

        r_prm = client.post("/api/v18/ai/prompt-compile", json={"product_name": "Creatine Monohydrate"})
        assert r_prm.status_code == 200
        assert r_prm.get_json()["prompt"]["schema_version"] == "v18.0"

        # Invalid Pydantic payload returns HTTP 400
        r_bad = client.post("/api/v18/print/preflight", json={"width_mm": -5, "height_mm": 83})
        assert r_bad.status_code == 400
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf


def test_v18_validate_real_image_bytes_for_print():
    import io
    from PIL import Image
    from services.v18_pipeline_service import validate_image_bytes_for_print

    buf = io.BytesIO()
    Image.new("RGBA", (744, 980), (155, 192, 40, 255)).save(buf, format="PNG")
    report = validate_image_bytes_for_print(buf.getvalue(), width_mm=63, height_mm=83, dpi=300, bleed_mm=3.0)

    assert report["print_ready"] is True
    assert report["image_format"] == "PNG"
    assert report["image_has_alpha"] is True
    assert report["image_size_px"] == [744, 980]
    assert report["effective_dpi"] >= 299.0
