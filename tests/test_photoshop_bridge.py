import io
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from flask import Flask
from flask_wtf.csrf import CSRFProtect, generate_csrf
import photoshop_bridge as bridge


class DesktopTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.config["SECRET_KEY"] = "fixture-only"
        app.register_blueprint(bridge.photoshop_bp)
        app.add_url_rule("/token", view_func=generate_csrf)
        CSRFProtect(app)
        self.client = app.test_client()
        self.headers = {"Origin": "http://localhost", "X-CSRFToken": self.client.get("/token").text}
        self.user = SimpleNamespace(is_authenticated=True, status="active", is_admin_workspace_user=True)
        for p in [patch.object(bridge, "current_user", self.user),
                  patch.object(bridge, "installed_editor", return_value="Photoshop.exe"),
                  patch.object(bridge, "_picker", None),
                  patch.object(bridge, "_last_launch", float("-inf"))]:
            p.start()
            self.addCleanup(p.stop)

    def post(self, **kwargs):
        return self.client.post("/api/photoshop/open", headers=kwargs.pop("headers", self.headers),
                                json=kwargs.pop("json", {}), **kwargs)

    @patch("photoshop_bridge.subprocess.Popen")
    def test_desktop_guard(self, launch):
        self.assertEqual(self.post(headers={}).status_code, 400)
        self.assertEqual(self.post(json={"path": "example.psd"}).status_code, 400)
        self.assertEqual(self.post(headers={**self.headers, "Origin": "https://elsewhere.test"}).status_code, 403)
        self.assertEqual(self.post(environ_base={"REMOTE_ADDR": "192.0.2.1"}).status_code, 403)
        self.assertEqual(self.post(headers={**self.headers, "X-Forwarded-For": "127.0.0.1"}).status_code, 403)
        self.user.is_admin_workspace_user = False
        self.assertEqual(self.post().status_code, 403)
        self.user.is_admin_workspace_user = True
        self.user.status = "inactive"
        self.assertEqual(self.post().status_code, 403)
        launch.assert_not_called()

    @patch("photoshop_bridge.subprocess.Popen")
    def test_picker_only(self, launch):
        launch.return_value.poll.return_value = None
        self.assertEqual(self.post().status_code, 202)
        self.assertEqual(launch.call_args.args[0][-1], "--choose")
        self.assertFalse(launch.call_args.kwargs["shell"])
        self.assertEqual(self.post().status_code, 409)
        launch.assert_called_once()

    def test_version(self):
        with TemporaryDirectory() as d:
            for name, v, ok in (("art.psb", 2, True), ("art.PSD", 1, True),
                                ("art.psd", 2, False), ("art.iso", 1, False)):
                path = Path(d) / name
                path.write_bytes(b"8BPS\x00" + bytes([v]))
                self.assertEqual(bridge.valid_document(path), ok)

    def test_header_only(self):
        path = Path("fixture.psb")
        f = io.BytesIO(b"8BPS\x00\x02" + b"x" * 1024)
        with patch.object(Path, "is_file", return_value=True), patch.object(Path, "open", return_value=f), \
                patch.object(f, "close"):
            self.assertTrue(bridge.valid_document(path))
            self.assertEqual(f.tell(), 6)


class SessionTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.config["SECRET_KEY"] = "ps-fixture"
        app.register_blueprint(bridge.photoshop_bp)
        app.add_url_rule("/token", view_func=generate_csrf)
        CSRFProtect(app)
        self.client = app.test_client()
        self.headers = {"Origin": "http://localhost", "X-CSRFToken": self.client.get("/token").text}
        self.user = SimpleNamespace(id=11, is_authenticated=True, status="active", is_admin_workspace_user=True)
        for p in [patch.object(bridge, "current_user", self.user),
                  patch.object(bridge, "installed_editor", return_value="Photoshop.exe"),
                  patch.object(bridge, "_work", {})]:
            p.start()
            self.addCleanup(p.stop)

    def post(self, body, **kwargs):
        return self.client.post("/api/photoshop/studio", headers=self.headers, json=body, **kwargs)

    @patch("photoshop_session.run_editor")
    @patch("photoshop_session.pick_copy", return_value=Path("local.psb"))
    def test_ownership(self, pick, editor):
        editor.side_effect = lambda *a: dict(document=52, layers=[], name="copy.psb")
        response = self.post(dict(action="start"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("local.psb", response.text)
        key = response.json["key"]
        self.assertEqual(self.post(dict(action="text", key=key, layer=4, value="પ્રોટીન")).status_code, 200)
        self.assertEqual(editor.call_args.args[1], 52)
        self.user.id = 12
        self.assertEqual(self.post(dict(action="save", key=key)).status_code, 403)
        self.user.id = 11
        with self.client.session_transaction() as s:
            s.pop("ps_session")
        self.assertEqual(self.post(dict(action="refresh", key=key)).status_code, 403)
        self.assertEqual(editor.call_count, 2)

    def test_input(self):
        from photoshop_session import accept_command
        key = "a" * 32
        for bad in (dict(action="start", path="file.psb"), dict(action="execute", key=key),
                    dict(action="opacity", key=key, layer=1, value=101),
                    dict(action="text", key=key, layer=1, value="  "),
                    dict(action="visible", key=key, layer=1, value="true")):
            self.assertFalse(accept_command(bad))
        self.assertEqual(self.post(dict(action="start"), environ_base={"REMOTE_ADDR": "192.0.2.2"}).status_code, 403)
        self.user.is_admin_workspace_user = False
        self.assertEqual(self.post(dict(action="start")).status_code, 403)

    @patch("photoshop_session.pick_copy", return_value=None)
    def test_cancel(self, pick):
        self.assertEqual(self.post({"action": "start"}).json, {"cancelled": True})
        self.assertFalse(bridge._work)

    def test_copy_keeps_original(self):
        from photoshop_session import copy_for_studio
        with TemporaryDirectory() as folder:
            src = Path(folder) / "original.PSB"
            src.write_bytes(b"8BPS\x00\x02" + b"z" * 4200000)
            work = copy_for_studio(src)
            self.assertNotEqual(src, work)
            self.assertEqual(work.read_bytes(), src.read_bytes())
            work.write_bytes(b"changed")
            self.assertEqual(src.stat().st_size, 4200006)

    def test_unicode_metadata(self):
        from photoshop_session import parse_result
        from urllib.parse import quote
        label = "A|B\nગુજરાતી"
        state = parse_result("52|4096|1024|0\n2|0|1|45|text|0|Test|" + quote(label))
        self.assertEqual(state["layers"][0]["text"], label)
        self.assertFalse(state["saved"])

    def test_script_payload_and_preview_cleanup(self):
        import os
        from urllib.parse import unquote, urlsplit
        import json
        from photoshop_session import run_editor
        words = 'Whey "A"\nઉત્પાદન'
        images = []

        def fake_process(args, **kwargs):
            self.assertNotIn(words, args[-1])
            payload = kwargs["input"].decode("ascii").strip().rsplit("\n})(", 1)[1][:-2]
            params = json.loads(payload)
            self.assertEqual(params["value"], words)
            raw = unquote(urlsplit(params["preview"]).path)
            png = Path(raw.lstrip("/") if os.name == "nt" else raw)
            png.write_bytes(b"fixture")
            images.append(png)
            return SimpleNamespace(stdout=b"52|400|100|0")

        with patch.dict(os.environ, {"SystemRoot": "C:/Windows"}), patch("subprocess.run", side_effect=fake_process):
            output = run_editor(Path("local.psb").resolve(), 52,
                                dict(action="text", layer=9, value=words, key="a" * 32))
            self.assertTrue(output["preview"].startswith("data:image/png;base64,"))
            self.assertFalse(images[0].exists())
