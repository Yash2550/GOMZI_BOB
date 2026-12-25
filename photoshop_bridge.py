"""Optional interactive bridge for a private Windows Studio on the same PC."""
import os
from pathlib import Path
import subprocess
import sys
import time
from threading import Lock
from urllib.parse import urlsplit


def installed_editor():
    if sys.platform != "win32" or os.getenv("GOMZI_PHOTOSHOP_DESKTOP") != "1":
        return None
    root = os.getenv("ProgramW6432") or os.getenv("ProgramFiles")
    if not root:
        return None
    adobe = Path(root) / "Adobe"
    for exe in sorted(adobe.glob("Adobe Photoshop */Photoshop.exe"), reverse=True):
        if exe.is_file() and exe.resolve().is_relative_to(adobe.resolve()):
            return exe
    return None


def valid_document(path):
    # Inspect only the signature and version, even for multi-gigabyte PSBs.
    version = {".psd": 1, ".psb": 2}.get(path.suffix.lower())
    if version is None or not path.is_file():
        return False
    with path.open("rb") as stream:
        return stream.read(6) == b"8BPS" + version.to_bytes(2, "big")


def choose_on_desktop():
    from tkinter import Tk, filedialog, messagebox
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        exe = installed_editor()
        if not exe:
            return
        selected = filedialog.askopenfilename(
            parent=root, title="GOMZI Studio — choose a trusted file to open in Photoshop",
            filetypes=[("Photoshop documents", "*.psd *.psb")])
        if not selected:
            return
        path = Path(selected).resolve(strict=True)
        if not valid_document(path):
            messagebox.showerror("Photoshop", "Choose a valid PSD or PSB file.", parent=root)
            return
        subprocess.Popen([str(exe), str(path)], cwd=str(exe.parent), shell=False)
    except OSError:
        messagebox.showerror("Photoshop", "Could not open the local file. Check access and installation.", parent=root)
    finally:
        root.destroy()


if __name__ == "__main__":
    if sys.argv[1:] == ["--choose"]:
        choose_on_desktop()
    sys.exit(0)


from flask import Blueprint, jsonify, request
from flask_login import current_user

photoshop_bp = Blueprint("photoshop", __name__, url_prefix="/api/photoshop")
_lock = Lock()
_picker = None
_last_launch = float("-inf")


def _allowed():
    # Keep app-wide session and CSRF checks. Never expose a hosted desktop.
    return (
        current_user.is_authenticated and current_user.status == "active"
        and current_user.is_admin_workspace_user
        and request.remote_addr in ("127.0.0.1", "::1")
        and urlsplit(request.host_url).hostname in ("127.0.0.1", "::1", "localhost")
        and not any(key in request.headers for key in
                    ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Real-IP"))
    )


@photoshop_bp.get("/status")
def status():
    available = _allowed() and bool(installed_editor())
    if available:
        try:
            import tkinter  # noqa: F401
        except ImportError:
            available = False
    return jsonify(available=available), 200, {"Cache-Control": "no-store"}


@photoshop_bp.post("/open")
def open_document():
    global _picker, _last_launch
    if not _allowed() or request.headers.get("Origin") != request.host_url.rstrip("/"):
        return jsonify(error="Desktop access is local only."), 403
    if request.args or request.get_json(silent=True) != {}:
        return jsonify(error="Use the Windows file picker."), 400
    if not installed_editor():
        return jsonify(error="Photoshop desktop is unavailable."), 409
    with _lock:
        if (_picker and _picker.poll() is None) or time.monotonic() - _last_launch < 2:
            return jsonify(error="Check the Windows file picker."), 409
        try:
            # The native dialog runs in the desktop user's own process. No web paths,
            # file content, scripts or command arguments reach Photoshop from HTTP.
            _picker = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), "--choose"],
                                       shell=False)
        except OSError:
            return jsonify(error="Could not start the Windows picker."), 503
        _last_launch = time.monotonic()
    return jsonify(picker_requested=True), 202
