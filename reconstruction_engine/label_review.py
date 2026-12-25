"""Optional local second reading of high-risk lines. Never modifies primary text."""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path


def reasons(block, alternative=""):
    text = str(block.get("text") or "")
    flags = []
    if re.search(r"\d|[%₹°]|(?:\b(?:g|mg|ml|kcal|mcg)\b)", text, re.I) or block.get("tableRole"):
        flags.append("Check value, decimal and unit")
    if re.search(r"(?:[a-z][A-Z][a-z]|[a-zA-Z]{17,}|\w[,;][a-zA-Z])", text):
        flags.append("Check spacing")
    if block.get("needs_review") or float(block.get("conf") or 0) < 0.75:
        flags.append("Uncertain reading")
    if re.search(r"warn|caution|ingredi|allerg|serving|fssai|dosage|manufactur", text, re.I):
        flags.append("Verify against approved copy")
    if alternative and alternative != text:
        if re.sub(r"\s", "", text) == re.sub(r"\s", "", alternative):
            flags.append("Spacing differs")
        elif re.findall(r"\d+(?:[.,]\d+)?", text) != re.findall(r"\d+(?:[.,]\d+)?", alternative):
            flags.append("Readers disagree on a number")
        else:
            flags.append("Readers disagree")
    return flags


def annotate(image, blocks, advanced=False):
    import cv2
    exe = shutil.which("tesseract")
    if not exe and os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
        if candidate.is_file():
            exe = str(candidate)
    h, w = image.shape[:2]
    deadline = time.monotonic() + (15 if advanced else 8)
    queue = []
    for b in blocks:
        b["review_reasons"] = reasons(b)
        if b["review_reasons"] or advanced:
            # Prioritize compact numeric cells and broken word boundaries.
            compact = len(b["text"]) <= 12 and bool(re.search(r"\d", b["text"]))
            queue.append((0 if compact else 1 if "Check spacing" in b["review_reasons"] else 2, b))
    reads = 0
    if exe:
        for _, b in sorted(queue, key=lambda pair: pair[0])[:64 if advanced else 32]:
            if time.monotonic() >= deadline:
                break
            if abs(float(b.get("angle") or 0)) > 2 or not b["text"].isascii():
                continue
            x, y, bw, bh = (int(b[k]) for k in ("left", "top", "width", "height"))
            if x < 0 or y < 0 or bw < 4 or bh < 4 or bw > 2048 or bh > 300 or x+bw > w or y+bh > h:
                continue
            crop = cv2.cvtColor(image[y:y+bh, x:x+bw], cv2.COLOR_BGR2GRAY)
            if cv2.mean(crop)[0] < 128:
                crop = 255 - crop
            factor = min(4, 2048 / bw, 600 / bh)
            crop = cv2.resize(crop, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
            crop = cv2.copyMakeBorder(crop, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
            ok, buf = cv2.imencode(".png", crop)
            if not ok:
                continue
            try:
                result = subprocess.run(
                    [exe, "stdin", "stdout", "-l", "eng", "--psm", "6" if "\n" in b["text"] else "7"],
                    input=buf.tobytes(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    timeout=max(0.05, min(1.75, deadline-time.monotonic())),
                    env={**os.environ, "OMP_THREAD_LIMIT": "1"}, check=True)
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                break
            alt = result.stdout.decode("utf-8", "replace").strip()[:1000]
            if alt:
                b["second_reading"] = alt
                b["review_reasons"] = reasons(b, alt)
                reads += 1
    for b in blocks:
        if b["review_reasons"]:
            b["needs_review"] = True
    return reads
