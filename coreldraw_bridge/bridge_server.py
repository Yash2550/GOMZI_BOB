"""
Optional Windows CorelDRAW Desktop Companion Bridge for GOMZI BOB.

Runs locally on Windows alongside a licensed CorelDRAW desktop installation
and communicates with GOMZI BOB over authenticated localhost HTTP.
Never fakes .cdr files: if CorelDRAW COM automation is unavailable, endpoints
honestly return HTTP 503 with clear diagnostics.
"""
from __future__ import annotations

import argparse
import base64
import hmac
import json
import os
import secrets
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("CORELDRAW_BRIDGE_PORT", "58112"))
MAX_PAYLOAD_BYTES = 40 * 1024 * 1024  # 40 MB


def _allowed_origins() -> set[str]:
    raw = os.environ.get(
        "CORELDRAW_BRIDGE_ALLOWED_ORIGINS",
        "http://127.0.0.1:5000,http://localhost:5000",
    )
    return {o.strip().rstrip("/") for o in raw.split(",") if o.strip()}


def discover_coreldraw_progids() -> list[str]:
    """Discovers registered CorelDRAW.Application* ProgIDs in HKCR (version-specific & generic)."""
    if os.name != "nt":
        return []
    import winreg
    found: list[str] = []
    i = 0
    while True:
        try:
            sk = winreg.EnumKey(winreg.HKEY_CLASSES_ROOT, i)
            if sk.lower().startswith("coreldraw.application"):
                found.append(sk)
            i += 1
        except OSError:
            break
    # Prefer highest versioned ProgID first, then generic CorelDRAW.Application
    found.sort(key=lambda s: (0 if "." in s.replace("CorelDRAW.Application", "") else 1, s), reverse=False)
    return found


def probe_coreldraw_com() -> Dict[str, Any]:
    """
    Probes Windows COM for an installed CorelDRAW desktop instance.
    Tries discovered version-specific ProgIDs as well as CorelDRAW.Application.
    Returns honest capability metadata without throwing.
    """
    if os.name != "nt":
        return {
            "os": os.name,
            "pywin32": False,
            "coreldraw_installed": False,
            "coreldraw_version": None,
            "prog_id": None,
            "message": "CorelDRAW COM automation is only supported on Windows.",
        }
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except Exception as exc:
        return {
            "os": os.name,
            "pywin32": False,
            "coreldraw_installed": False,
            "coreldraw_version": None,
            "prog_id": None,
            "message": f"pywin32 is not available: {exc}",
        }

    candidates = discover_coreldraw_progids() or ["CorelDRAW.Application"]
    pythoncom.CoInitialize()
    last_err = ""
    try:
        for pid in candidates:
            try:
                try:
                    app = win32com.client.GetActiveObject(pid)
                except Exception:
                    app = win32com.client.Dispatch(pid)
                version = None
                try:
                    version = str(getattr(app, "VersionMajor", "")) or str(getattr(app, "Version", ""))
                except Exception:
                    version = "Detected"
                return {
                    "os": os.name,
                    "pywin32": True,
                    "coreldraw_installed": True,
                    "coreldraw_version": version,
                    "prog_id": pid,
                    "message": f"CorelDRAW COM ready via {pid} (version {version}).",
                }
            except Exception as exc:
                last_err = str(exc)
        return {
            "os": os.name,
            "pywin32": True,
            "coreldraw_installed": False,
            "coreldraw_version": None,
            "prog_id": None,
            "message": f"CorelDRAW desktop application is not installed or registered for COM: {last_err}",
        }
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _safe_stem(name: str) -> str:
    cleaned = "".join(c if (c.isalnum() or c in ("_", "-")) else "_" for c in (name or "GOMZI_Label"))
    return cleaned.strip("_") or "GOMZI_Label"


def _com_open_or_export(
    svg_text: Optional[str],
    pdf_b64: Optional[str],
    filename: str,
    save_cdr: bool = False,
    open_visible: bool = True,
) -> Tuple[int, Dict[str, Any]]:
    """
    Imports SVG or Vector PDF into CorelDRAW via Windows COM.
    If save_cdr=True, saves native .cdr and returns base64 bytes.
    """
    probe = probe_coreldraw_com()
    if not probe["coreldraw_installed"]:
        return 503, {"success": False, "error": probe["message"], **probe}

    import pythoncom  # type: ignore
    import win32com.client  # type: ignore

    stem = _safe_stem(filename.rsplit(".", 1)[0])
    pythoncom.CoInitialize()
    try:
        app = win32com.client.Dispatch("CorelDRAW.Application")
        if open_visible:
            app.Visible = True

        work_dir = tempfile.mkdtemp(prefix="gomzi_cdr_")
        src_path = ""
        if svg_text:
            src_path = os.path.join(work_dir, f"{stem}.svg")
            with open(src_path, "w", encoding="utf-8") as f:
                f.write(svg_text)
        elif pdf_b64:
            src_path = os.path.join(work_dir, f"{stem}.pdf")
            with open(src_path, "wb") as f:
                f.write(base64.b64decode(pdf_b64))
        else:
            return 400, {"success": False, "error": "No svg_text or pdf_b64 payload provided."}

        doc = app.CreateDocument()
        doc.ActiveLayer.Import(src_path)

        result: Dict[str, Any] = {
            "success": True,
            "coreldraw_version": probe.get("coreldraw_version"),
            "opened_path": src_path,
        }
        if save_cdr:
            cdr_path = os.path.join(work_dir, f"{stem}.cdr")
            doc.SaveAs(cdr_path)
            with open(cdr_path, "rb") as f:
                result["cdr_b64"] = base64.b64encode(f.read()).decode("ascii")
            result["filename"] = f"{stem}.cdr"
            if not open_visible:
                doc.Close()
        return 200, result
    except Exception as exc:
        return 500, {"success": False, "error": f"CorelDRAW COM operation failed: {exc}"}
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _com_import_cdr(cdr_b64: str, filename: str) -> Tuple[int, Dict[str, Any]]:
    """Opens a binary .cdr file in CorelDRAW COM and exports editable SVG + Vector PDF."""
    probe = probe_coreldraw_com()
    if not probe["coreldraw_installed"]:
        return 503, {"success": False, "error": probe["message"], **probe}

    import pythoncom  # type: ignore
    import win32com.client  # type: ignore

    stem = _safe_stem(filename.rsplit(".", 1)[0])
    pythoncom.CoInitialize()
    try:
        app = win32com.client.Dispatch("CorelDRAW.Application")
        with tempfile.TemporaryDirectory(prefix="gomzi_cdr_in_") as tmpdir:
            cdr_path = os.path.join(tmpdir, f"{stem}.cdr")
            svg_path = os.path.join(tmpdir, f"{stem}.svg")
            pdf_path = os.path.join(tmpdir, f"{stem}.pdf")
            with open(cdr_path, "wb") as f:
                f.write(base64.b64decode(cdr_b64))

            doc = app.OpenDocument(cdr_path)
            # cdrSVG = 1363, cdrPDF = 1318 (CorelDRAW COM filter IDs)
            doc.ExportEx(svg_path, 1363).Finish()
            doc.PublishToPDF(pdf_path)
            doc.Close()

            svg_text = ""
            if os.path.isfile(svg_path):
                with open(svg_path, "r", encoding="utf-8", errors="replace") as f:
                    svg_text = f.read()
            pdf_b64_out = ""
            if os.path.isfile(pdf_path):
                with open(pdf_path, "rb") as f:
                    pdf_b64_out = base64.b64encode(f.read()).decode("ascii")

            return 200, {
                "success": True,
                "coreldraw_version": probe.get("coreldraw_version"),
                "svg_text": svg_text,
                "pdf_b64": pdf_b64_out,
            }
    except Exception as exc:
        return 500, {"success": False, "error": f"CorelDRAW CDR import failed: {exc}"}
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _vgcore_walk_shape(shape, page_name: str, layer_name: str, depth: int = 0) -> Dict[str, Any]:
    """Recursively extracts VGCore Shape, Group & PowerClip hierarchy."""
    stype = int(getattr(shape, "Type", 0))
    # VGCore cdrShapeType: 6=Text, 7=Group, 1=Rectangle, 2=Ellipse, 3=Curve, 5=Bitmap
    type_map = {1: "rectangle", 2: "ellipse", 3: "curve", 4: "polygon", 5: "bitmap", 6: "text", 7: "group"}
    item: Dict[str, Any] = {
        "native_id": str(getattr(shape, "StaticID", "")),
        "name": str(getattr(shape, "Name", "") or type_map.get(stype, "shape")),
        "type": type_map.get(stype, f"vgcore_{stype}"),
        "page": page_name,
        "layer": layer_name,
        "depth": depth,
        "visible": bool(getattr(shape, "Visible", True)),
        "locked": bool(getattr(shape, "Locked", False)),
        "bbox": {
            "x": round(float(getattr(shape, "LeftX", 0.0)), 3),
            "y": round(float(getattr(shape, "BottomY", 0.0)), 3),
            "width": round(float(getattr(shape, "SizeWidth", 0.0)), 3),
            "height": round(float(getattr(shape, "SizeHeight", 0.0)), 3),
        },
        "is_powerclip": False,
        "children": [],
    }
    if stype == 6:
        try:
            item["text"] = str(shape.Text.Story.Text)
        except Exception:
            pass
    if stype == 7:
        try:
            for child in shape.Shapes:
                item["children"].append(_vgcore_walk_shape(child, page_name, layer_name, depth + 1))
        except Exception:
            pass
    try:
        pc = shape.PowerClip
        if pc is not None:
            item["is_powerclip"] = True
            for pc_child in pc.Shapes:
                item["children"].append(_vgcore_walk_shape(pc_child, page_name, f"{layer_name} (PowerClip)", depth + 1))
    except Exception:
        pass
    return item


def _com_inventory_cdr(cdr_b64: str, filename: str) -> Tuple[int, Dict[str, Any]]:
    """Opens .cdr in CorelDRAW VGCore COM and extracts complete Pages -> Layers -> Shapes/PowerClip inventory."""
    probe = probe_coreldraw_com()
    if not probe["coreldraw_installed"]:
        return 503, {"success": False, "error": probe["message"], **probe}
    import pythoncom  # type: ignore
    import win32com.client  # type: ignore

    stem = _safe_stem(filename.rsplit(".", 1)[0])
    pythoncom.CoInitialize()
    try:
        app = win32com.client.Dispatch("CorelDRAW.Application")
        with tempfile.TemporaryDirectory(prefix="gomzi_vg_inv_") as tmpdir:
            cdr_path = os.path.join(tmpdir, f"{stem}.cdr")
            ref_png = os.path.join(tmpdir, f"{stem}_ref.png")
            with open(cdr_path, "wb") as f:
                f.write(base64.b64decode(cdr_b64))
            doc = app.OpenDocument(cdr_path)
            pages = []
            for p_idx, page in enumerate(doc.Pages, 1):
                pname = str(getattr(page, "Name", f"Page {p_idx}"))
                layers = []
                for layer in page.Layers:
                    lname = str(getattr(layer, "Name", "Layer"))
                    objs = [_vgcore_walk_shape(sh, pname, lname) for sh in layer.Shapes]
                    layers.append({"name": lname, "visible": bool(layer.Visible), "editable": bool(layer.Editable), "objects": objs})
                pages.append({"name": pname, "width": float(page.SizeWidth), "height": float(page.SizeHeight), "layers": layers})
            # Render trusted reference PNG
            doc.ExportBitmap(ref_png, 802, 0, 4, 0, 0, 150, 150).Finish()
            ref_b64 = ""
            if os.path.isfile(ref_png):
                with open(ref_png, "rb") as rf:
                    ref_b64 = base64.b64encode(rf.read()).decode("ascii")
            doc.Close()
            return 200, {
                "success": True,
                "coreldraw_version": probe.get("coreldraw_version"),
                "pages": pages,
                "reference_png_b64": ref_b64,
            }
    except Exception as exc:
        return 500, {"success": False, "error": f"VGCore inventory failed: {exc}"}
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _com_execute_command(cdr_b64: str, command: Dict[str, Any], filename: str) -> Tuple[int, Dict[str, Any]]:
    """Executes an approved native VGCore command on a working copy of the .cdr and returns updated .cdr bytes."""
    probe = probe_coreldraw_com()
    if not probe["coreldraw_installed"]:
        return 503, {"success": False, "error": probe["message"], **probe}
    allowed_cmds = {"UpdateText", "MoveObject", "ResizeObject", "RotateObject", "SetLayerVisibility", "SetObjectLock", "DeleteObject"}
    ctype = str(command.get("type") or "")
    if ctype not in allowed_cmds:
        return 400, {"success": False, "error": f"Unsupported or disallowed VGCore command: {ctype}"}

    import pythoncom  # type: ignore
    import win32com.client  # type: ignore

    stem = _safe_stem(filename.rsplit(".", 1)[0])
    pythoncom.CoInitialize()
    try:
        app = win32com.client.Dispatch("CorelDRAW.Application")
        with tempfile.TemporaryDirectory(prefix="gomzi_vg_cmd_") as tmpdir:
            cdr_path = os.path.join(tmpdir, f"{stem}_work.cdr")
            with open(cdr_path, "wb") as f:
                f.write(base64.b64decode(cdr_b64))
            doc = app.OpenDocument(cdr_path)
            try:
                params = command.get("params") or {}
                if ctype == "SetLayerVisibility":
                    layer_name = str(params.get("layer_name") or command.get("layer_name") or "")
                    visible = bool(params.get("visible", True))
                    page_idx = int(params.get("page_index", 1))
                    target_page = doc.Pages(page_idx) if 1 <= page_idx <= doc.Pages.Count else doc.ActivePage
                    found_layer = None
                    for lyr in target_page.Layers:
                        if str(lyr.Name) == layer_name:
                            found_layer = lyr
                            break
                    if found_layer is None:
                        return 404, {"success": False, "error": f"Target layer '{layer_name}' not found."}
                    found_layer.Visible = visible
                else:
                    target_id = str(command.get("native_id") or "")
                    shape = None
                    if target_id.isdigit():
                        sid = int(target_id)
                        # CDR-02: search across all pages, not just ActivePage
                        for p_i in range(1, doc.Pages.Count + 1):
                            candidate = doc.Pages(p_i).FindShape(StaticID=sid)
                            if candidate is not None:
                                shape = candidate
                                break
                    if shape is None:
                        return 404, {"success": False, "error": f"Target native object '{target_id}' not found."}
                    if ctype == "UpdateText":
                        shape.Text.Story.Text = str(params.get("text", ""))
                    elif ctype == "MoveObject":
                        shape.SetPosition(float(params.get("x", shape.LeftX)), float(params.get("y", shape.BottomY)))
                    elif ctype == "ResizeObject":
                        shape.SetSize(float(params.get("width", shape.SizeWidth)), float(params.get("height", shape.SizeHeight)))
                    elif ctype == "RotateObject":
                        shape.Rotate(float(params.get("angle", 0.0)))
                    elif ctype == "SetObjectLock":
                        shape.Locked = bool(params.get("locked", False))
                    elif ctype == "DeleteObject":
                        shape.Delete()
                doc.Save()
            finally:
                # CDR-05: guaranteed document cleanup on success or exception
                try:
                    doc.Close()
                except Exception:
                    pass
            with open(cdr_path, "rb") as out_f:
                updated_b64 = base64.b64encode(out_f.read()).decode("ascii")
            return 200, {"success": True, "cdr_b64": updated_b64, "command": ctype}
    except Exception as exc:
        return 500, {"success": False, "error": f"VGCore command '{ctype}' failed: {exc}"}
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def make_bridge_handler(token: str, allowed_origins: Optional[set[str]] = None):
    origins = allowed_origins if allowed_origins is not None else _allowed_origins()

    class BridgeHandler(BaseHTTPRequestHandler):
        server_version = "GOMZICorelBridge/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            return  # Keep console clean during tests/daemon runs

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _check_security(self) -> Optional[Tuple[int, Dict[str, Any]]]:
            origin = (self.headers.get("Origin") or "").strip().rstrip("/")
            if origin and origin not in origins:
                return 403, {"success": False, "error": f"Origin '{origin}' is not allowed."}
            auth = (self.headers.get("Authorization") or "").strip()
            expected = f"Bearer {token}"
            if not auth or not hmac.compare_digest(auth, expected):
                return 401, {"success": False, "error": "Unauthorized: valid Bearer token required."}
            return None

        def _read_json_body(self) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[int, Dict[str, Any]]]]:
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                return None, (400, {"success": False, "error": "Invalid Content-Length."})
            if length <= 0 or length > MAX_PAYLOAD_BYTES:
                return None, (413, {"success": False, "error": "Payload empty or exceeds 40 MB limit."})
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8")), None
            except Exception:
                return None, (400, {"success": False, "error": "Invalid JSON body."})

        def do_GET(self) -> None:
            err = self._check_security()
            if err:
                return self._send_json(*err)
            if self.path.rstrip("/") == "/bridge/status":
                probe = probe_coreldraw_com()
                return self._send_json(200, {"ok": True, **probe})
            return self._send_json(404, {"success": False, "error": "Unknown bridge endpoint."})

        def do_POST(self) -> None:
            err = self._check_security()
            if err:
                return self._send_json(*err)
            data, body_err = self._read_json_body()
            if body_err:
                return self._send_json(*body_err)
            assert data is not None
            path = self.path.rstrip("/")
            if path == "/bridge/open":
                status, payload = _com_open_or_export(
                    svg_text=data.get("svg_text"),
                    pdf_b64=data.get("pdf_b64"),
                    filename=str(data.get("filename") or "GOMZI_Label"),
                    save_cdr=False,
                    open_visible=True,
                )
                return self._send_json(status, payload)
            if path == "/bridge/export-cdr":
                status, payload = _com_open_or_export(
                    svg_text=data.get("svg_text"),
                    pdf_b64=data.get("pdf_b64"),
                    filename=str(data.get("filename") or "GOMZI_Label"),
                    save_cdr=True,
                    open_visible=False,
                )
                return self._send_json(status, payload)
            if path == "/bridge/import-cdr":
                cdr_b64 = str(data.get("cdr_b64") or "")
                if not cdr_b64:
                    return self._send_json(400, {"success": False, "error": "Missing cdr_b64 payload."})
                status, payload = _com_import_cdr(
                    cdr_b64=cdr_b64,
                    filename=str(data.get("filename") or "design.cdr"),
                )
                return self._send_json(status, payload)
            if path == "/bridge/inventory":
                cdr_b64 = str(data.get("cdr_b64") or "")
                if not cdr_b64:
                    return self._send_json(400, {"success": False, "error": "Missing cdr_b64 payload."})
                status, payload = _com_inventory_cdr(
                    cdr_b64=cdr_b64,
                    filename=str(data.get("filename") or "design.cdr"),
                )
                return self._send_json(status, payload)
            if path == "/bridge/command":
                cdr_b64 = str(data.get("cdr_b64") or "")
                cmd = data.get("command") or {}
                if not cdr_b64 or not cmd:
                    return self._send_json(400, {"success": False, "error": "Missing cdr_b64 or command payload."})
                status, payload = _com_execute_command(
                    cdr_b64=cdr_b64,
                    command=cmd,
                    filename=str(data.get("filename") or "design.cdr"),
                )
                return self._send_json(status, payload)
            return self._send_json(404, {"success": False, "error": "Unknown bridge endpoint."})

    return BridgeHandler


def create_bridge_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    token: Optional[str] = None,
    allowed_origins: Optional[set[str]] = None,
) -> Tuple[ThreadingHTTPServer, str]:
    tok = token or os.environ.get("CORELDRAW_BRIDGE_TOKEN") or secrets.token_urlsafe(24)
    handler = make_bridge_handler(tok, allowed_origins=allowed_origins)
    srv = ThreadingHTTPServer((host, port), handler)
    return srv, tok


def main() -> None:
    parser = argparse.ArgumentParser(description="GOMZI BOB Optional Windows CorelDRAW COM Bridge")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--token", default=os.environ.get("CORELDRAW_BRIDGE_TOKEN", ""))
    args = parser.parse_args()

    srv, tok = create_bridge_server(host=args.host, port=args.port, token=args.token or None)
    probe = probe_coreldraw_com()
    print(f"[GOMZI CorelDRAW Bridge] Listening on http://{args.host}:{args.port}")
    print(f"[GOMZI CorelDRAW Bridge] Bearer Token: {tok}")
    print(f"[GOMZI CorelDRAW Bridge] CorelDRAW Status: {probe['message']}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[GOMZI CorelDRAW Bridge] Shutting down.")
        srv.shutdown()


if __name__ == "__main__":
    main()
