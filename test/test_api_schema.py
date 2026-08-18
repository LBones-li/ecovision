"""阶段 9 schema 驱动收口：openapi.yaml 端点完整性 + 统一信封 + 关键端点字段对齐。"""

import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

import path_setup  # noqa: F401
import yaml

from fastapi.testclient import TestClient

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts" / "openapi.yaml"


class ApiSchemaTests(unittest.TestCase):
    """openapi.yaml 端点完整性 + 响应信封/字段校验（9.1 收口）。"""

    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp()
        cls._db_path = os.path.join(cls._tmpdir, "app.db")
        os.environ["WASTE_DATABASE_PATH"] = cls._db_path
        from api.settings import get_settings

        get_settings.cache_clear()
        from repositories.database import initialize_database

        initialize_database(cls._db_path)
        from api.main import create_app

        cls.app = create_app()
        cls.client = TestClient(cls.app)
        cls.spec = yaml.safe_load(CONTRACTS.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        from api.settings import get_settings

        get_settings.cache_clear()
        os.environ.pop("WASTE_DATABASE_PATH", None)
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    # ---------- openapi 端点完整性 ----------

    def test_openapi_core_paths_present(self):
        paths = self.spec["paths"]
        for expected in (
            "/auth/register",
            "/auth/login",
            "/auth/me",
            "/detect/upload",
            "/detect/session/start",
            "/records",
            "/sessions",
            "/stats/summary",
            "/stats/overview",
            "/logs/summary",
            "/settings",
            "/user/profile",
            "/train",
            "/robust/run",
            "/evaluate/snapshot",
            "/reports/recognition.csv",
            "/files/eval/{name}",
            "/health",
            "/ready",
        ):
            self.assertIn(expected, paths, f"missing path {expected}")

    def test_unified_envelope(self):
        """核心端点响应均为 {code, message, data} 信封。"""
        headers = None
        self.client.post(
            "/api/v1/auth/register",
            json={"username": "schema_user", "password": "secret1", "confirm_password": "secret1"},
        )
        token = self.client.post(
            "/api/v1/auth/login",
            json={"username": "schema_user", "password": "secret1", "device_token": "d", "device_name": "n"},
        ).json()["data"]["token"]
        headers = {"Authorization": f"Bearer {token}"}
        for path in (
            "/api/v1/stats/summary",
            "/api/v1/records",
            "/api/v1/sessions",
            "/api/v1/settings",
            "/api/v1/user/profile",
            "/api/v1/train/tasks",
        ):
            r = self.client.get(path, headers=headers)
            self.assertEqual(r.status_code, 200, path)
            body = r.json()
            self.assertIn("code", body)
            self.assertIn("message", body)
            self.assertIn("data", body)
            self.assertEqual(body["code"], 200)

    # ---------- 关键端点 data 字段对齐（schema 收口） ----------

    def test_records_data_fields(self):
        self.client.post(
            "/api/v1/auth/register",
            json={"username": "rec_user", "password": "secret1", "confirm_password": "secret1"},
        )
        token = self.client.post(
            "/api/v1/auth/login",
            json={"username": "rec_user", "password": "secret1", "device_token": "d", "device_name": "n"},
        ).json()["data"]["token"]
        r = self.client.get("/api/v1/records", headers={"Authorization": f"Bearer {token}"})
        data = r.json()["data"]
        for field in ("total", "page", "size", "items"):
            self.assertIn(field, data)

    def test_stats_overview_fields(self):
        r = self.client.get("/api/v1/stats/overview")
        data = r.json()["data"]
        for field in ("kpi", "category_distribution", "source_compare", "hourly", "heatmap", "category_table"):
            self.assertIn(field, data)


if __name__ == "__main__":
    unittest.main()
