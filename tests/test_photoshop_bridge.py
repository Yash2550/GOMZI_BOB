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
