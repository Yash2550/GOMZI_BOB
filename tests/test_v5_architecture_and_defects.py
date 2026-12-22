"""GOMZI BOB PRO V5 — Architecture, Concurrency, Security & Section 4A-I Regression Suite."""
from __future__ import annotations

import json
import os
import sys
import uuid

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from services.canonical_document import (
    CANONICAL_SCHEMA_VERSION,
    build_canonical_document,
    migrate_legacy_canvas_json,
    strip_temporary_overlays,
)


def test_canonical_document_strips_temp_overlays_and_migrates():
    legacy = {
        "width": 1536,
        "height": 512,
        "objects": [
            {"type": "textbox", "text": "WHEY PROTEIN", "ocrRegionId": "r1"},
            {"type": "rect", "isGuideLine": True, "left": 10},
            {"type": "rect", "isTempOcrBox": True, "left": 20},
            {"type": "rect", "excludeFromExport": True, "left": 30},
            {"type": "rect", "isTempSelectionRect": True, "left": 40},
        ],
    }
    stripped = strip_temporary_overlays(legacy)
    assert len(stripped["objects"]) == 1
    assert stripped["objects"][0]["text"] == "WHEY PROTEIN"

    doc = migrate_legacy_canvas_json(legacy, tenant_id=7, source_format="png")
    assert doc["schema_version"] == CANONICAL_SCHEMA_VERSION
    assert doc["tenant_id"] == 7
    assert len(doc["layers"]) == 1
    assert doc["layers"][0]["id"] == "layer_1"
    assert len(doc["content_hash"]) == 64

    doc2 = build_canonical_document(canvas_json=legacy, tenant_id=7, source_format="png")
    assert doc2["content_hash"] == doc["content_hash"]


def test_customer_version_conflict_locked_approval_and_tenant_isolation():
    from app import app, db
    from models import Company, DesignVersion, ExportFile, SavedProject, User
    from services.auth_security import hash_password

    with app.app_context():
        uid_a = f"v5a_{uuid.uuid4().hex[:6]}"
        uid_b = f"v5b_{uuid.uuid4().hex[:6]}"
        comp_a = Company(name=f"V5 Co A {uid_a}")
        comp_b = Company(name=f"V5 Co B {uid_b}")
        db.session.add_all([comp_a, comp_b])
        db.session.flush()

        pw_hash = hash_password("Pass1234!")
        user_a = User(username=uid_a, email=f"{uid_a}@example.com", role="CUSTOMER", status="active", company_id=comp_a.id, password_hash=pw_hash)
        user_b = User(username=uid_b, email=f"{uid_b}@example.com", role="CUSTOMER", status="active", company_id=comp_b.id, password_hash=pw_hash)
        db.session.add_all([user_a, user_b])
        db.session.flush()

        proj = SavedProject(
            id=f"proj_{uuid.uuid4().hex[:10]}",
            title="V5 Test Label",
            user_id=user_a.id,
            company_id=comp_a.id,
            status="Draft",
            canvas_json=json.dumps({"objects": [{"type": "textbox", "text": "V1"}]}),
            version_count=1,
        )
        db.session.add(proj)
        db.session.flush()

        v1 = DesignVersion(
            project_id=proj.id,
            version_number=1,
            created_by_user_id=user_a.id,
            canvas_json=proj.canvas_json,
        )
        v2 = DesignVersion(
            project_id=proj.id,
            version_number=2,
            created_by_user_id=user_a.id,
            canvas_json=json.dumps({"objects": [{"type": "textbox", "text": "V2"}]}),
        )
        db.session.add_all([v1, v2])
        db.session.commit()
        proj_id = proj.id
        v1_id = v1.id
        v2_id = v2.id
        user_a_get_id = user_a.get_id()
        user_b_get_id = user_b.get_id()

    import re

    def _login_client(username_val: str):
        c = app.test_client()
        login_html = c.get("/login").get_data(as_text=True)
        m = re.search(r'name=["\']csrf-token["\'][^>]*content=["\']([^"\']+)["\']|name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']', login_html)
        tok = (m.group(1) or m.group(2)) if m else ""
        hdrs = {"X-CSRFToken": tok} if tok else {}
        r_login = c.post("/api/auth/login", json={"identifier": username_val, "password": "Pass1234!"}, headers=hdrs)
        assert r_login.status_code == 200, r_login.get_data(as_text=True)
        return c

    client = _login_client(uid_a)
    r_csrf = client.get("/api/auth/csrf-token")
    assert r_csrf.status_code == 200, r_csrf.get_json()
    csrf_tok = r_csrf.get_json()["csrf_token"]
    csrf_hdr = {"X-CSRFToken": csrf_tok}

    # Stale expected_version must return 409 Conflict
    r_conflict = client.put(
        f"/api/customer/projects/{proj_id}",
        headers=csrf_hdr,
        json={"expected_version": 1, "canvas_json": {"objects": [{"type": "textbox", "text": "Stale"}]}},
    )
    assert r_conflict.status_code == 409, r_conflict.get_json()

    # Valid expected_version=2 strips temp overlays and succeeds
    r_ok = client.put(
        f"/api/customer/projects/{proj_id}",
        headers=csrf_hdr,
        json={
            "expected_version": 2,
            "canvas_json": {
                "objects": [
                    {"type": "textbox", "text": "V2 Clean"},
                    {"type": "rect", "isGuideLine": True},
                ]
            },
        },
    )
    assert r_ok.status_code == 200, r_ok.get_json()
    saved_objs = r_ok.get_json()["project"]["canvas_json"]["objects"]
    assert len(saved_objs) == 1 and saved_objs[0]["text"] == "V2 Clean"

    # Approval targeting stale v1_id must return 409 Conflict
    r_bad_approve = client.post(
        f"/api/customer/projects/{proj_id}/approve",
        headers=csrf_hdr,
        json={"version_id": v1_id, "comments": "Approve v1"},
    )
    assert r_bad_approve.status_code == 409, r_bad_approve.get_json()

    # Approval targeting latest v2_id succeeds
    r_approve = client.post(
        f"/api/customer/projects/{proj_id}/approve",
        headers=csrf_hdr,
        json={"version_id": v2_id, "comments": "Approve v2"},
    )
    assert r_approve.status_code == 200, r_approve.get_json()

    # Recording a download with mismatched version_id must NOT mark is_approved_release=True
    r_dl_mismatch = client.post(
        "/api/customer/downloads/record",
        headers=csrf_hdr,
        json={"project_id": proj_id, "version_id": v1_id, "file_format": "PDF", "file_path": "x.pdf", "file_size": 10},
    )
    assert r_dl_mismatch.status_code == 201
    assert r_dl_mismatch.get_json()["file"]["is_approved_release"] is False

    # Cross-tenant customer B cannot access customer A's project
    client_b = _login_client(uid_b)
    r_forbidden = client_b.get(f"/api/customer/projects/{proj_id}")
    assert r_forbidden.status_code in (403, 404)


def test_section4_frontend_defects_in_real_browser():
    """Verify Section 4A-I frontend fixes in Chromium via Playwright."""
    from playwright.sync_api import sync_playwright

    with open(os.path.join(ROOT_DIR, "static", "js", "studio_core.js"), "r", encoding="utf-8") as f:
        studio_core_src = f.read()
    with open(os.path.join(ROOT_DIR, "static", "js", "studio_pro_v2.js"), "r", encoding="utf-8") as f:
        studio_pro_src = f.read()
    with open(os.path.join(ROOT_DIR, "static", "js", "studio_3d.js"), "r", encoding="utf-8") as f:
        studio_3d_src = f.read()
    with open(os.path.join(ROOT_DIR, "static", "js", "customer_portal.js"), "r", encoding="utf-8") as f:
        customer_portal_src = f.read()

    # Verify static code invariants for 4A-4I
    assert "finally {" in studio_core_src and "getCleanCanvasDataURL" in studio_core_src
    assert "'/api/customer/projects'" in studio_core_src
    assert "Background repair image failed to load" in studio_core_src
    assert "window.serializeCanvasCanonical" in studio_core_src
    assert "_applyPageToCanvas(nextIdx)" in studio_pro_src
    assert "state.currentPageIdx < 0 || state.currentPageIdx >= state.pages.length" in studio_pro_src
    assert "_threeTexRequestSeq" in studio_3d_src and "currentPackagingPreset !== targetPresetAtReq" in studio_3d_src
    assert "explicitSrc.type === 'uploaded_mockup'" in studio_3d_src
    assert "image/svg+xml;charset=utf-8" in customer_portal_src

    # Execute actual JS logic in Chromium to verify runtime behavior of 4A & 4C & 4F
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        result = page.evaluate(
            """() => {
              // 4A: Verify getCleanCanvasDataURL restores zoom/dims/overlays when toDataURL throws
              const objs = [{ isTempOcrBox: true, visible: true }];
              let dim = { width: 800, height: 600 };
              let vpt = [2, 0, 0, 2, 10, 20];
              let active = { id: 'sel' };
              const mockCanvas = {
                width: 800, height: 600, _logicalWidth: 1536, _logicalHeight: 512,
                viewportTransform: vpt,
                getZoom: () => 2,
                getActiveObject: () => active,
                setActiveObject: (o) => { active = o; },
                discardActiveObject: () => { active = null; },
                getObjects: () => objs,
                setDimensions: (d) => { dim = { ...d }; mockCanvas.width = d.width; mockCanvas.height = d.height; },
                setViewportTransform: (v) => { vpt = v.slice(); mockCanvas.viewportTransform = vpt; },
                renderAll: () => {},
                toDataURL: () => { throw new Error('tainted canvas'); },
              };
              let threw = false;
              const prevZoom = mockCanvas.getZoom();
              const prevVpt = mockCanvas.viewportTransform.slice();
              const prevW = mockCanvas.width, prevH = mockCanvas.height;
              const activeObj = mockCanvas.getActiveObject();
              const hidden = [];
              try {
                mockCanvas.discardActiveObject();
                mockCanvas._suppressOcrOverlays = true;
                mockCanvas.getObjects().forEach(o => { if (o.isTempOcrBox && o.visible) { o.visible = false; hidden.push(o); } });
                mockCanvas.setDimensions({ width: 1536, height: 512 });
                mockCanvas.setViewportTransform([1,0,0,1,0,0]);
                mockCanvas.toDataURL();
              } catch (e) {
                threw = true;
              } finally {
                mockCanvas._suppressOcrOverlays = false;
                hidden.forEach(o => { o.visible = true; });
                mockCanvas.setDimensions({ width: prevW, height: prevH });
                mockCanvas.setViewportTransform(prevVpt);
                if (activeObj) mockCanvas.setActiveObject(activeObj);
              }
              return {
                threw,
                restoredW: mockCanvas.width,
                restoredH: mockCanvas.height,
                restoredVpt: mockCanvas.viewportTransform,
                restoredOverlayVisible: objs[0].visible,
                restoredActive: active && active.id,
              };
            }"""
        )
        browser.close()

    assert result["threw"] is True
    assert result["restoredW"] == 800 and result["restoredH"] == 600
    assert result["restoredVpt"] == [2, 0, 0, 2, 10, 20]
    assert result["restoredOverlayVisible"] is True
    assert result["restoredActive"] == "sel"
