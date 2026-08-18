"""阶段 7 契约测试：记录（D）/ 会话（E）/ 日志列表（J-01）。"""

import os
import shutil
import sqlite3
import tempfile
import unittest
import dataclasses

import path_setup  # noqa: F401

from fastapi.testclient import TestClient
from repositories.recognition_repository import RecognitionRepository
from repositories.user_repository import UserRepository
from services.recognition_service import RecognitionDetection, RecognitionRecord


class RecordsApiTests(unittest.TestCase):
    """D/E/J-01 契约测试（临时库隔离）。"""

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
            for table in (
                "recognition_detections", "recognition_records", "recognition_sessions",
                "login_history", "users", "system_logs", "settings",
            ):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence")
            conn.commit()
        finally:
            conn.close()

    # ---------- helper ----------

    def _auth(self, username="alice") -> tuple[str, dict[str, str]]:
        self.client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "secret1", "confirm_password": "secret1"},
        )
        token = self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "secret1", "device_token": "dev", "device_name": "n"},
        ).json()["data"]["token"]
        return token, {"Authorization": f"Bearer {token}"}

    def _seed(self, user_id: int) -> int:
        """造数：upload 会话 2 条 normal + 1 条 NULL 遗留 + 1 条 alert。返回 session_id。"""
        with RecognitionRepository(self._db_path) as repo:
            sid = repo.create_session(
                user_id=user_id, source_type="upload", run_device=None,
                target_count=2, started_at="2026-08-12T02:00:00+00:00",
            )
            for i in range(2):
                rec = RecognitionRecord(
                    "upload", f"f{i}.jpg", "ultralytics-yolo", "yolov8n-waste-baseline", "cuda:0",
                    10.0, f"2026-08-12T02:00:0{i}+00:00",
                    (RecognitionDetection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100),),
                )
                rec = dataclasses.replace(rec, user_id=user_id, session_id=sid, status="normal", confidence=0.9)
                repo.create_record_with_log(rec, rec.created_at, "INFO", "recognition", "ok")
                repo.increment_session(sid, 0.9, "kitchen waste")
            # NULL 遗留
            rec_null = RecognitionRecord(
                "realtime", "camera", "ultralytics-yolo", "yolov8n-waste-baseline", "cuda:0",
                10.0, "2026-08-12T02:00:02+00:00",
                (RecognitionDetection(3, "hazardous waste", 0.9, (0, 0, 10, 10), 100),),
            )
            repo.create_record_with_log(rec_null, rec_null.created_at, "INFO", "recognition", "ok")
        return sid

    # ---------- D ----------

    def test_records_list_guest_vs_user(self):
        _, auth = self._auth()
        self._seed(1)
        r = self.client.get("/api/v1/records")
        self.assertEqual(r.json()["data"]["total"], 3)  # 游客全局（含 NULL）
        r = self.client.get("/api/v1/records", headers=auth)
        self.assertEqual(r.json()["data"]["total"], 2)  # 登录用户本人

    def test_records_filters_and_pagination(self):
        _, auth = self._auth()
        self._seed(1)
        r = self.client.get("/api/v1/records", params={"size": 1, "page": 1}, headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["page"], 1)
        self.assertEqual(data["size"], 1)
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["session_code"].startswith("S"), True)
        # keyword 筛选（source_name）
        r = self.client.get("/api/v1/records", params={"keyword": "f0"}, headers=auth)
        self.assertEqual(r.json()["data"]["total"], 1)
        # status 筛选
        r = self.client.get("/api/v1/records", params={"status": "normal"}, headers=auth)
        self.assertEqual(r.json()["data"]["total"], 2)

    def test_record_detail(self):
        _, auth = self._auth()
        self._seed(1)
        rid = self.client.get("/api/v1/records", headers=auth).json()["data"]["items"][0]["id"]
        r = self.client.get(f"/api/v1/records/{rid}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["data"]["detections"]), 1)
        r = self.client.get("/api/v1/records/99999")
        self.assertEqual(r.status_code, 404)

    def test_delete_record(self):
        _, auth = self._auth()
        sid = self._seed(1)
        rid = self.client.get("/api/v1/records", headers=auth).json()["data"]["items"][0]["id"]
        # 游客删除 403
        r = self.client.delete(f"/api/v1/records/{rid}")
        self.assertEqual(r.status_code, 403)
        # 登录删除
        r = self.client.delete(f"/api/v1/records/{rid}", headers=auth)
        self.assertEqual(r.status_code, 200)
        # 会话 actual_count 回填
        with RecognitionRepository(self._db_path) as repo:
            sess = repo.get_session(sid)
            self.assertEqual(sess["actual_count"], 1)
        # 再删 404
        r = self.client.delete(f"/api/v1/records/{rid}", headers=auth)
        self.assertEqual(r.status_code, 404)

    def test_records_summary(self):
        _, auth = self._auth()
        self._seed(1)
        r = self.client.get("/api/v1/records/summary", headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["source_distribution"]["upload"], 2)
        self.assertEqual(data["alert_count"], 0)
        self.assertTrue(len(data["top_classes"]) > 0)
        self.assertIn("today_count", data)

    # ---------- E ----------

    def test_sessions_list_and_detail(self):
        _, auth = self._auth()
        sid = self._seed(1)
        r = self.client.get("/api/v1/sessions", headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["status"], "active")
        r = self.client.get(f"/api/v1/sessions/{sid}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["data"]["records"]), 2)
        r = self.client.get("/api/v1/sessions/99999")
        self.assertEqual(r.status_code, 404)

    # ---------- J-01 ----------

    def test_logs_guest_system_only(self):
        _, auth = self._auth()
        with RecognitionRepository(self._db_path) as repo:
            repo.create_log("2026-08-12T02:00:00+00:00", "INFO", "system", "sys event")
            repo.create_operation_log(1, "settings", "update_x", "op event")
        r = self.client.get("/api/v1/logs")
        data = r.json()["data"]
        self.assertEqual(data["total"], 1)  # 游客只看 system
        r = self.client.get("/api/v1/logs", params={"type": "operation"}, headers=auth)
        self.assertEqual(r.json()["data"]["total"], 1)  # 登录看自己 operation


if __name__ == "__main__":
    unittest.main()
