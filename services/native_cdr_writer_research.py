"""
Experimental Native CDR Writer Research & Feasibility Module.
==============================================================
Investigates CorelDRAW container structure (ZIP-based modern CDR vs RIFF-based legacy CDR)
without requiring CorelDRAW desktop installation.

Current verified status:
- libcdr / Inkscape / librevenge provide READ-ONLY CDR parsing.
- No maintained open-source Python or C++ library exists for full CorelDRAW-compatible
  binary .cdr writing with proprietary effects, PowerClips, and color profiles.
- Therefore, native .cdr writing without CorelDRAW remains disabled/experimental,
  and GOMZI BOB PRO never renames SVG/PDF/JSON to .cdr.
"""
from __future__ import annotations

import zipfile
import io
from typing import Any, Dict


def inspect_cdr_container_structure(file_bytes: bytes) -> Dict[str, Any]:
    """Inspects low-level container structure of a .cdr file for R&D diagnostics."""
    head = file_bytes[:16]
    if head[:2] == b"PK":
        entries = []
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as z:
                entries = z.namelist()[:40]
        except Exception as exc:
            return {"container": "zip_corrupt", "error": str(exc)}
        return {
            "container": "zip_modern_cdr",
            "entry_count": len(entries),
            "sample_entries": entries[:15],
            "native_writer_supported": False,
            "reason": "Modern CorelDRAW X4+ ZIP container uses undocumented binary datastreams (content/riffData.cdr).",
        }
    if head[:4] == b"RIFF":
        return {
            "container": "riff_legacy_cdr",
            "fourcc": head[8:12].decode("ascii", errors="replace"),
            "native_writer_supported": False,
            "reason": "Legacy RIFF CDR requires proprietary chunk/loda/stlt serialization; read-only via libcdr.",
        }
    return {
        "container": "unknown",
        "native_writer_supported": False,
        "reason": "Unrecognized binary header.",
    }


def get_native_cdr_writer_status() -> Dict[str, Any]:
    return {
        "experimental_module": "services.native_cdr_writer_research",
        "native_cdr_write_without_coreldraw": False,
        "libcdr_capability": "read_only",
        "recommended_interchange_formats": ["svg_editable", "svg_outlined", "pdf_print", "coreldraw_zip"],
        "policy": "Never rename SVG/PDF/ZIP to .cdr; use Editable SVG or Vector PDF for CorelDRAW import.",
    }
