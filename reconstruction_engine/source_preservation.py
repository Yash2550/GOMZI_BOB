"""
GOMZI BOB PRO V21.0 — Immutable Original Asset Preservation Engine.

Ensures uploaded source files (CDR, SVG, PDF, AI, EPS, raster) are never
overwritten during import, editing, export, or reopen (Prompt Section 15).
"""

from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(path: str | os.PathLike[str], chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True)
class PreservedAssetRecord:
    asset_id: str
    original_filename: str
    stored_path: str
    sha256: str
    size_bytes: int


def preserve_original_bytes(
    data: bytes,
    original_filename: str,
    storage_root: str | os.PathLike[str],
    asset_id: Optional[str] = None,
) -> PreservedAssetRecord:
    """
    Persist immutable original bytes under `<storage_root>/<sha256>/<safe_ext>`.

    If the identical checksum already exists, verifies its integrity and reuses
    it without overwriting.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("data must be bytes or bytearray")
    raw = bytes(data)
    digest = compute_bytes_sha256(raw)
    aid = asset_id or f"orig_{digest[:16]}"
    safe_name = os.path.basename(original_filename or "asset.bin")
    _, ext = os.path.splitext(safe_name)
    safe_ext = ext.lower() if ext and len(ext) <= 12 and ext[1:].isalnum() else ".bin"

    root = Path(storage_root)
    target_dir = root / digest
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"original{safe_ext}"

    if target_path.exists():
        existing_hash = compute_file_sha256(target_path)
        if existing_hash != digest:
            raise ValueError(
                f"Stored original integrity mismatch for {aid}: expected {digest}, got {existing_hash}"
            )
    else:
        tmp_path = target_dir / f"original{safe_ext}.tmp"
        with open(tmp_path, "wb") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_path)

    return PreservedAssetRecord(
        asset_id=aid,
        original_filename=safe_name,
        stored_path=str(target_path),
        sha256=digest,
        size_bytes=len(raw),
    )


def create_working_copy(
    record: PreservedAssetRecord,
    working_dir: str | os.PathLike[str],
) -> str:
    """Create a mutable working copy while verifying the original stays intact."""
    if not verify_original_integrity(record):
        raise ValueError(f"Original asset failed SHA-256 verification: {record.asset_id}")
    wdir = Path(working_dir)
    wdir.mkdir(parents=True, exist_ok=True)
    _, ext = os.path.splitext(record.stored_path)
    dst = wdir / f"{record.asset_id}_working{ext}"
    shutil.copy2(record.stored_path, dst)
    return str(dst)


def verify_original_integrity(record: PreservedAssetRecord) -> bool:
    """Return True iff the stored original exists and matches its recorded SHA-256."""
    path = Path(record.stored_path)
    if not path.is_file():
        return False
    return compute_file_sha256(path) == record.sha256
