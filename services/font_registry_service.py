"""
Centralized Python Font Registry & Google Fonts Synchronization Engine.

Uses `fontTools` to inspect TTF/OTF/TTC/WOFF/WOFF2 and OpenType Variable Fonts,
indexes every distinct font face by SHA-256 checksum into SQLite (`font_faces`),
discovers platform system/user fonts + project fonts + uploaded fonts, and
supports resumable legal Google Fonts synchronization (OFL/Apache-2.0).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from fontTools.ttLib import TTFont, TTCollection

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_PATH = os.path.join(ROOT_DIR, "instance", "app.db")
MANAGED_FONTS_DIR = os.path.join(ROOT_DIR, "storage", "fonts")
GOOGLE_FONTS_DIR = os.path.join(MANAGED_FONTS_DIR, "google")
UPLOADED_FONTS_DIR = os.path.join(MANAGED_FONTS_DIR, "uploaded")
PROJECT_FONTS_DIR = os.path.join(ROOT_DIR, "static", "fonts")

SUPPORTED_EXTS = (".ttf", ".otf", ".ttc", ".woff", ".woff2")

# Priority open-source font families (OFL / Apache-2.0) with direct Google Fonts GitHub raw paths
PRIORITY_GOOGLE_FAMILIES: List[Dict[str, Any]] = [
    # Serif & Editorial (Regular + Italic + Bold + Bold Italic)
    {"family": "Noto Serif", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/notoserif", "files": ["NotoSerif[wdth,wght].ttf", "NotoSerif-Italic[wdth,wght].ttf"]},
    {"family": "Playfair Display", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/playfairdisplay", "files": ["PlayfairDisplay[wght].ttf", "PlayfairDisplay-Italic[wght].ttf"]},
    {"family": "Lora", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/lora", "files": ["Lora[wght].ttf", "Lora-Italic[wght].ttf"]},
    {"family": "Merriweather", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/merriweather", "files": ["Merriweather[opsz,wdth,wght].ttf", "Merriweather-Italic[opsz,wdth,wght].ttf"]},
    {"family": "EB Garamond", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/ebgaramond", "files": ["EBGaramond[wght].ttf", "EBGaramond-Italic[wght].ttf"]},
    {"family": "Cormorant Garamond", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/cormorantgaramond", "files": ["CormorantGaramond[wght].ttf", "CormorantGaramond-Italic[wght].ttf"]},
    {"family": "Crimson Pro", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/crimsonpro", "files": ["CrimsonPro[wght].ttf", "CrimsonPro-Italic[wght].ttf"]},
    {"family": "Libre Baskerville", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/librebaskerville", "files": ["LibreBaskerville-Regular.ttf", "LibreBaskerville-Italic.ttf", "LibreBaskerville-Bold.ttf"]},
    {"family": "Spectral", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/spectral", "files": ["Spectral-Regular.ttf", "Spectral-Italic.ttf", "Spectral-Bold.ttf", "Spectral-BoldItalic.ttf"]},
    {"family": "Source Serif 4", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/sourceserif4", "files": ["SourceSerif4[opsz,wght].ttf", "SourceSerif4-Italic[opsz,wght].ttf"]},
    # Sans-Serif
    {"family": "Inter", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/inter", "files": ["Inter[opsz,wght].ttf", "Inter-Italic[opsz,wght].ttf"]},
    {"family": "Montserrat", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/montserrat", "files": ["Montserrat[wght].ttf", "Montserrat-Italic[wght].ttf"]},
    {"family": "Poppins", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/poppins", "files": ["Poppins-Regular.ttf", "Poppins-Italic.ttf", "Poppins-Bold.ttf", "Poppins-BoldItalic.ttf"]},
    {"family": "Roboto", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/roboto", "files": ["Roboto[wdth,wght].ttf", "Roboto-Italic[wdth,wght].ttf"]},
    {"family": "Open Sans", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/opensans", "files": ["OpenSans[wdth,wght].ttf", "OpenSans-Italic[wdth,wght].ttf"]},
    {"family": "Lato", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/lato", "files": ["Lato-Regular.ttf", "Lato-Italic.ttf", "Lato-Bold.ttf", "Lato-BoldItalic.ttf"]},
    # Sports & Supplement Display
    {"family": "Oswald", "category": "display", "license": "OFL-1.1", "repo_dir": "ofl/oswald", "files": ["Oswald[wght].ttf"]},
    {"family": "Bebas Neue", "category": "display", "license": "OFL-1.1", "repo_dir": "ofl/bebasneue", "files": ["BebasNeue-Regular.ttf"]},
    {"family": "Anton", "category": "display", "license": "OFL-1.1", "repo_dir": "ofl/anton", "files": ["Anton-Regular.ttf"]},
    {"family": "Barlow Condensed", "category": "display", "license": "OFL-1.1", "repo_dir": "ofl/barlowcondensed", "files": ["BarlowCondensed-Regular.ttf", "BarlowCondensed-Italic.ttf", "BarlowCondensed-Bold.ttf", "BarlowCondensed-BoldItalic.ttf"]},
    {"family": "Roboto Condensed", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/robotocondensed", "files": ["RobotoCondensed[wght].ttf", "RobotoCondensed-Italic[wght].ttf"]},
    {"family": "Archivo Narrow", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/archivonarrow", "files": ["ArchivoNarrow[wght].ttf", "ArchivoNarrow-Italic[wght].ttf"]},
    {"family": "Teko", "category": "display", "license": "OFL-1.1", "repo_dir": "ofl/teko", "files": ["Teko[wght].ttf"]},
    # Multilingual (Gujarati & Devanagari)
    {"family": "Noto Sans Gujarati", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/notosansgujarati", "files": ["NotoSansGujarati[wdth,wght].ttf"]},
    {"family": "Noto Serif Gujarati", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/notoserifgujarati", "files": ["NotoSerifGujarati[wght].ttf"]},
    {"family": "Noto Sans Devanagari", "category": "sans-serif", "license": "OFL-1.1", "repo_dir": "ofl/notosansdevanagari", "files": ["NotoSansDevanagari[wdth,wght].ttf"]},
    {"family": "Noto Serif Devanagari", "category": "serif", "license": "OFL-1.1", "repo_dir": "ofl/notoserifdevanagari", "files": ["NotoSerifDevanagari[wght].ttf"]},
]


def _get_conn(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def ensure_font_registry_schema(db_path: str = DEFAULT_DB_PATH) -> None:
    with _get_conn(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS font_faces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                face_id TEXT UNIQUE NOT NULL,
                family TEXT NOT NULL,
                subfamily TEXT NOT NULL,
                postscript_name TEXT DEFAULT '',
                file_path TEXT NOT NULL,
                ttc_index INTEGER DEFAULT 0,
                sha256 TEXT NOT NULL,
                weight INTEGER DEFAULT 400,
                style TEXT DEFAULT 'normal',
                width_class INTEGER DEFAULT 5,
                italic_angle REAL DEFAULT 0.0,
                is_serif INTEGER DEFAULT 0,
                is_monospace INTEGER DEFAULT 0,
                category TEXT DEFAULT 'sans-serif',
                variable_axes TEXT DEFAULT '{}',
                unicode_ranges TEXT DEFAULT '[]',
                units_per_em INTEGER DEFAULT 1000,
                ascender INTEGER DEFAULT 800,
                descender INTEGER DEFAULT -200,
                file_format TEXT DEFAULT 'ttf',
                source_type TEXT DEFAULT 'system',
                source_url TEXT DEFAULT '',
                license TEXT DEFAULT 'system',
                fs_type INTEGER DEFAULT 0,
                is_embeddable INTEGER DEFAULT 1,
                created_at REAL DEFAULT 0.0
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_font_family ON font_faces(family)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_font_style_weight ON font_faces(style, weight, is_serif)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_font_sha ON font_faces(sha256)")
        conn.commit()


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _name_record(tt: TTFont, name_id: int) -> str:
    try:
        name_tbl = tt["name"]
        for plat in (3, 1, 0):
            rec = name_tbl.getName(name_id, plat, 1 if plat == 3 else 0)
            if rec:
                return rec.toUnicode().strip()
        for rec in name_tbl.names:
            if rec.nameID == name_id:
                return rec.toUnicode().strip()
    except Exception:
        pass
    return ""


def _classify_category(family: str, is_serif: bool, is_mono: bool) -> str:
    fl = family.lower()
    if is_mono or "mono" in fl or "code" in fl or "consola" in fl:
        return "monospace"
    if any(k in fl for k in ("anton", "bebas", "oswald", "impact", "teko", "russo", "orbitron", "condensed", "display", "black")):
        return "display"
    if is_serif or any(k in fl for k in ("serif", "garamond", "baskerville", "georgia", "times", "palatino", "cambria", "lora", "merriweather", "playfair", "crimson", "spectral", "bodoni")):
        return "serif"
    if any(k in fl for k in ("script", "hand", "cursive", "brush", "pacifico")):
        return "handwriting"
    return "sans-serif"


def extract_font_metadata(file_path: str, source_type: str = "system", source_url: str = "", license_name: str = "system") -> List[Dict[str, Any]]:
    """Parse TTF/OTF/TTC/WOFF/WOFF2 metadata via fontTools without loading all fonts into RAM."""
    ext = os.path.splitext(file_path)[1].lower().lstrip(".")
    sha = _sha256_file(file_path)
    out: List[Dict[str, Any]] = []

    def _inspect_tt(tt: TTFont, idx: int) -> Dict[str, Any]:
        family = _name_record(tt, 16) or _name_record(tt, 1) or os.path.splitext(os.path.basename(file_path))[0]
        subfamily = _name_record(tt, 17) or _name_record(tt, 2) or "Regular"
        ps_name = _name_record(tt, 6) or ""

        os2 = tt["OS/2"] if "OS/2" in tt else None
        post = tt["post"] if "post" in tt else None
        head = tt["head"] if "head" in tt else None
        hhea = tt["hhea"] if "hhea" in tt else None

        weight = int(getattr(os2, "usWeightClass", 400) or 400)
        width_class = int(getattr(os2, "usWidthClass", 5) or 5)
        fs_sel = int(getattr(os2, "fsSelection", 0) or 0)
        fs_type = int(getattr(os2, "fsType", 0) or 0)
        italic_angle = float(getattr(post, "italicAngle", 0.0) or 0.0)
        is_fixed = bool(getattr(post, "isFixedPitch", 0))

        sub_low = subfamily.lower()
        is_italic = bool((fs_sel & 0x01) or (fs_sel & 0x200) or abs(italic_angle) >= 1.5 or "italic" in sub_low or "oblique" in sub_low or "slant" in sub_low)
        style = "italic" if is_italic else "normal"

        # Panose / IBM family class serif detection
        is_serif = False
        try:
            fam_class = (int(getattr(os2, "sFamilyClass", 0) or 0) >> 8)
            panose = getattr(os2, "panose", None)
            serif_style = int(getattr(panose, "bSerifStyle", 0) or 0) if panose else 0
            if fam_class in (1, 2, 3, 4, 5, 7):
                is_serif = True
            elif 2 <= serif_style <= 10:
                is_serif = True
        except Exception:
            pass
        if not is_serif and any(k in family.lower() for k in ("serif", "garamond", "baskerville", "georgia", "times", "palatino", "cambria", "lora", "merriweather", "playfair", "crimson", "spectral", "bodoni")):
            is_serif = True

        axes = {}
        if "fvar" in tt:
            try:
                for ax in tt["fvar"].axes:
                    axes[ax.axisTag] = {"min": float(ax.minValue), "default": float(ax.defaultValue), "max": float(ax.maxValue)}
            except Exception:
                pass

        category = _classify_category(family, is_serif, is_fixed)
        if category == "serif":
            is_serif = True

        # fsType bit 1 (0x02) = Restricted License embedding; otherwise embeddable
        is_embeddable = 0 if (fs_type & 0x02) else 1
        face_id = hashlib.sha256(f"{sha}:{idx}".encode("ascii")).hexdigest()[:20]

        return {
            "face_id": face_id,
            "family": family,
            "subfamily": subfamily,
            "postscript_name": ps_name,
            "file_path": os.path.abspath(file_path),
            "ttc_index": idx,
            "sha256": sha,
            "weight": weight,
            "style": style,
            "width_class": width_class,
            "italic_angle": round(italic_angle, 2),
            "is_serif": 1 if is_serif else 0,
            "is_monospace": 1 if is_fixed else 0,
            "category": category,
            "variable_axes": json.dumps(axes),
            "unicode_ranges": "[]",
            "units_per_em": int(getattr(head, "unitsPerEm", 1000) or 1000),
            "ascender": int(getattr(hhea, "ascender", 800) or 800),
            "descender": int(getattr(hhea, "descender", -200) or -200),
            "file_format": ext,
            "source_type": source_type,
            "source_url": source_url,
            "license": license_name,
            "fs_type": fs_type,
            "is_embeddable": is_embeddable,
            "created_at": time.time(),
        }

    try:
        if ext == "ttc":
            col = TTCollection(file_path)
            for idx, tt in enumerate(col.fonts):
                out.append(_inspect_tt(tt, idx))
            col.close()
        else:
            tt = TTFont(file_path, lazy=True)
            out.append(_inspect_tt(tt, 0))
            tt.close()
    except Exception:
        return []
    return out


def upsert_font_records(records: List[Dict[str, Any]], db_path: str = DEFAULT_DB_PATH) -> int:
    if not records:
        return 0
    ensure_font_registry_schema(db_path)
    inserted = 0
    with _get_conn(db_path) as conn:
        for r in records:
            conn.execute(
                """
                INSERT INTO font_faces (
                    face_id, family, subfamily, postscript_name, file_path, ttc_index,
                    sha256, weight, style, width_class, italic_angle, is_serif, is_monospace,
                    category, variable_axes, unicode_ranges, units_per_em, ascender, descender,
                    file_format, source_type, source_url, license, fs_type, is_embeddable, created_at
                ) VALUES (
                    :face_id, :family, :subfamily, :postscript_name, :file_path, :ttc_index,
                    :sha256, :weight, :style, :width_class, :italic_angle, :is_serif, :is_monospace,
                    :category, :variable_axes, :unicode_ranges, :units_per_em, :ascender, :descender,
                    :file_format, :source_type, :source_url, :license, :fs_type, :is_embeddable, :created_at
                )
                ON CONFLICT(face_id) DO UPDATE SET
                    file_path = excluded.file_path,
                    source_type = excluded.source_type,
                    license = excluded.license
                """,
                r,
            )
            inserted += 1
        conn.commit()
    return inserted


def scan_and_index_fonts(
    extra_dirs: Optional[List[str]] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Discover installed fonts on Windows, Linux and macOS, plus managed project fonts."""
    ensure_font_registry_schema(db_path)
    search_roots: List[Tuple[str, str, str]] = [
        (GOOGLE_FONTS_DIR, "google-fonts", "OFL-1.1"),
        (UPLOADED_FONTS_DIR, "uploaded", "user-uploaded"),
        (PROJECT_FONTS_DIR, "project", "OFL-1.1"),
        (r"C:\Windows\Fonts", "windows-system", "system"),
        (os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts"), "windows-user", "system"),
    ]
    if sys.platform.startswith("linux"):
        search_roots.extend([
            ("/usr/share/fonts/truetype", "linux-system", "system"),
            ("/usr/share/fonts/opentype", "linux-system", "system"),
            ("/usr/local/share/fonts", "linux-system", "system"),
            (os.path.expanduser("~/.local/share/fonts"), "linux-user", "system"),
            (os.path.expanduser("~/.fonts"), "linux-user", "system"),
        ])
    elif sys.platform == "darwin":
        search_roots.extend([
            ("/System/Library/Fonts", "macos-system", "system"),
            ("/Library/Fonts", "macos-system", "system"),
            (os.path.expanduser("~/Library/Fonts"), "macos-user", "system"),
        ])
    for d in (extra_dirs or []):
        search_roots.append((d, "custom", "custom"))

    existing_shas: set[str] = set()
    with _get_conn(db_path) as conn:
        for row in conn.execute("SELECT DISTINCT sha256, file_path FROM font_faces"):
            if row["file_path"] and os.path.isfile(row["file_path"]):
                existing_shas.add(row["sha256"])

    scanned_files = 0
    indexed_faces = 0
    skipped_dup = 0

    for root_dir, src_type, lic in search_roots:
        if not root_dir or not os.path.isdir(root_dir):
            continue
        for dirpath, _, filenames in os.walk(root_dir):
            for fn in filenames:
                if not fn.lower().endswith(SUPPORTED_EXTS):
                    continue
                fpath = os.path.join(dirpath, fn)
                scanned_files += 1
                try:
                    sha = _sha256_file(fpath)
                except Exception:
                    continue
                if sha in existing_shas:
                    skipped_dup += 1
                    continue
                recs = extract_font_metadata(fpath, source_type=src_type, license_name=lic)
                if recs:
                    indexed_faces += upsert_font_records(recs, db_path=db_path)
                    existing_shas.add(sha)

    return {
        "scanned_files": scanned_files,
        "indexed_new_faces": indexed_faces,
        "skipped_existing": skipped_dup,
    }


def sync_priority_google_fonts(
    families: Optional[List[str]] = None,
    max_families: int = 25,
    db_path: str = DEFAULT_DB_PATH,
    min_free_mb: int = 100,
) -> Dict[str, Any]:
    """Download legally redistributable Google Fonts (OFL) into `storage/fonts/google/` and index them."""
    ensure_font_registry_schema(db_path)
    os.makedirs(GOOGLE_FONTS_DIR, exist_ok=True)
    free_mb = shutil.disk_usage(GOOGLE_FONTS_DIR).free / (1024 * 1024)
    if free_mb < min_free_mb:
        return {"ok": False, "error": f"Insufficient disk space ({free_mb:.1f} MB free)"}

    targets = PRIORITY_GOOGLE_FAMILIES
    if families:
        fam_set = {f.strip().lower() for f in families}
        targets = [x for x in PRIORITY_GOOGLE_FAMILIES if x["family"].lower() in fam_set]
    targets = targets[:max_families]

    downloaded = 0
    indexed = 0
    errors: List[str] = []

    for item in targets:
        fam_slug = item["family"].lower().replace(" ", "_")
        fam_dir = os.path.join(GOOGLE_FONTS_DIR, fam_slug)
        os.makedirs(fam_dir, exist_ok=True)
        for fname in item["files"]:
            dest = os.path.join(fam_dir, fname)
            url = f"https://raw.githubusercontent.com/google/fonts/main/{item['repo_dir']}/{fname}"
            if not os.path.isfile(dest) or os.path.getsize(dest) < 1024:
                tmp_dest = dest + ".part"
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "GOMZI-BOB-FontManager/1.0"})
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        data = resp.read()
                    if len(data) < 1024:
                        raise ValueError("Downloaded font file too small")
                    with open(tmp_dest, "wb") as f:
                        f.write(data)
                    os.replace(tmp_dest, dest)
                    downloaded += 1
                except Exception as exc:
                    if os.path.exists(tmp_dest):
                        try:
                            os.remove(tmp_dest)
                        except OSError:
                            pass
                    errors.append(f"{item['family']}/{fname}: {exc}")
                    continue
            recs = extract_font_metadata(
                dest,
                source_type="google-fonts",
                source_url=url,
                license_name=item["license"],
            )
            indexed += upsert_font_records(recs, db_path=db_path)

    return {
        "ok": True,
        "downloaded": downloaded,
        "indexed_faces": indexed,
        "errors": errors,
    }


def query_fonts(
    q: str = "",
    category: str = "",
    style: str = "",
    weight: Optional[int] = None,
    limit: int = 80,
    db_path: str = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    ensure_font_registry_schema(db_path)
    clauses = ["1=1"]
    params: List[Any] = []
    if q:
        clauses.append("(LOWER(family) LIKE ? OR LOWER(subfamily) LIKE ?)")
        pat = f"%{q.strip().lower()}%"
        params.extend([pat, pat])
    if category:
        clauses.append("category = ?")
        params.append(category.strip().lower())
    if style:
        clauses.append("style = ?")
        params.append(style.strip().lower())
    if weight is not None:
        clauses.append("ABS(weight - ?) <= 150")
        params.append(int(weight))

    sql = f"""
        SELECT face_id, family, subfamily, postscript_name, file_path, ttc_index,
               sha256, weight, style, width_class, italic_angle, is_serif,
               category, file_format, source_type, license, is_embeddable
        FROM font_faces
        WHERE {' AND '.join(clauses)}
        ORDER BY CASE source_type WHEN 'google-fonts' THEN 0 WHEN 'uploaded' THEN 1 WHEN 'project' THEN 2 ELSE 3 END,
                 family ASC, weight ASC, style DESC
        LIMIT ?
    """
    params.append(int(limit))
    with _get_conn(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def resolve_font_face(
    family: str = "",
    is_serif: Optional[bool] = None,
    italic: bool = False,
    weight: int = 400,
    db_path: str = DEFAULT_DB_PATH,
) -> Optional[Dict[str, Any]]:
    """Resolve the best matching individual font face from the central SQLite registry."""
    ensure_font_registry_schema(db_path)
    want_style = "italic" if italic else "normal"
    with _get_conn(db_path) as conn:
        if family:
            rows = conn.execute(
                """
                SELECT * FROM font_faces
                WHERE LOWER(family) = ?
                ORDER BY (style = ?) DESC, ABS(weight - ?) ASC,
                         CASE source_type WHEN 'google-fonts' THEN 0 WHEN 'uploaded' THEN 1 ELSE 2 END
                LIMIT 1
                """,
                (family.strip().lower(), want_style, int(weight)),
            ).fetchall()
            if rows and os.path.isfile(rows[0]["file_path"]):
                return dict(rows[0])

        serif_clause = "" if is_serif is None else f"AND is_serif = {1 if is_serif else 0}"
        rows = conn.execute(
            f"""
            SELECT * FROM font_faces
            WHERE style = ? {serif_clause}
            ORDER BY CASE source_type WHEN 'google-fonts' THEN 0 WHEN 'uploaded' THEN 1 ELSE 2 END,
                     ABS(weight - ?) ASC
            LIMIT 1
            """,
            (want_style, int(weight)),
        ).fetchall()
        if rows and os.path.isfile(rows[0]["file_path"]):
            return dict(rows[0])
    return None


def get_font_by_face_id(face_id: str, db_path: str = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    ensure_font_registry_schema(db_path)
    with _get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM font_faces WHERE face_id = ?", (face_id,)).fetchone()
    return dict(row) if row else None


def get_registry_status(db_path: str = DEFAULT_DB_PATH) -> Dict[str, Any]:
    ensure_font_registry_schema(db_path)
    with _get_conn(db_path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM font_faces").fetchone()[0]
        families = conn.execute("SELECT COUNT(DISTINCT family) FROM font_faces").fetchone()[0]
        italic_cnt = conn.execute("SELECT COUNT(*) FROM font_faces WHERE style='italic'").fetchone()[0]
        serif_italic_cnt = conn.execute("SELECT COUNT(*) FROM font_faces WHERE style='italic' AND is_serif=1").fetchone()[0]
        by_src = {r[0]: r[1] for r in conn.execute("SELECT source_type, COUNT(*) FROM font_faces GROUP BY source_type")}
    return {
        "total_faces": total,
        "total_families": families,
        "italic_faces": italic_cnt,
        "serif_italic_faces": serif_italic_cnt,
        "by_source": by_src,
    }
