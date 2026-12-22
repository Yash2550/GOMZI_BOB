import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from core.resource_manager import LOGS_DIR, run_isolated_subprocess


@pytest.fixture()
def client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


def test_health_ready_and_admin_system_health(client):
    r_h = client.get("/health")
    assert r_h.status_code == 200
    assert r_h.get_json()["status"] == "ok"

    r_r = client.get("/ready")
    assert r_r.status_code == 200
    assert r_r.get_json()["database"] == "connected"

    client.post("/api/auth/login", json={"identifier": "admin@123", "password": "admin123"})
    r_sys = client.get("/api/system/health")
    assert r_sys.status_code == 200
    res = r_sys.get_json()["resources"]
    assert res["ram_total_gb"] > 0
    assert res["database_connected"] is True
    assert res["memory_pressure"] in ("Normal", "Elevated", "Critical")
    assert os.path.isfile(os.path.join(LOGS_DIR, "server.log"))


def test_isolated_subprocess_crash_and_timeout_do_not_crash_main_server():
    # Simulated crashing worker (non-zero exit)
    crash_res = run_isolated_subprocess([sys.executable, "-c", "import sys; sys.exit(42)"], timeout_s=5)
    assert crash_res["ok"] is False
    assert crash_res["returncode"] == 42

    # Simulated hung worker (timeout)
    hang_res = run_isolated_subprocess([sys.executable, "-c", "import time; time.sleep(5)"], timeout_s=1)
    assert hang_res["ok"] is False
    assert "timed out" in hang_res["stderr"]
