import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class SessionClient:
    """HTTP client holding an isolated cookie jar for one user session."""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, method: str, path: str, data=None, headers=None):
        url = self.base_url + path
        body = json.dumps(data).encode("utf-8") if data is not None else None
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
        try:
            with self.opener.open(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw.startswith("{") or raw.startswith("[") else raw
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8")
            code = err.code
            err.close()
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = raw
            return code, parsed

    def login(self, identifier: str, password: str):
        return self.request("POST", "/api/auth/login", {"identifier": identifier, "password": password})


class RBACAndAPITestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp_dir.name) / "test_energy.db"
        cls.key_path = Path(cls.tmp_dir.name) / ".secret_key"
        cls.port = _find_free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

        env = os.environ.copy()
        env["DATABASE_PATH"] = str(cls.db_path)
        env["SECRET_KEY_FILE"] = str(cls.key_path)

        cls.log_path = Path(cls.tmp_dir.name) / "uvicorn.log"
        cls.log_file = open(cls.log_path, "w", encoding="utf-8")
        cls.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(cls.port),
            ],
            cwd=str(APP_ROOT),
            env=env,
            stdout=cls.log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )

        # Wait for health endpoint
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(cls.base_url + "/api/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.25)
        else:
            cls.proc.kill()
            cls.log_file.close()
            out = cls.log_path.read_text(encoding="utf-8", errors="ignore")
            raise RuntimeError(f"Server failed to start on {cls.base_url}:\n{out}")

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        if getattr(cls, "log_file", None):
            cls.log_file.close()
        cls.tmp_dir.cleanup()

    def test_01_unauthenticated_blocked(self):
        anon = SessionClient(self.base_url)
        for path in ("/api/dashboard", "/api/houses", "/api/houses/1", "/api/analytics", "/api/billing", "/api/admin/users"):
            code, _ = anon.request("GET", path)
            self.assertEqual(code, 401, f"Expected 401 on {path}, got {code}")

    def test_02_all_five_demo_accounts_and_rbac(self):
        expected = [
            ("admin", "Admin123", "admin", [1, 2, 3], []),
            ("owner", "Owner123", "owner", [1, 2], [3]),
            ("tenant1", "Tenant123", "tenant", [1], [2, 3]),
            ("tenant2", "Tenant123", "tenant", [2], [1, 3]),
            ("tenant3", "Tenant123", "tenant", [3], [1, 2]),
        ]

        for username, password, expected_role, allowed_houses, denied_houses in expected:
            client = SessionClient(self.base_url)
            code, login_body = client.login(username, password)
            self.assertEqual(code, 200, f"Login failed for {username}: {login_body}")
            self.assertEqual(login_body["user"]["role"], expected_role)
            self.assertEqual(login_body["permitted_house_ids"], allowed_houses)

            # Dashboard, houses, analytics, billing strictly match allowed_houses
            code, dash = client.request("GET", "/api/dashboard")
            self.assertEqual(code, 200)
            self.assertEqual([h["id"] for h in dash["houses"]], allowed_houses)
            self.assertEqual(dash["data_source"], "sample")

            code, analytics = client.request("GET", "/api/analytics?period=weekly")
            self.assertEqual(code, 200)
            self.assertEqual([s["house_id"] for s in analytics["series"]], allowed_houses)

            code, bill = client.request("GET", "/api/billing?period=current_month")
            self.assertEqual(code, 200)
            self.assertEqual([b["house_id"] for b in bill["houses"]], allowed_houses)
            self.assertTrue(bill["is_estimated"])

            # Verify permitted house endpoints succeed
            for hid in allowed_houses:
                c1, _ = client.request("GET", f"/api/houses/{hid}")
                c2, _ = client.request("GET", f"/api/houses/{hid}/readings")
                c3, _ = client.request("GET", f"/api/energy/{hid}/latest")
                c4, _ = client.request("GET", f"/api/analytics?period=daily&house_id={hid}")
                c5, _ = client.request("GET", f"/api/billing?period=current_month&house_id={hid}")
                self.assertEqual((c1, c2, c3, c4, c5), (200, 200, 200, 200, 200))

            # Verify denied house endpoints return 403 Forbidden
            for hid in denied_houses:
                for path in (
                    f"/api/houses/{hid}",
                    f"/api/houses/{hid}/readings",
                    f"/api/history/{hid}",
                    f"/api/energy/{hid}/latest",
                    f"/api/analytics?period=daily&house_id={hid}",
                    f"/api/billing?period=current_month&house_id={hid}",
                ):
                    c, _ = client.request("GET", path)
                    self.assertEqual(c, 403, f"{username} should get 403 on {path}, got {c}")

            # Non-admin must receive 403 on admin endpoints and telemetry ingestion
            if expected_role != "admin":
                for method, path, payload in (
                    ("GET", "/api/admin/users", None),
                    ("GET", "/api/admin/houses", None),
                    ("PUT", "/api/admin/settings", {"tariff_per_kwh": 12.0}),
                    ("POST", "/api/energy/1", {"voltage": 230, "current": 1, "power": 230, "energy": 1}),
                ):
                    c, _ = client.request(method, path, payload)
                    self.assertEqual(c, 403, f"{username} should get 403 on {method} {path}, got {c}")

    def test_03_admin_assignments_tariff_and_esp32_ingestion(self):
        admin = SessionClient(self.base_url)
        owner = SessionClient(self.base_url)
        self.assertEqual(admin.login("admin@voltguard.local", "Admin123")[0], 200)
        self.assertEqual(owner.login("owner@voltguard.local", "Owner123")[0], 200)

        # Owner initially blocked from House 3
        self.assertEqual(owner.request("GET", "/api/houses/3")[0], 403)

        # Admin assigns Owner to House 3 (keeping tenant3 = user id 5)
        code, users_res = admin.request("GET", "/api/admin/users")
        self.assertEqual(code, 200)
        owner_id = next(u["id"] for u in users_res["users"] if u["username"] == "owner")
        tenant3_id = next(u["id"] for u in users_res["users"] if u["username"] == "tenant3")

        code, _ = admin.request(
            "POST",
            "/api/admin/houses/3/assignments",
            {"owner_id": owner_id, "tenant_ids": [tenant3_id]},
        )
        self.assertEqual(code, 200)
        self.assertEqual(owner.request("GET", "/api/houses/3")[0], 200)

        # Restore House 3 to no owner
        admin.request("POST", "/api/admin/houses/3/assignments", {"owner_id": None, "tenant_ids": [tenant3_id]})
        self.assertEqual(owner.request("GET", "/api/houses/3")[0], 403)

        # Tariff configuration updates billing calculations
        code, _ = admin.request("PUT", "/api/admin/settings", {"tariff_per_kwh": 10.0})
        self.assertEqual(code, 200)
        code, bill = owner.request("GET", "/api/billing?period=current_month")
        self.assertEqual(code, 200)
        self.assertEqual(bill["tariff_per_kwh"], 10.0)

        # ESP32 hardware ingestion with X-API-Key
        esp32 = SessionClient(self.base_url)
        bad_code, _ = esp32.request(
            "POST",
            "/api/energy/2",
            {"voltage": 231.0, "current": 3.5, "power": 790.0, "energy": 500.25},
            headers={"X-API-Key": "wrong-key"},
        )
        self.assertEqual(bad_code, 401)

        ok_code, ok_body = esp32.request(
            "POST",
            "/api/energy/2",
            {"voltage": 231.0, "current": 3.5, "power": 790.0, "energy": 500.25, "frequency": 50.0, "pf": 0.98},
            headers={"X-API-Key": "voltguard-esp32-key"},
        )
        self.assertEqual(ok_code, 200)
        self.assertEqual(ok_body["source"], "esp32")

        code, h2 = owner.request("GET", "/api/houses/2")
        self.assertEqual(code, 200)
        self.assertEqual(h2["house"]["data_source"], "esp32")
        self.assertEqual(h2["house"]["latest"]["power"], 790.0)

    def test_04_user_lifecycle_password_reset_and_simulate_tick(self):
        anon = SessionClient(self.base_url)
        code, fp = anon.request("POST", "/api/auth/forgot-password", {"identifier": "tenant1"})
        self.assertEqual(code, 200)
        self.assertEqual(fp["status"], "accepted")

        admin = SessionClient(self.base_url)
        self.assertEqual(admin.login("admin", "Admin123")[0], 200)

        code, resets = admin.request("GET", "/api/admin/password-resets")
        self.assertEqual(code, 200)
        self.assertTrue(any(r["identifier"] == "tenant1" and r["status"] == "pending" for r in resets["requests"]))

        # Admin creates a new tenant assigned to House 2, logs in, changes password, and deletes
        code, created = admin.request(
            "POST",
            "/api/admin/users",
            {
                "username": "temp_tenant",
                "name": "Temporary Tenant",
                "email": "temp@voltguard.local",
                "password": "TempPass123",
                "role": "tenant",
                "house_ids": [2],
            },
        )
        self.assertEqual(code, 200)
        new_uid = created["user_id"]

        temp_client = SessionClient(self.base_url)
        code, login_res = temp_client.login("temp_tenant", "TempPass123")
        self.assertEqual(code, 200)
        self.assertEqual(login_res["permitted_house_ids"], [2])
        old_token = login_res["access_token"]

        # Self change-password updates token_version & invalidates old bearer token
        code, _ = temp_client.request(
            "POST",
            "/api/auth/change-password",
            {"current_password": "TempPass123", "new_password": "NewTempPass123"},
        )
        self.assertEqual(code, 200)

        stale = SessionClient(self.base_url)
        stale_code, _ = stale.request("GET", "/api/auth/me", headers={"Authorization": f"Bearer {old_token}"})
        self.assertEqual(stale_code, 401)

        # Admin simulate tick generates sample data
        code, tick = admin.request("POST", "/api/admin/simulate-tick")
        self.assertEqual(code, 200)
        self.assertEqual(len(tick["readings"]), 3)

        # Cleanup user
        code, _ = admin.request("DELETE", f"/api/admin/users/{new_uid}")
        self.assertEqual(code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
