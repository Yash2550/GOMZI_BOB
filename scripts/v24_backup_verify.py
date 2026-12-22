"""WAL-safe SQLite backup + integrity + row-count verification for V24.0."""
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone

SRC = os.path.join("instance", "app.db")
DST_DIR = os.path.join("backups", "v24_pre_upgrade")
os.makedirs(DST_DIR, exist_ok=True)
STAMP = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
DST = os.path.join(DST_DIR, f"app_backup_{STAMP}.db")

src = sqlite3.connect(SRC)
dst = sqlite3.connect(DST)
try:
    src.backup(dst)
    integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
    tables = [
        r[0]
        for r in dst.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    ]
    counts = {
        t: dst.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables
    }
finally:
    dst.close()
    src.close()

h = hashlib.sha256()
with open(DST, "rb") as fh:
    for chunk in iter(lambda: fh.read(1024 * 1024), b""):
        h.update(chunk)

print(
    json.dumps(
        {
            "backup_path": DST,
            "size_bytes": os.path.getsize(DST),
            "sha256": h.hexdigest(),
            "integrity_check": integrity,
            "table_count": len(tables),
            "row_counts": counts,
        },
        indent=2,
    )
)
