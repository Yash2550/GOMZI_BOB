import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from services.packaging_catalogue_service import build_custom_packaging_profile, compute_label_dimensions


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def test_capacity_wise_jar_dimensions_are_distinct_and_non_uniform(client):
    client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
    resp = client.get("/api/packaging/models")
    assert resp.status_code == 200
    data = resp.get_json()

    jar_cat = next(c for c in data["categories"] if c["id"] == "jar")
    presets = {}
    for p in jar_cat["presets"]:
        presets.setdefault(p["capacity"].split("(")[0].strip(), p)

    # Verify supplier-scale non-uniform proportions across capacities
    for cap in ("100 g", "250 g", "500 g", "750 g", "1 kg", "1.5 kg", "2 kg", "3 kg", "4 kg", "5 kg"):
        assert cap in presets, f"Missing capacity {cap}"

    p250 = presets["250 g"]
    p1kg = presets["1 kg"]
    p2kg = presets["2 kg"]
    p4kg = presets["4 kg"]

    # Aspect ratios (dia / h) must NOT be uniform copies
    ratio_250 = p250["dia"] / p250["h"]
    ratio_1kg = p1kg["dia"] / p1kg["h"]
    ratio_4kg = p4kg["dia"] / p4kg["h"]
    assert abs(ratio_250 - ratio_4kg) > 0.15
    assert p4kg["style"] == "handle_jar"
    assert p2kg["cap_dia"] != p250["cap_dia"]
    assert p1kg["label_w"] > p250["label_w"]


def test_custom_packaging_profile_calculation_and_api(client):
    client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
    res = client.post(
        "/api/packaging/custom-profile",
        json={
            "packaging_type": "jar",
            "capacity": "1.2 kg",
            "dia": 140,
            "h": 210,
            "shoulder_h": 25,
            "cap_h": 28,
            "style": "short_wide_tub",
        },
    )
    assert res.status_code == 200
    prof = res.get_json()["profile"]
    assert prof["parametric"] is True
    assert prof["dia"] == 140.0
    assert prof["h"] == 210.0
    expected = compute_label_dimensions(packaging_type="jar", dia_mm=140, h_mm=210, shoulder_h_mm=25, cap_h_mm=28)
    assert prof["label_w"] == expected["label_w"]
    assert prof["label_h"] == expected["label_h"]
