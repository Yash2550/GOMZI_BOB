"""Verify launch uses a coherent set of Studio assets (Windows CRLF supported)."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
REQUIRED_BACKEND = {"app.py", "services/photo_document_preview.py", "services/photo_editable_document.py"}


def verify_release(root=ROOT):
    root = Path(root)
    try:
        release = json.loads((root / "static/studio-release.json").read_text(encoding="utf-8"))
        manifest = release.get("asset_sha256", {})
        backend = release.get("backend_sha256", {})
        bad = []
        for name, expected in {**manifest, **backend}.items():
            path = (root / name).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file() or hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected:
                bad.append(name)
        if not manifest or not REQUIRED_BACKEND.issubset(backend):
            bad.append("release manifest missing frontend or backend entries")
        return {"release": release["release"], "ready": not bad, "bad": bad,
                "assets": len(manifest), "backend": len(backend)}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"release": "unknown", "ready": False, "bad": ["invalid or missing release manifest"],
                "assets": 0, "backend": 0}


def main():
    result = verify_release()
    print(f"Studio {result['release']} from {ROOT}")
    if not result["ready"]:
        print("Studio asset mismatch: " + ", ".join(result["bad"]))
        return 1
    print(f"Verified {result['assets']} Studio assets and {result['backend']} backend files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
