"""
CLI Utility for GOMZI BOB PRO Font Library Management.

Commands:
  python tools/font_manager.py scan
  python tools/font_manager.py sync --source google-fonts [--max 25]
  python tools/font_manager.py index
  python tools/font_manager.py verify
  python tools/font_manager.py status
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.font_registry_service import (
    DEFAULT_DB_PATH,
    _get_conn,
    get_registry_status,
    scan_and_index_fonts,
    sync_priority_google_fonts,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="GOMZI BOB PRO Font Manager")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("scan", help="Scan system, user, project, and managed font directories")
    sub.add_parser("index", help="Re-index all discovered font files")
    sub.add_parser("status", help="Show indexed font registry statistics")
    sub.add_parser("verify", help="Verify all indexed font files exist on disk")

    p_sync = sub.add_parser("sync", help="Sync open-source fonts from Google Fonts")
    p_sync.add_argument("--source", default="google-fonts", choices=["google-fonts"])
    p_sync.add_argument("--max", type=int, default=25)

    args = parser.parse_args()
    if args.cmd in ("scan", "index"):
        res = scan_and_index_fonts()
        print(json.dumps(res, indent=2))
    elif args.cmd == "sync":
        res = sync_priority_google_fonts(max_families=args.max)
        print(json.dumps(res, indent=2))
    elif args.cmd == "status":
        print(json.dumps(get_registry_status(), indent=2))
    elif args.cmd == "verify":
        missing = 0
        total = 0
        with _get_conn(DEFAULT_DB_PATH) as conn:
            for row in conn.execute("SELECT face_id, family, file_path FROM font_faces"):
                total += 1
                if not os.path.isfile(row["file_path"]):
                    missing += 1
        print(json.dumps({"total_faces": total, "missing_files": missing, "ok": missing == 0}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
