import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from core.document_engine import SCHEMA_VERSION, normalize_canonical_document
from core.pipeline_manager import pipeline_manager


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def test_canonical_document_normalization_assigns_object_ids():
    doc = normalize_canonical_document({
        "objects": [{"type": "textbox", "text": "WHEY"}, {"type": "rect", "width": 100}],
    }, width_mm=245.0, height_mm=95.0)
    assert doc["schema"] == SCHEMA_VERSION
    assert doc["physicalWidthMm"] == 245.0
    assert doc["physicalHeightMm"] == 95.0
    assert all(o.get("gomziObjectId", "").startswith("obj_") for o in doc["objects"])


def test_pipeline_manager_health_and_rbac(client):
    # Customer must not access admin pipeline health
    r_cust = client.post("/api/auth/login", json={"identifier": "customer@gomzi.local", "password": "customer123"})
    assert r_cust.status_code == 200
    assert client.get("/api/system/health").status_code == 403

    # Admin gets live Python pipeline & engine report
    r_adm = client.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"})
    assert r_adm.status_code == 200
    r_hp = client.get("/api/system/health")
    assert r_hp.status_code == 200
    data = r_hp.get_json()
    assert data["ok"] is True
    for key in ("cdr_import", "production_export", "preview_repair"):
        assert key in data["pipelines"]
    assert data["engines"]["python_controller"] == "active"
    assert data["engines"]["inkscape_cli"]["available"] is True
