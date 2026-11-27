"""
GOMZI BOB — Windows CorelDRAW Installation & COM Connectivity Diagnostic Tool.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from coreldraw_bridge.bridge_server import discover_coreldraw_progids, probe_coreldraw_com


def main() -> None:
    progids = discover_coreldraw_progids()
    probe = probe_coreldraw_com()
    print(json.dumps({"discovered_progids": progids, "com_probe": probe}, indent=2))
    if not probe.get("coreldraw_installed"):
        sys.exit(2)


if __name__ == "__main__":
    main()
