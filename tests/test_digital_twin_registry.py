"""
Regression & integrity tests for the Centralized Commercial Packaging Digital Twin Registry,
GLB 2.0 asset validation, legacy model migration, and real GLB-rendered thumbnails.
"""
import os
import sys

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import app


@pytest.fixture()
def auth_client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        login_res = c.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
        assert login_res.status_code == 200
        yield c


def test_digital_twin_registry_and_glb_validation(auth_client):
    client = auth_client

    res = client.get("/api/packaging/digital-twins")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["total_digital_twins"] == 13
    assert data["verified_supplier_count"] == 5

    by_id = {t["asset_id"]: t for t in data["digital_twins"]}
    assert by_id["twin_bluegreen_rpj300"]["dimensions_mm"]["overall_height"] == 85.0
    assert by_id["twin_bluegreen_rpj300"]["dimensions_mm"]["max_diameter"] == 77.0
    assert by_id["twin_bluegreen_rpj300"]["overflow_capacity_ml"] == 350

    assert by_id["twin_bluegreen_rpj1000"]["dimensions_mm"]["overall_height"] == 163.0
    assert by_id["twin_bluegreen_rpj1000"]["overflow_capacity_ml"] == 1025

    assert by_id["twin_pranil_bpj1000"]["dimensions_mm"]["overall_height"] == 248.0
    assert by_id["twin_pranil_bpj1000"]["dimensions_mm"]["max_diameter"] == 150.0
    assert by_id["twin_pranil_bpj1000"]["overflow_capacity_ml"] == 3850

    assert by_id["twin_pranil_bpj2000"]["dimensions_mm"]["overall_height"] == 287.0
    assert by_id["twin_pranil_bpj2000"]["dimensions_mm"]["max_diameter"] == 198.0
    assert by_id["twin_pranil_bpj2000"]["overflow_capacity_ml"] == 7700

    assert by_id["twin_alpha_3552pet"]["verification_status"] == "TECHNICAL_DRAWING_VERIFIED"
    assert by_id["twin_alpha_3552pet"]["dimensions_mm"]["overall_height"] == 83.95
    assert by_id["twin_alpha_3552pet"]["printable_surfaces"]["front_wrap"]["height_mm"] == 62.4

    assert by_id["twin_modern_plaspack_5lb"]["verification_status"] == "PARAMETRIC_ESTIMATE"

    assert by_id["twin_pouch_160x240"]["dimensions_mm"]["overall_width"] == 160.0
    assert by_id["twin_pouch_160x240"]["dimensions_mm"]["overall_height"] == 240.0
    assert "front_panel" in by_id["twin_pouch_160x240"]["printable_surfaces"]
    assert "back_panel" in by_id["twin_pouch_160x240"]["printable_surfaces"]

    assert by_id["twin_sachet_70x110_4seal"]["dimensions_mm"]["overall_width"] == 70.0
    assert by_id["twin_sachet_70x110_4seal"]["dimensions_mm"]["overall_height"] == 110.0
    assert "front_panel" in by_id["twin_sachet_70x110_4seal"]["printable_surfaces"]
    assert "back_panel" in by_id["twin_sachet_70x110_4seal"]["printable_surfaces"]

    assert by_id["twin_bottle_hdpe_225cc"]["neck_finish"] == "45-400"
    assert len(by_id["twin_carton_supplement_box"]["printable_surfaces"]) == 6

    for asset_id, twin in by_id.items():
        val = twin["validation_report"]
        assert val["valid"] is True, f"{asset_id} GLB failed validation: {val}"
        assert val["has_position"] is True
        assert val["has_normal"] is True
        assert val["has_uv"] is True
        assert twin["asset_checksum"]
        assert twin["thumbnail_exists"] is True, f"{asset_id} missing rendered thumbnail"


def test_all_glbs_on_disk_pass_validation_and_manifest_integration(auth_client):
    client = auth_client

    val_res = client.get("/api/packaging/validation-report")
    assert val_res.status_code == 200
    val_data = val_res.get_json()
    assert val_data["total_glb_files"] >= 46
    assert val_data["invalid_glb_files"] == 0

    by_file = {f["file"]: f for f in val_data["files"]}
    h_pre150 = by_file["preworkout/preworkout_150g.glb"]["extent_units"][1] * 1000.0
    h_cre300 = by_file["creatine/creatine_300g.glb"]["extent_units"][1] * 1000.0
    h_whey1kg = by_file["twins/pranil_bpj1000.glb"]["extent_units"][1] * 1000.0
    h_whey2kg = by_file["twins/pranil_bpj2000.glb"]["extent_units"][1] * 1000.0
    assert h_pre150 == pytest.approx(70.0, abs=1.0)
    assert h_cre300 == pytest.approx(100.0, abs=1.0)
    assert h_pre150 < h_cre300 < h_whey1kg < h_whey2kg

    man_res = client.get("/api/packaging/models")
    assert man_res.status_code == 200
    man = man_res.get_json()
    assert len(man.get("digital_twins", [])) == 13
    jar_cat = next(c for c in man["categories"] if c["id"] == "jar")
    jar_250g = next(p for p in jar_cat["presets"] if p["id"] == "jar_250g")
    assert jar_250g["file"] == "whey/whey_250g.glb"
    assert jar_250g["asset_id"] == "twin_alpha_3552pet"


def test_legacy_model_migration_preserves_compatibility(auth_client):
    client = auth_client

    m1 = client.post("/api/packaging/digital-twins/migrate", json={"model_id": "jar_1kg"}).get_json()
    assert m1["migrated"] is True
    assert m1["asset_id"] == "twin_pranil_bpj1000"
    assert m1["model_version"] == "1.0.0"

    m2 = client.post("/api/packaging/digital-twins/migrate", json={"model_id": "custom_legacy_xyz"}).get_json()
    assert m2["migrated"] is False
    assert m2["asset_id"] == "custom_legacy_xyz"
