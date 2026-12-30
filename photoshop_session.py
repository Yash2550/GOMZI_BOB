"""Windows-only Photoshop COM adapter for one local, trusted Studio workstation."""
import base64
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote

SCRIPT = Path(__file__).with_name("photoshop_session.jsx")
# No paths, JSX fragments or shell commands supplied by the HTTP caller.
RUN = r"""
$ErrorActionPreference = 'Stop'
$scriptText = [Console]::In.ReadToEnd()
$editor = New-Object -ComObject Photoshop.Application
$result = $editor.DoJavaScript($scriptText)
[Console]::Out.Write($result)
"""


class EditorError(Exception):
    pass


def accept_command(body):
    if not isinstance(body, dict):
        return False
    action = body.get("action")
    if action == "start":
        return set(body) == {"action"}
    if type(body.get("key")) is not str or len(body["key"]) != 32:
        return False
    if action in ("refresh", "undo", "save"):
        return set(body) == {"action", "key"}
    if set(body) != {"action", "key", "layer", "value"} or type(body["layer"]) is not int:
        return False
    if not 0 < body["layer"] <= 2147483647:
        return False
    val = body["value"]
    if action == "visible":
        return type(val) is bool
    if action == "opacity":
        return type(val) is int and 0 <= val <= 100
    if action == "text":
        return isinstance(val, str) and 0 < len(val) <= 4096 and bool(val.strip()) and "\x00" not in val
    return False


def pick_copy():
    from photoshop_bridge import valid_document
    proc = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--pick"],
                          capture_output=True, timeout=180, check=True)
    if not proc.stdout.strip():
        return None
    source = Path(proc.stdout.decode("utf-8")).resolve(strict=True)
    if not valid_document(source):
        raise EditorError("Select a valid local PSD or PSB.")
    return copy_for_studio(source)


def copy_for_studio(source):
    if shutil.disk_usage(source.parent).free < source.stat().st_size + 64 * 1024**2:
        raise EditorError("Free up disk space for a separate working copy.")
    path = source.with_name("GOMZI-" + secrets.token_hex(8) + source.suffix.lower())
    with source.open("rb") as src, path.open("xb") as out:
        try:
            shutil.copyfileobj(src, out, length=4 * 1024**2)
            if out.tell() != source.stat().st_size:
                raise EditorError("The source changed while copying. Try again.")
        except Exception:
            out.close()
            path.unlink(missing_ok=True)
            raise
    return path


def parse_result(raw):
    errors = {"CLOSED": "The working copy is no longer open. Reopen it or start a new copy.",
              "UNSAVED": "Photoshop could not save the copy.",
              "LOCKED": "Layer unavailable or locked. Refresh the layer list."}
    if raw in errors:
        raise EditorError(errors[raw])
    header, *rows = raw.splitlines()
    doc, width, height, saved = map(int, header.split("|"))
    layers = []
    for row in rows:
        lid, depth, visible, opacity, kind, locked, name, text = row.split("|")
        layers.append(dict(id=int(lid), depth=int(depth), visible=visible == "1",
                           opacity=int(opacity), kind=kind, locked=locked == "1",
                           name=unquote(name), text=unquote(text)))
    return dict(document=doc, width=width, height=height, saved=bool(saved), layers=layers)


def run_editor(path, document, body):
    params = {k: body[k] for k in ("action", "layer", "value") if k in body}
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    with tempfile.TemporaryDirectory(prefix="gomzi-ps-") as folder:
        png = Path(folder) / "preview.png"
        params.update(uri=path.as_uri(), document=document, preview=png.as_uri())
        source = SCRIPT.read_text(encoding="ascii").replace(
            "})(GOMZI_REQUEST);", "})(" + json.dumps(params, ensure_ascii=True) + ");")
        result = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", RUN],
                                input=source.encode("ascii"), timeout=480, capture_output=True,
                                check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        state = parse_result(result.stdout.decode("ascii").strip())
        if not png.is_file() or png.stat().st_size > 16 * 1024**2:
            raise EditorError("No preview available. Check the working copy in Photoshop.")
        state["preview"] = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode("ascii")
        state["name"] = path.name
        return state


if __name__ == "__main__" and sys.argv[1:] == ["--pick"]:
    from tkinter import Tk, filedialog
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    selected = filedialog.askopenfilename(parent=root,
        title="Studio will make a separate editable copy beside this file",
        filetypes=[("Photoshop documents", "*.psd *.psb")])
    root.destroy()
    sys.stdout.buffer.write(selected.encode("utf-8"))
