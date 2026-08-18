"""阶段 7 契约测试：统计概览（F-02）/ 趋势（F-03）。"""

import dataclasses
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone

import path_setup  # noqa: F401

from fastapi.testclient import TestClient
from repositories.recognition_repository import RecognitionRepository
from services.recognition_service import RecognitionDetection, RecognitionRecord


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StatsOverviewTests(unittest.TestCase):
    """F-02 /stats/overview + F-03 /stats/trend 契约测试。"""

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

    def _auth(self) -> dict[str, str]:
        self.client.post(
            "/api/v1/auth/register",
            json={"username": "alice", "password": "secret1", "confirm_password": "secret1"},
        )
        token = self.client.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "secret1", "device_token": "dev", "device_name": "n"},
        ).json()["data"]["token"]
        return {"Authorization": f"Bearer {token}"}

    def _seed(self, user_id: int) -> None:
        """造数：1 upload 会话（2 条 kitchen）+ 1 条 NULL 遗留（realtime/hazardous）。"""
        with RecognitionRepository(self._db_path) as repo:
            sid = repo.create_session(
                user_id=user_id, source_type="upload", run_device=None,
                target_count=2, started_at=_now(),
            )
            for i in range(2):
                rec = RecognitionRecord(
                    "upload", f"f{i}.jpg", "ultralytics-yolo", "yolov8n-waste-baseline", "cuda:0",
                    10.0, _now(),
                    (RecognitionDetection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100),),
                )
                rec = dataclasses.replace(rec, user_id=user_id, session_id=sid, status="normal", confidence=0.9)
                repo.create_record_with_log(rec, rec.created_at, "INFO", "recognition", "ok")
                repo.increment_session(sid, 0.9, "kitchen waste")
            rec_null = RecognitionRecord(
                "realtime", "camera", "ultralytics-yolo", "yolov8n-waste-baseline", "cuda:0",
                10.0, _now(),
                (RecognitionDetection(3, "hazardous waste", 0.9, (0, 0, 10, 10), 100),),
            )
            repo.create_record_with_log(rec_null, rec_null.created_at, "INFO", "recognition", "ok")

    # ---------- F-02 ----------

    def test_overview_empty_defaults(self):
        r = self.client.get("/api/v1/stats/overview")
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data["kpi"]["total_records"], 0)
        self.assertEqual(data["source_compare"], {"realtime": 0, "upload": 0})
        self.assertEqual(data["category_distribution"], [])
        self.assertIn("hourly", data)
        self.assertIn("heatmap", data)
        self.assertIn("category_table", data)

    def test_overview_with_data(self):
        auth = self._auth()
        self._seed(1)
        r = self.client.get("/api/v1/stats/overview", headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["kpi"]["total_records"], 2)  # 登录用户本人
        self.assertEqual(data["kpi"]["upload_files_today"], 2)
        self.assertEqual(data["source_compare"]["upload"], 2)
        self.assertTrue(len(data["category_distribution"]) > 0)
        self.assertEqual(data["category_distribution"][0]["class_name"], "kitchen waste")

    def test_overview_source_type_filter(self):
        auth = self._auth()
        self._seed(1)
        r = self.client.get("/api/v1/stats/overview", params={"source_type": "realtime"}, headers=auth)
        self.assertEqual(r.json()["data"]["kpi"]["total_records"], 0)  # 登录用户无 realtime 记录

    # ---------- F-03 ----------

    def test_trend_day_and_hour(self):
        auth = self._auth()
        self._seed(1)
        r = self.client.get("/api/v1/stats/trend", params={"granularity": "day"}, headers=auth)
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data["granularity"], "day")
        self.assertIn("periods", data)
        r = self.client.get("/api/v1/stats/trend", params={"granularity": "hour"}, headers=auth)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["granularity"], "hour")

    def test_trend_bad_granularity(self):
        auth = self._auth()
        r = self.client.get("/api/v1/stats/trend", params={"granularity": "week"}, headers=auth)
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
