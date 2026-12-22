"""
Automatic Results Folder Discovery, SHA-256 Deduplication, Thumbnail Generation,
and Persistent Gallery Synchronization Service.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import click
from PIL import Image, ImageOps

from services.document_registry_service import ensure_registry_table, register_or_update_document

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT_DIR, "instance", "app.db")
RESULTS_DIR = os.path.abspath(os.environ.get("RESULTS_DIR") or os.path.join(ROOT_DIR, "results"))
THUMBNAILS_DIR = os.path.join(RESULTS_DIR, "thumbnails")
GENERATED_DIR = os.path.join(RESULTS_DIR, "generated")

SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif", ".svg"}
_SYNC_LOCK = threading.Lock()
_STARTUP_SYNC_DONE = False


def get_results_dir() -> str:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    os.makedirs(THUMBNAILS_DIR, exist_ok=True)
    os.makedirs(GENERATED_DIR, exist_ok=True)
    return RESULTS_DIR


def ensure_results_table() -> None:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with sqlite3.connect(DB_PATH, timeout=15) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS results_gallery_items (
                design_id TEXT PRIMARY KEY,
                asset_id TEXT NOT NULL,
                document_id TEXT DEFAULT '',
                project_id TEXT DEFAULT '',
                session_id TEXT DEFAULT '',
                original_filename TEXT NOT NULL,
                relative_path TEXT UNIQUE NOT NULL,
                file_format TEXT DEFAULT 'PNG',
                file_size INTEGER DEFAULT 0,
                sha256 TEXT NOT NULL,
                width INTEGER DEFAULT 0,
                height INTEGER DEFAULT 0,
                aspect_ratio TEXT DEFAULT '1:1',
                has_transparency INTEGER DEFAULT 0,
                title TEXT NOT NULL,
                category TEXT DEFAULT 'imported',
                source_type TEXT DEFAULT 'imported_results',
                prompt TEXT DEFAULT '',
                provider TEXT DEFAULT '',
                model TEXT DEFAULT '',
                thumbnail_rel_path TEXT DEFAULT '',
                owner_user_id INTEGER DEFAULT 0,
                company_id INTEGER DEFAULT 0,
                is_shared_library INTEGER DEFAULT 1,
                is_favourite INTEGER DEFAULT 0,
                is_archived INTEGER DEFAULT 0,
                availability TEXT DEFAULT 'available',
                revision INTEGER DEFAULT 1,
                file_mtime REAL DEFAULT 0,
                created_at TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_rgi_sha256 ON results_gallery_items(sha256)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_rgi_avail ON results_gallery_items(availability, is_archived)")
        conn.commit()


def _infer_category_from_name(name: str) -> str:
    low = (name or "").lower()
    if any(k in low for k in ("whey", "protein", "isolate", "gainer", "mass")):
        return "protein"
    if "creatine" in low:
        return "creatine"
    if any(k in low for k in ("capsule", "tablet", "biotin", "omega", "vitamin", "pill")):
        return "capsules"
    if any(k in low for k in ("pouch", "sachet", "stick")):
        return "pouches"
    return "imported"


def _human_title_from_filename(fname: str) -> str:
    stem = os.path.splitext(fname)[0]
    cleaned = re.sub(r"[_\-]+", " ", stem).strip()
    return cleaned or fname


def _compute_sha256(fpath: str) -> str:
    h = hashlib.sha256()
    with open(fpath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _inspect_image_file(fpath: str, ext: str) -> Dict[str, Any]:
    if ext == ".svg":
        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read(4096)
        w, h = 1024, 1024
        mw = re.search(r'width=["\'](\d+(?:\.\d+)?)', txt)
        mh = re.search(r'height=["\'](\d+(?:\.\d+)?)', txt)
        if mw and mh:
            w = max(1, int(float(mw.group(1))))
            h = max(1, int(float(mh.group(1))))
        return {"valid": True, "width": w, "height": h, "format": "SVG", "has_transparency": True}

    with Image.open(fpath) as im:
        im.verify()
    with Image.open(fpath) as im:
        im = ImageOps.exif_transpose(im)
        w, h = im.size
        has_alpha = im.mode in ("RGBA", "LA") or ("transparency" in im.info)
        fmt = (im.format or ext.lstrip(".")).upper()
    if w <= 0 or h <= 0:
        return {"valid": False, "error": "Zero image dimensions"}
    return {"valid": True, "width": w, "height": h, "format": fmt, "has_transparency": has_alpha}


def generate_contain_thumbnail(src_path: str, asset_id: str, ext: str, force: bool = False) -> str:
    """Generates a contain-fitted thumbnail on a neutral #F3F6EC backdrop (never black/cropped)."""
    get_results_dir()
    if ext == ".svg":
        # SVGs render cleanly at any size directly
        return ""
    thumb_name = f"{asset_id}.webp"
    thumb_abs = os.path.join(THUMBNAILS_DIR, thumb_name)
    if not force and os.path.isfile(thumb_abs) and os.path.getsize(thumb_abs) > 100:
        return f"thumbnails/{thumb_name}"

    with Image.open(src_path) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((520, 520), Image.Resampling.LANCZOS)
        if im.mode in ("RGBA", "LA") or ("transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (243, 246, 236, 255))
            bg.alpha_composite(rgba)
            out_im = bg.convert("RGB")
        else:
            out_im = im.convert("RGB")
        tmp_path = thumb_abs + ".tmp"
        out_im.save(tmp_path, format="WEBP", quality=88)
        os.replace(tmp_path, thumb_abs)
    return f"thumbnails/{thumb_name}"


def _iter_results_files() -> List[str]:
    base = get_results_dir()
    found: List[str] = []
    for root, dirs, files in os.walk(base):
        # Skip thumbnails and hidden temp directories
        dirs[:] = [d for d in dirs if d.lower() not in ("thumbnails", ".tmp", "__pycache__")]
        for fn in sorted(files):
            if fn.startswith(".") or fn.endswith((".tmp", ".part")):
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext in SUPPORTED_EXTS:
                found.append(os.path.join(root, fn))
    return found


def scan_results_dry_run() -> Dict[str, Any]:
    ensure_results_table()
    files = _iter_results_files()
    valid, corrupt = 0, []
    for fp in files:
        ext = os.path.splitext(fp)[1].lower()
        try:
            info = _inspect_image_file(fp, ext)
            if info.get("valid"):
                valid += 1
            else:
                corrupt.append({"path": fp, "error": info.get("error", "invalid")})
        except Exception as exc:
            corrupt.append({"path": fp, "error": str(exc)})
    with sqlite3.connect(DB_PATH, timeout=15) as conn:
        existing_cnt = conn.execute("SELECT COUNT(*) FROM results_gallery_items").fetchone()[0]
    return {
        "results_dir": RESULTS_DIR,
        "total_discovered": len(files),
        "valid_artwork": valid,
        "corrupt_files": corrupt,
        "existing_registered": existing_cnt,
    }


def sync_results_folder(rebuild_thumbnails: bool = False, wait: bool = False) -> Dict[str, Any]:
    """Incrementally scans RESULTS_DIR, deduplicates by SHA-256, generates thumbnails, and updates DB."""
    if not _SYNC_LOCK.acquire(blocking=wait):
        return {"skipped_busy": True}
    try:
        ensure_results_table()
        ensure_registry_table()
        base = get_results_dir()
        files = _iter_results_files()
        now_iso = datetime.utcnow().isoformat()

        stats = {
            "results_dir": base,
            "discovered": len(files),
            "valid": 0,
            "newly_imported": 0,
            "unchanged": 0,
            "duplicates_skipped": 0,
            "thumbnails_generated": 0,
            "missing_marked": 0,
            "corrupted": [],
        }

        seen_rel_paths: set[str] = set()
        with sqlite3.connect(DB_PATH, timeout=20) as conn:
            conn.row_factory = sqlite3.Row
            existing_by_rel = {
                r["relative_path"]: dict(r)
                for r in conn.execute("SELECT * FROM results_gallery_items").fetchall()
            }
            existing_by_sha = {
                r["sha256"]: dict(r)
                for r in conn.execute("SELECT * FROM results_gallery_items WHERE availability='available'").fetchall()
            }

            for abs_path in files:
                rel_path = os.path.relpath(abs_path, base).replace("\\", "/")
                seen_rel_paths.add(rel_path)
                ext = os.path.splitext(abs_path)[1].lower()
                st = os.stat(abs_path)
                prev = existing_by_rel.get(rel_path)

                # Fast incremental skip if file size & mtime unchanged and thumbnail exists
                if (
                    prev
                    and not rebuild_thumbnails
                    and int(prev.get("file_size") or 0) == int(st.st_size)
                    and abs(float(prev.get("file_mtime") or 0) - float(st.st_mtime)) < 0.01
                    and prev.get("availability") == "available"
                    and (not prev.get("thumbnail_rel_path") or os.path.isfile(os.path.join(base, prev["thumbnail_rel_path"])))
                ):
                    stats["valid"] += 1
                    stats["unchanged"] += 1
                    continue

                try:
                    info = _inspect_image_file(abs_path, ext)
                    if not info.get("valid"):
                        stats["corrupted"].append({"path": rel_path, "error": info.get("error", "invalid")})
                        if prev:
                            conn.execute(
                                "UPDATE results_gallery_items SET availability='corrupted', updated_at=? WHERE design_id=?",
                                (now_iso, prev["design_id"]),
                            )
                        continue
                except Exception as exc:
                    stats["corrupted"].append({"path": rel_path, "error": str(exc)})
                    if prev:
                        conn.execute(
                            "UPDATE results_gallery_items SET availability='corrupted', updated_at=? WHERE design_id=?",
                            (now_iso, prev["design_id"]),
                        )
                    continue

                stats["valid"] += 1
                sha = _compute_sha256(abs_path)

                if prev:
                    thumb_rel = generate_contain_thumbnail(abs_path, prev["asset_id"], ext, force=rebuild_thumbnails)
                    if thumb_rel:
                        stats["thumbnails_generated"] += 1
                    conn.execute(
                        """
                        UPDATE results_gallery_items
                        SET sha256=?, file_size=?, file_mtime=?, width=?, height=?,
                            thumbnail_rel_path=?, availability='available', updated_at=?
                        WHERE design_id=?
                        """,
                        (sha, st.st_size, st.st_mtime, info["width"], info["height"], thumb_rel, now_iso, prev["design_id"]),
                    )
                    continue

                # Duplicate prevention by SHA-256
                dup = existing_by_sha.get(sha)
                if dup and os.path.isfile(os.path.join(base, dup["relative_path"])):
                    stats["duplicates_skipped"] += 1
                    continue

                design_id = f"res_{uuid.uuid4().hex[:12]}"
                asset_id = f"ast_{uuid.uuid4().hex[:12]}"
                fname = os.path.basename(abs_path)
                title = _human_title_from_filename(fname)
                cat = _infer_category_from_name(rel_path)
                ratio_str = f"{(info['width'] / max(1, info['height'])):.2f}:1"
                thumb_rel = generate_contain_thumbnail(abs_path, asset_id, ext, force=True)
                if thumb_rel:
                    stats["thumbnails_generated"] += 1
                created_iso = datetime.utcfromtimestamp(st.st_mtime).isoformat()

                asset_url = f"/results-assets/{rel_path}"
                thumb_url = f"/results-assets/{thumb_rel}" if thumb_rel else asset_url
                doc = register_or_update_document(
                    project_id="",
                    session_id=design_id,
                    owner_user_id=0,
                    company_id=0,
                    title=title,
                    asset_url=asset_url,
                    thumbnail_url=thumb_url,
                    width_px=info["width"],
                    height_px=info["height"],
                    aspect_ratio=ratio_str,
                    db_conn=conn,
                )

                conn.execute(
                    """
                    INSERT INTO results_gallery_items (
                        design_id, asset_id, document_id, project_id, session_id,
                        original_filename, relative_path, file_format, file_size, sha256,
                        width, height, aspect_ratio, has_transparency, title, category,
                        source_type, prompt, provider, model, thumbnail_rel_path,
                        owner_user_id, company_id, is_shared_library, is_favourite, is_archived,
                        availability, revision, file_mtime, created_at, imported_at, updated_at
                    ) VALUES (?, ?, ?, '', '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'imported_results', '', '', '', ?, 0, 0, 1, 0, 0, 'available', 1, ?, ?, ?, ?)
                    """,
                    (
                        design_id, asset_id, doc["document_id"], fname, rel_path, info["format"],
                        st.st_size, sha, info["width"], info["height"], ratio_str,
                        1 if info["has_transparency"] else 0, title, cat, thumb_rel,
                        st.st_mtime, created_iso, now_iso, now_iso,
                    ),
                )
                existing_by_sha[sha] = {"relative_path": rel_path, "sha256": sha}
                stats["newly_imported"] += 1

            # Mark missing files without deleting DB records
            for rel_path, prev in existing_by_rel.items():
                if rel_path not in seen_rel_paths and prev.get("availability") == "available":
                    conn.execute(
                        "UPDATE results_gallery_items SET availability='missing', updated_at=? WHERE design_id=?",
                        (now_iso, prev["design_id"]),
                    )
                    stats["missing_marked"] += 1

            conn.commit()
        return stats
    finally:
        _SYNC_LOCK.release()


def save_generated_image_to_results(
    raw_bytes: bytes,
    *,
    ext: str = ".png",
    prefix: str = "aigen",
    title: str = "AI Packaging Design",
    prompt: str = "",
    provider: str = "",
    model: str = "",
    category: str = "protein",
    source_type: str = "ai_generator",
    owner_user_id: int = 0,
    company_id: int = 0,
    session_id: str = "",
    project_id: str = "",
) -> Dict[str, Any]:
    """Atomically saves a newly generated image into results/generated/YYYY/MM/ and registers it."""
    ensure_results_table()
    now = datetime.utcnow()
    sub_dir = os.path.join(get_results_dir(), "generated", now.strftime("%Y"), now.strftime("%m"))
    os.makedirs(sub_dir, exist_ok=True)
    safe_ext = ext if ext.startswith(".") else f".{ext}"
    fname = f"{prefix}_{uuid.uuid4().hex[:10]}{safe_ext}"
    abs_path = os.path.join(sub_dir, fname)
    tmp_path = abs_path + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(raw_bytes)
    os.replace(tmp_path, abs_path)

    info = _inspect_image_file(abs_path, safe_ext.lower())
    if not info.get("valid"):
        try:
            os.remove(abs_path)
        except OSError:
            pass
        raise ValueError(info.get("error") or "Generated image failed validation")

    rel_path = os.path.relpath(abs_path, RESULTS_DIR).replace("\\", "/")
    sha = _compute_sha256(abs_path)
    design_id = f"res_{uuid.uuid4().hex[:12]}"
    asset_id = f"ast_{uuid.uuid4().hex[:12]}"
    thumb_rel = generate_contain_thumbnail(abs_path, asset_id, safe_ext.lower(), force=True)
    ratio_str = f"{(info['width'] / max(1, info['height'])):.2f}:1"
    st = os.stat(abs_path)
    now_iso = now.isoformat()

    asset_url = f"/results-assets/{rel_path}"
    thumb_url = f"/results-assets/{thumb_rel}" if thumb_rel else asset_url
    doc = register_or_update_document(
        project_id=project_id,
        session_id=session_id or design_id,
        owner_user_id=owner_user_id,
        company_id=company_id,
        title=title,
        asset_url=asset_url,
        thumbnail_url=thumb_url,
        width_px=info["width"],
        height_px=info["height"],
        aspect_ratio=ratio_str,
    )

    with sqlite3.connect(DB_PATH, timeout=15) as conn:
        conn.execute(
            """
            INSERT INTO results_gallery_items (
                design_id, asset_id, document_id, project_id, session_id,
                original_filename, relative_path, file_format, file_size, sha256,
                width, height, aspect_ratio, has_transparency, title, category,
                source_type, prompt, provider, model, thumbnail_rel_path,
                owner_user_id, company_id, is_shared_library, is_favourite, is_archived,
                availability, revision, file_mtime, created_at, imported_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 'available', 1, ?, ?, ?, ?)
            """,
            (
                design_id, asset_id, doc["document_id"], project_id, session_id,
                fname, rel_path, info["format"], st.st_size, sha,
                info["width"], info["height"], ratio_str,
                1 if info["has_transparency"] else 0, title, category or _infer_category_from_name(title),
                source_type, prompt, provider, model, thumb_rel,
                int(owner_user_id), int(company_id), st.st_mtime, now_iso, now_iso, now_iso,
            ),
        )
        conn.commit()

    return {
        "design_id": design_id,
        "asset_id": asset_id,
        "document_id": doc["document_id"],
        "image_url": asset_url,
        "thumbnail_url": thumb_url,
        "relative_path": rel_path,
        "filename": fname,
        "width": info["width"],
        "height": info["height"],
        "sha256": sha,
    }


def start_background_results_sync() -> None:
    global _STARTUP_SYNC_DONE
    if _STARTUP_SYNC_DONE:
        return
    _STARTUP_SYNC_DONE = True
    threading.Thread(target=sync_results_folder, kwargs={"rebuild_thumbnails": False}, daemon=True, name="gomzi-results-sync").start()


def register_results_cli(app: Any) -> None:
    @app.cli.group("results")
    def results_cli():
        """Managed results/ folder discovery, sync, and thumbnail commands."""

    @results_cli.command("scan")
    def results_scan_cmd():
        click.echo(json.dumps(scan_results_dry_run(), indent=2))

    @results_cli.command("sync")
    def results_sync_cmd():
        click.echo(json.dumps(sync_results_folder(rebuild_thumbnails=False, wait=True), indent=2))

    @results_cli.command("rebuild-thumbnails")
    def results_rebuild_cmd():
        click.echo(json.dumps(sync_results_folder(rebuild_thumbnails=True, wait=True), indent=2))

    @results_cli.command("verify")
    def results_verify_cmd():
        ensure_results_table()
        missing, corrupt, ok = 0, 0, 0
        with sqlite3.connect(DB_PATH, timeout=15) as conn:
            conn.row_factory = sqlite3.Row
            for r in conn.execute("SELECT design_id, relative_path, sha256 FROM results_gallery_items"):
                fp = os.path.join(RESULTS_DIR, r["relative_path"])
                if not os.path.isfile(fp):
                    missing += 1
                elif _compute_sha256(fp) != r["sha256"]:
                    corrupt += 1
                else:
                    ok += 1
        click.echo(json.dumps({"verified_ok": ok, "missing": missing, "checksum_mismatch": corrupt}, indent=2))

    @results_cli.command("status")
    def results_status_cmd():
        ensure_results_table()
        with sqlite3.connect(DB_PATH, timeout=15) as conn:
            total = conn.execute("SELECT COUNT(*) FROM results_gallery_items").fetchone()[0]
            avail = conn.execute("SELECT COUNT(*) FROM results_gallery_items WHERE availability='available' AND is_archived=0").fetchone()[0]
            favs = conn.execute("SELECT COUNT(*) FROM results_gallery_items WHERE is_favourite=1 AND is_archived=0").fetchone()[0]
        click.echo(json.dumps({"results_dir": RESULTS_DIR, "total": total, "available": avail, "favourites": favs}, indent=2))
