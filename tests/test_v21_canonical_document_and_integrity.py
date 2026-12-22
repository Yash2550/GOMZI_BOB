"""
GOMZI BOB PRO V21.0 — Canonical Document Schema, Source Preservation & Capabilities Tests.
"""

from pathlib import Path
import pytest
from pydantic import ValidationError

from reconstruction_engine.document_schema import (
    CANONICAL_SCHEMA_VERSION,
    AffineMatrix,
    CanonicalDocument,
    CanonicalObject,
    CanonicalPage,
    ObjectCapability,
    PhysicalBoxMm,
    SourceFormat,
)
from reconstruction_engine.source_preservation import (
    compute_bytes_sha256,
    create_working_copy,
    preserve_original_bytes,
    verify_original_integrity,
)


def test_canonical_document_schema_and_capabilities():
    doc = CanonicalDocument(
        document_id="doc_v21_001",
        original_filename="whey_label.pdf",
        original_sha256="a" * 64,
        source_format=SourceFormat.PDF,
        pages=[
            CanonicalPage(
                page_index=0,
                width_mm=200.0,
                height_mm=100.0,
                media_box=PhysicalBoxMm(width_mm=200.0, height_mm=100.0),
                layers=["Artwork", "Dieline"],
                objects=[
                    CanonicalObject(
                        object_id="obj_1",
                        object_type="text",
                        paint_order=0,
                        layer_id="Artwork",
                        transform=AffineMatrix(a=1.0, d=1.0, e=10.0, f=20.0),
                        opacity=0.0,  # V20/V21: zero opacity must remain 0.0
                        capabilities=[
                            ObjectCapability.TEXT_EDITABLE,
                            ObjectCapability.TRANSFORM_EDITABLE,
                        ],
                        font_name="Helvetica-Bold",
                        font_size_pt=14.0,
                        text="WHEY PROTEIN",
                    ),
                    CanonicalObject(
                        object_id="obj_2",
                        object_type="path",
                        paint_order=1,
                        layer_id="Dieline",
                        capabilities=[ObjectCapability.PATH_EDITABLE],
                    ),
                ],
            )
        ],
    )
    assert doc.schema_version == CANONICAL_SCHEMA_VERSION
    assert doc.pages[0].objects[0].opacity == 0.0
    summary = doc.capability_summary()
    assert summary["TEXT_EDITABLE"] == 1
    assert summary["TRANSFORM_EDITABLE"] == 1
    assert summary["PATH_EDITABLE"] == 1


def test_physical_box_rejects_non_positive_dimensions():
    with pytest.raises(ValidationError):
        PhysicalBoxMm(width_mm=0.0, height_mm=100.0)


def test_immutable_original_preservation_and_tamper_detection(tmp_path: Path):
    payload = b"%PDF-1.7\n%GOMZI V21 original bytes\n"
    store_dir = tmp_path / "originals"
    work_dir = tmp_path / "working"

    rec1 = preserve_original_bytes(payload, "sample_label.pdf", store_dir)
    assert rec1.sha256 == compute_bytes_sha256(payload)
    assert rec1.size_bytes == len(payload)
    assert verify_original_integrity(rec1) is True

    # Deduplication returns identical path and checksum
    rec2 = preserve_original_bytes(payload, "sample_label_copy.pdf", store_dir)
    assert rec2.stored_path == rec1.stored_path
    assert rec2.sha256 == rec1.sha256

    # Working copy can be modified without affecting the preserved original
    working_path = Path(create_working_copy(rec1, work_dir))
    working_path.write_bytes(b"modified working copy")
    assert verify_original_integrity(rec1) is True

    # Tampering with the preserved original is caught immediately
    Path(rec1.stored_path).write_bytes(b"corrupted!")
    assert verify_original_integrity(rec1) is False


def test_v21_capabilities_endpoint_rbac_and_honest_reporting():
    import app as flask_app

    flask_app.app.config["TESTING"] = True
    prev_csrf = flask_app.app.config.get("WTF_CSRF_ENABLED", True)
    flask_app.app.config["WTF_CSRF_ENABLED"] = False
    try:
        client = flask_app.app.test_client()
        # Unauthenticated must be rejected (401)
        unauth = client.get("/api/v21/capabilities")
        assert unauth.status_code == 401

        # Authenticated customer succeeds via shared_customer_paths allowlist
        login_res = client.post(
            "/api/auth/login",
            json={"identifier": "customer@gomzi.local", "password": "customer123"},
        )
        assert login_res.status_code == 200

        res = client.get("/api/v21/capabilities")
        assert res.status_code == 200
        body = res.get_json()
        assert body["success"] is True
        assert body["canonical_schema_version"] == CANONICAL_SCHEMA_VERSION
        assert "TEXT_EDITABLE" in body["object_capabilities"]
        assert "native_cdr_write" in body["honest_limits"]
        assert isinstance(body["capabilities"]["ocr_engines"], dict)
    finally:
        flask_app.app.config["WTF_CSRF_ENABLED"] = prev_csrf
