"""Verify launch uses a coherent set of Studio assets (Windows CRLF supported)."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
release = json.loads((ROOT / "static/studio-release.json").read_text(encoding="utf-8"))
manifest = release.get("asset_sha256", {})
backend = release.get("backend_sha256", {})
required_backend = {"app.py", "services/photo_document_preview.py", "services/photo_editable_document.py"}
bad = []
for name, expected in {**manifest, **backend}.items():
    path = ROOT / name
    if not path.is_file() or hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected:
        bad.append(name)
print(f"Studio {release['release']} from {ROOT}")
if bad or not manifest or not required_backend.issubset(backend):
    print("Studio asset mismatch: " + ", ".join(bad or ["release manifest missing frontend or backend entries"]))
    sys.exit(1)
print(f"Verified {len(manifest)} Studio assets and {len(backend)} backend files")
