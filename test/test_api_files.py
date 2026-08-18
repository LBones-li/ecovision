"""阶段 9 契约测试：系统探针（N-01/N-02）+ 文件服务（M-01）。"""

import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import path_setup  # noqa: F401

from fastapi.testclient import TestClient
from PIL import Image


class FilesApiTests(unittest.TestCase):
    """N-01/N-02 + M-01 契约测试（M-01 目录 patch 到临时）。"""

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

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        from api.settings import get_settings

        get_settings.cache_clear()
        os.environ.pop("WASTE_DATABASE_PATH", None)
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = sqlite3.connect(self._db_path)
        try:
            for table in ("recognition_records", "users"):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence")
            conn.commit()
        finally:
            conn.close()

    # ---------- N-01 / N-02 ----------

    def test_health(self):
        r = self.client.get("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data["status"], "ok")
        self.assertIn("version", data)
        self.assertIn("uptime_seconds", data)

    def test_ready(self):
        r = self.client.get("/api/v1/ready")
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertIn("status", data)
        self.assertIn("database", data)

    # ---------- M-01 文件服务 ----------

    def test_eval_file(self):
        with tempfile.TemporaryDirectory() as runs:
            val = Path(runs) / "val_0"
            val.mkdir(parents=True)
            Image.new("RGB", (8, 8), "red").save(val / "confusion_matrix_normalized.png")
            with patch("api.routers.files.RUNS_DIR", val.parent), patch("api.routers.files.UPLOADS_DIR", Path(tempfile.mkdtemp())):
                r = self.client.get("/api/v1/files/eval/confusion_matrix_normalized.png")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "image/png")
        # 不存在 404
        with patch("api.routers.files.RUNS_DIR", Path(tempfile.mkdtemp())):
            r = self.client.get("/api/v1/files/eval/nope.png")
        self.assertEqual(r.status_code, 404)

    def test_record_file(self):
        with tempfile.TemporaryDirectory() as uploads:
            up = Path(uploads) / "1"
            up.mkdir(parents=True)
            Image.new("RGB", (8, 8), "blue").save(up / "annotated.png")
            with patch("api.routers.files.UPLOADS_DIR", Path(uploads)):
                r = self.client.get("/api/v1/files/1/annotated")
        self.assertEqual(r.status_code, 200)
        # 未知资源 404
        with patch("api.routers.files.UPLOADS_DIR", Path(tempfile.mkdtemp())):
            r = self.client.get("/api/v1/files/1/bogus")
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
