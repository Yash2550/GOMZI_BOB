"""Benchmark and verify SVG Asset Optimization on all unique real .cdr files in workspace."""

import hashlib
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reconstruction_engine import import_cdr_hybrid


def main() -> int:
    seen_sha = {}
    for p in sorted(ROOT.rglob("*.cdr")):
        if p.stat().st_size < 1_000_000:
            continue
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()[:16]
        if sha not in seen_sha:
            seen_sha[sha] = (p, raw)

    print(f"Found {len(seen_sha)} unique non-trivial .cdr files to test:")
    passed = 0
    for sha, (path, raw) in seen_sha.items():
        t0 = time.perf_counter()
        res = import_cdr_hybrid(raw, filename=path.name, mode="vector")
        dt = time.perf_counter() - t0
        st = res.get("stats") or {}
        orig_svg = st.get("original_svg_bytes", 0)
        opt_svg = st.get("optimized_svg_bytes", 0)
        ext_cnt = st.get("extracted_assets", 0)
        dedup_cnt = st.get("deduplicated_assets", 0)
        ok = bool(res.get("success")) and res.get("converter_used") == "inkscape_libcdr"
        if ok:
            passed += 1
        print(
            f"  [{'PASS' if ok else 'FAIL'}] {path.name} ({len(raw)/1024/1024:.2f} MB CDR) | "
            f"Raw SVG: {orig_svg/1024/1024:.2f} MB -> Opt SVG: {opt_svg/1024/1024:.2f} MB | "
            f"Assets: {ext_cnt} (dedup={dedup_cnt}) | "
            f"Vectors={st.get('vector_objects', 0)} Text={st.get('text_objects', 0)} Img={st.get('image_objects', 0)} | "
            f"{dt:.2f}s"
        )
        assert ok, f"Failed on {path}: {res.get('error')}"

    print(f"\nSUMMARY: {passed}/{len(seen_sha)} unique real CDR files converted & optimized cleanly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
