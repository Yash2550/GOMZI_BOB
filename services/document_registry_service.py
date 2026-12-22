"""
Central Authoritative Document & Asset Registry + Recovery/Diagnostics Service.

Provides:
- Single authoritative `document_registry` table in instance/app.db linking:
  document_id <-> project_id (SavedProject) <-> session_id (ai_gen_sessions)
- Real file validation + SHA-256 checksums (never fabricates replacement artwork)
- Thumbnail validation & safe regeneration from valid source artwork
- Flask CLI commands:
    flask designs audit
    flask designs repair-previews [--dry-run]
    flask designs verify-assets
    flask designs verify-documents
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import click
from PIL import Image

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT_DIR, "instance", "app.db")


def ensure_registry_table() -> None:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with sqlite3.connect(DB_PATH, timeout=15) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS document_registry (
                document_id TEXT PRIMARY KEY,
                design_id TEXT DEFAULT '',
                project_id TEXT DEFAULT '',
                session_id TEXT DEFAULT '',
                owner_user_id INTEGER DEFAULT 0,
                company_id INTEGER DEFAULT 0,
                title TEXT DEFAULT 'Untitled Design',
                original_asset_path TEXT DEFAULT '',
                original_checksum TEXT DEFAULT '',
                current_asset_path TEXT DEFAULT '',
                current_checksum TEXT DEFAULT '',
                thumbnail_path TEXT DEFAULT '',
                revision INTEGER DEFAULT 1,
                width_px INTEGER DEFAULT 1536,
                height_px INTEGER DEFAULT 512,
                width_mm REAL DEFAULT 245.0,
                height_mm REAL DEFAULT 95.0,
                aspect_ratio TEXT DEFAULT '3:1',
                packaging_profile_id TEXT DEFAULT 'protein_jar',
                capacity TEXT DEFAULT '1kg',
                material_config_json TEXT DEFAULT '{}',
                status TEXT DEFAULT 'ready',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_docreg_proj ON document_registry(project_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_docreg_sess ON document_registry(session_id)")
        conn.commit()


def resolve_static_filepath(url_or_path: str) -> Optional[str]:
    raw = (url_or_path or "").strip()
    if not raw:
        return None
    if raw.startswith("/results-assets/"):
        rel = raw[len("/results-assets/"):].lstrip("/")
        res_dir = os.path.abspath(os.environ.get("RESULTS_DIR") or os.path.join(ROOT_DIR, "results"))
        cand = os.path.abspath(os.path.join(res_dir, rel.replace("/", os.sep)))
        if os.path.commonpath([res_dir, cand]) == res_dir:
            return cand
        return None
    if raw.startswith("/static/"):
        p = os.path.join(ROOT_DIR, raw.lstrip("/").replace("/", os.sep))
        return p
    if raw.startswith("static/"):
        return os.path.join(ROOT_DIR, raw.replace("/", os.sep))
    if os.path.isabs(raw) and os.path.isfile(raw):
        return raw
    return None


def validate_image_asset(url_or_path: str) -> Dict[str, Any]:
    """Validates an image asset on disk without modifying it."""
    raw = (url_or_path or "").strip()
    if not raw:
        return {"valid": False, "reason": "empty_url"}
    if raw.startswith("data:image/"):
        return {"valid": True, "kind": "data_url", "checksum": hashlib.sha256(raw.encode("utf-8")).hexdigest()}

    fpath = resolve_static_filepath(raw)
    if not fpath:
        # Could be /api/templates/assets/<id>/preview
        if raw.startswith("/api/templates/assets/"):
            parts = raw.split("/")
            try:
                tpl_id = int(parts[4])
                with sqlite3.connect(DB_PATH, timeout=10) as conn:
                    row = conn.execute(
                        "SELECT preview_path, thumbnail_path, svg_path FROM templates WHERE id = ?",
                        (tpl_id,),
                    ).fetchone()
                if row:
                    for candidate in (row[0], row[1]):
                        if candidate and os.path.isfile(os.path.join(ROOT_DIR, candidate)):
                            fpath = os.path.join(ROOT_DIR, candidate)
                            break
                    if not fpath:
                        return {"valid": False, "reason": "missing_template_preview", "template_id": tpl_id}
                else:
                    return {"valid": False, "reason": "template_not_found", "template_id": tpl_id}
            except Exception:
                return {"valid": False, "reason": "invalid_template_url"}
        else:
            return {"valid": False, "reason": "unresolvable_url"}

    if not os.path.isfile(fpath):
        return {"valid": False, "reason": "file_missing", "path": fpath}

    try:
        with open(fpath, "rb") as f:
            data = f.read()
        checksum = hashlib.sha256(data).hexdigest()
        with Image.open(fpath) as im:
            im.verify()
        with Image.open(fpath) as im:
            w, h = im.size
        if w <= 0 or h <= 0:
            return {"valid": False, "reason": "zero_dimensions", "path": fpath}
        return {
            "valid": True,
            "kind": "file",
            "path": fpath,
            "width": w,
            "height": h,
            "checksum": checksum,
            "size_bytes": len(data),
        }
    except Exception as exc:
        return {"valid": False, "reason": f"corrupt_image: {exc}", "path": fpath}


def register_or_update_document(
    *,
    document_id: str = "",
    project_id: str = "",
    session_id: str = "",
    owner_user_id: int = 0,
    company_id: int = 0,
    title: str = "AI Packaging Design",
    asset_url: str = "",
    thumbnail_url: str = "",
    width_px: int = 1536,
    height_px: int = 512,
    width_mm: float = 245.0,
    height_mm: float = 95.0,
    aspect_ratio: str = "3:1",
    packaging_profile_id: str = "protein_jar",
    capacity: str = "1kg",
    material_config: Optional[Dict[str, Any]] = None,
    revision: int = 1,
    db_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    if db_conn is None:
        ensure_registry_table()
    now_iso = datetime.utcnow().isoformat()
    val = validate_image_asset(asset_url)
    checksum = val.get("checksum", "")
    w_px = int(val.get("width") or width_px or 1536)
    h_px = int(val.get("height") or height_px or 512)

    own_conn = db_conn is None
    conn = db_conn if db_conn is not None else sqlite3.connect(DB_PATH, timeout=15)
    try:
        conn.row_factory = sqlite3.Row
        existing = None
        if document_id:
            existing = conn.execute("SELECT * FROM document_registry WHERE document_id = ?", (document_id,)).fetchone()
        if not existing and project_id:
            existing = conn.execute("SELECT * FROM document_registry WHERE project_id = ?", (project_id,)).fetchone()
        if not existing and session_id:
            existing = conn.execute("SELECT * FROM document_registry WHERE session_id = ?", (session_id,)).fetchone()

        if existing:
            doc_id = existing["document_id"]
            new_rev = max(int(existing["revision"] or 1), int(revision))
            conn.execute(
                """
                UPDATE document_registry SET
                    project_id = CASE WHEN ? != '' THEN ? ELSE project_id END,
                    session_id = CASE WHEN ? != '' THEN ? ELSE session_id END,
                    title = CASE WHEN ? != '' THEN ? ELSE title END,
                    current_asset_path = CASE WHEN ? != '' THEN ? ELSE current_asset_path END,
                    current_checksum = CASE WHEN ? != '' THEN ? ELSE current_checksum END,
                    thumbnail_path = CASE WHEN ? != '' THEN ? ELSE thumbnail_path END,
                    revision = ?,
                    width_px = ?,
                    height_px = ?,
                    width_mm = ?,
                    height_mm = ?,
                    aspect_ratio = ?,
                    packaging_profile_id = ?,
                    capacity = ?,
                    material_config_json = ?,
                    status = ?,
                    updated_at = ?
                WHERE document_id = ?
                """,
                (
                    project_id, project_id,
                    session_id, session_id,
                    title, title,
                    asset_url, asset_url,
                    checksum, checksum,
                    thumbnail_url or asset_url, thumbnail_url or asset_url,
                    new_rev, w_px, h_px, float(width_mm), float(height_mm),
                    aspect_ratio, packaging_profile_id, capacity,
                    json.dumps(material_config or {}),
                    "ready" if val.get("valid") else "needs_recovery",
                    now_iso, doc_id,
                ),
            )
            conn.commit()
        else:
            doc_id = document_id or f"doc_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO document_registry (
                    document_id, design_id, project_id, session_id, owner_user_id, company_id,
                    title, original_asset_path, original_checksum, current_asset_path, current_checksum,
                    thumbnail_path, revision, width_px, height_px, width_mm, height_mm, aspect_ratio,
                    packaging_profile_id, capacity, material_config_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id, project_id or session_id or doc_id, project_id, session_id,
                    int(owner_user_id), int(company_id), title,
                    asset_url, checksum, asset_url, checksum,
                    thumbnail_url or asset_url, int(revision), w_px, h_px,
                    float(width_mm), float(height_mm), aspect_ratio,
                    packaging_profile_id, capacity, json.dumps(material_config or {}),
                    "ready" if val.get("valid") else "needs_recovery",
                    now_iso, now_iso,
                ),
            )
            if own_conn:
                conn.commit()
    finally:
        if own_conn:
            conn.close()

    return {
        "document_id": doc_id,
        "project_id": project_id,
        "session_id": session_id,
        "checksum": checksum,
        "valid": bool(val.get("valid")),
        "width_px": w_px,
        "height_px": h_px,
    }


def audit_all_designs() -> Dict[str, Any]:
    """Audits all saved_projects, ai_gen_sessions, and templates for valid/missing/corrupt assets."""
    ensure_registry_table()
    report: Dict[str, Any] = {
        "saved_projects_total": 0,
        "saved_projects_valid": 0,
        "saved_projects_needs_recovery": [],
        "ai_sessions_total": 0,
        "ai_sessions_valid": 0,
        "ai_sessions_needs_recovery": [],
        "templates_total": 0,
        "templates_missing_preview": [],
    }
    with sqlite3.connect(DB_PATH, timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        for r in conn.execute("SELECT id, title, thumbnail, canvas_json FROM saved_projects"):
            report["saved_projects_total"] += 1
            cj = {}
            try:
                cj = json.loads(r["canvas_json"] or "{}")
            except Exception:
                pass
            src = cj.get("backgroundImageUrl") or r["thumbnail"] or ""
            v = validate_image_asset(src)
            if v.get("valid"):
                report["saved_projects_valid"] += 1
            else:
                report["saved_projects_needs_recovery"].append({
                    "id": r["id"], "title": r["title"], "src": src, "reason": v.get("reason")
                })

        if conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ai_gen_sessions'").fetchone():
            for r in conn.execute("SELECT id, title, concepts_json FROM ai_gen_sessions"):
                report["ai_sessions_total"] += 1
                cpts = json.loads(r["concepts_json"] or "[]")
                ok = False
                for c in cpts:
                    v = validate_image_asset(c.get("image_url", ""))
                    if v.get("valid"):
                        ok = True
                        break
                if ok:
                    report["ai_sessions_valid"] += 1
                else:
                    report["ai_sessions_needs_recovery"].append({"id": r["id"], "title": r["title"]})

        for r in conn.execute("SELECT id, title, preview_path, thumbnail_path FROM templates"):
            report["templates_total"] += 1
            pp = r["preview_path"] or r["thumbnail_path"] or ""
            if not pp or not os.path.isfile(os.path.join(ROOT_DIR, pp)):
                report["templates_missing_preview"].append({"id": r["id"], "title": r["title"]})

    return report


def repair_previews(dry_run: bool = False) -> Dict[str, Any]:
    """Repairs missing/stale thumbnails from valid source artwork without altering originals."""
    ensure_registry_table()
    repaired = 0
    skipped = 0
    needs_recovery = 0
    thumb_dir = os.path.join(ROOT_DIR, "static", "results", "thumbnails")
    os.makedirs(thumb_dir, exist_ok=True)

    with sqlite3.connect(DB_PATH, timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        for r in conn.execute("SELECT id, title, thumbnail, canvas_json FROM saved_projects"):
            cj = {}
            try:
                cj = json.loads(r["canvas_json"] or "{}")
            except Exception:
                pass
            src = cj.get("backgroundImageUrl") or ""
            thumb = r["thumbnail"] or ""
            v_thumb = validate_image_asset(thumb)
            if v_thumb.get("valid"):
                skipped += 1
                continue
            v_src = validate_image_asset(src)
            if v_src.get("valid") and v_src.get("path"):
                if not dry_run:
                    out_name = f"{r['id']}_thumb.png"
                    out_path = os.path.join(thumb_dir, out_name)
                    with Image.open(v_src["path"]) as im:
                        im_rgb = im.convert("RGBA")
                        im_rgb.thumbnail((640, 640), Image.Resampling.LANCZOS)
                        im_rgb.save(out_path, format="PNG")
                    new_thumb = f"/static/results/thumbnails/{out_name}"
                    conn.execute("UPDATE saved_projects SET thumbnail = ? WHERE id = ?", (new_thumb, r["id"]))
                repaired += 1
            else:
                needs_recovery += 1
        if not dry_run:
            conn.commit()

    return {"dry_run": dry_run, "repaired": repaired, "valid_skipped": skipped, "needs_recovery": needs_recovery}


def register_cli_commands(app: Any, designs_group: Any = None) -> None:
    grp = designs_group or app.cli.commands.get("designs")
    if grp is None:
        @app.cli.group("designs")
        def grp():
            """Design asset audit, verification, and recovery utilities."""

    @grp.command("audit")
    def designs_audit_cmd():
        click.echo(json.dumps(audit_all_designs(), indent=2))

    @grp.command("repair-previews")
    @click.option("--dry-run", is_flag=True, default=False)
    def designs_repair_cmd(dry_run: bool):
        click.echo(json.dumps(repair_previews(dry_run=dry_run), indent=2))

    @grp.command("verify-assets")
    def designs_verify_assets_cmd():
        rep = audit_all_designs()
        click.echo(json.dumps({
            "saved_projects_valid": rep["saved_projects_valid"],
            "saved_projects_needs_recovery": len(rep["saved_projects_needs_recovery"]),
            "ai_sessions_valid": rep["ai_sessions_valid"],
            "templates_missing_preview": len(rep["templates_missing_preview"]),
        }, indent=2))

    @grp.command("verify-documents")
    def designs_verify_documents_cmd():
        ensure_registry_table()
        with sqlite3.connect(DB_PATH, timeout=15) as conn:
            total = conn.execute("SELECT COUNT(*) FROM document_registry").fetchone()[0]
            ready = conn.execute("SELECT COUNT(*) FROM document_registry WHERE status='ready'").fetchone()[0]
        click.echo(json.dumps({"total_registered": total, "ready": ready}, indent=2))
