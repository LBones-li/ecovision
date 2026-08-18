"""阶段 4 第二批契约测试：识别 REST（C-01~C-03）+ 会话（C-04/C-05）。

- unittest + TestClient + 临时库（模式同 test_api_contract.py）
- mock `services.yolo_service.recognize_image`（避免真实模型）
"""

import io
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import path_setup  # noqa: F401

from fastapi.testclient import TestClient
from PIL import Image
from repositories.settings_repository import SettingsRepository
from services.yolo_service import Detection, RecognitionResult


def _make_result(detections: list[Detection]) -> RecognitionResult:
    """构造假识别结果（annotated_image 为小 PIL 图）。"""
    return RecognitionResult(
        detections=tuple(detections),
        counts={d.class_name: 1 for d in detections},
        annotated_image=Image.new("RGB", (8, 8), "red"),
        inference_time_ms=10.0,
        device="cuda:0",
        model_version="yolov8n-waste-baseline",
        backend="ultralytics-yolo",
        created_at="2026-08-12T02:00:00+00:00",
        source_type="upload",
        source_name="test.jpg",
    )


def _jpg_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), "orange").save(buffer, "JPEG")
    return buffer.getvalue()


class DetectApiTests(unittest.TestCase):
    """识别/会话契约测试（临时库隔离）。"""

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
                "recognition_detections",
                "recognition_records",
                "recognition_sessions",
                "login_history",
                "users",
                "system_logs",
            ):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence")  # 重置 AUTOINCREMENT，user_id 从 1 开始
            conn.commit()
        finally:
            conn.close()

    # ---------- helper ----------

    def _auth(self, username="alice") -> dict[str, str]:
        self.client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "secret1", "confirm_password": "secret1"},
        )
        token = self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "secret1", "device_token": "d", "device_name": "n"},
        ).json()["data"]["token"]
        return {"Authorization": f"Bearer {token}"}

    def _upload(self, headers, filename="a.jpg", data=None):
        return self.client.post(
            "/api/v1/detect/upload",
            files={"file": (filename, data or _jpg_bytes(), "image/jpeg")},
            headers=headers,
        )

    # ---------- C-01 upload ----------

    def test_upload_success(self):
        headers = self._auth()
        with patch("services.yolo_service.recognize_image", return_value=_make_result([Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)])):
            r = self._upload(headers)
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertIsNotNone(data["record_id"])
        self.assertEqual(data["status"], "normal")
        self.assertAlmostEqual(data["confidence"], 0.9)
        self.assertTrue(data["annotated_image_base64"].startswith("data:image/png;base64,"))
        # 落库校验
        conn = sqlite3.connect(self._db_path)
        row = conn.execute("SELECT user_id, status, confidence, source_type FROM recognition_records").fetchone()
        conn.close()
        self.assertEqual(row[0], 1)
        self.assertEqual(row[1], "normal")
        self.assertAlmostEqual(row[2], 0.9)

    def test_upload_unsupported_type_413(self):
        headers = self._auth()
        r = self.client.post(
            "/api/v1/detect/upload",
            files={"file": ("a.txt", b"hello", "text/plain")},
            headers=headers,
        )
        self.assertEqual(r.status_code, 413)

    def test_upload_too_large_413(self):
        headers = self._auth()
        big = b"x" * (10 * 1024 * 1024 + 1)
        r = self.client.post(
            "/api/v1/detect/upload",
            files={"file": ("a.jpg", big, "image/jpeg")},
            headers=headers,
        )
        self.assertEqual(r.status_code, 413)

    def test_upload_guest_403(self):
        r = self._upload({})
        self.assertEqual(r.status_code, 403)

    # ---------- C-02 batch ----------

    def test_batch_success(self):
        headers = self._auth()
        img = _jpg_bytes()
        with patch("services.yolo_service.recognize_image", return_value=_make_result([Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)])):
            r = self.client.post(
                "/api/v1/detect/batch",
                files=[("files", ("a.jpg", img, "image/jpeg")), ("files", ("b.jpg", img, "image/jpeg"))],
                headers=headers,
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertIsNotNone(data["session_id"])
        self.assertIn("S", data["session_code"])
        self.assertEqual(data["summary"]["total_files"], 2)
        self.assertEqual(data["summary"]["total_targets"], 2)
        self.assertEqual(data["summary"]["failed_count"], 0)
        self.assertEqual(len(data["results"]), 2)
        # 会话自洽：actual + failed = target
        conn = sqlite3.connect(self._db_path)
        sess = conn.execute("SELECT actual_count, failed_count, target_count FROM recognition_sessions").fetchone()
        conn.close()
        self.assertEqual(sess[0] + sess[1], sess[2])

    def test_batch_failed_file_not_abort(self):
        headers = self._auth()
        with patch("services.yolo_service.recognize_image", return_value=_make_result([Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)])):
            r = self.client.post(
                "/api/v1/detect/batch",
                files=[
                    ("files", ("a.jpg", _jpg_bytes(), "image/jpeg")),
                    ("files", ("bad.txt", b"not image", "text/plain")),
                ],
                headers=headers,
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data["summary"]["failed_count"], 1)
        self.assertEqual(data["results"][1]["error_message"], "不支持的图片格式，仅支持 jpg/jpeg/png/bmp")

    # ---------- C-03 image ----------

    def test_image_no_persist(self):
        headers = self._auth()
        buffer = io.BytesIO()
        Image.new("RGB", (8, 8), "blue").save(buffer, "PNG")
        import base64

        png_b64 = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
        with patch("services.yolo_service.recognize_image", return_value=_make_result([Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)])):
            r = self.client.post("/api/v1/detect/image", json={"image_base64": png_b64}, headers=headers)
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertIsNone(data["record_id"])
        self.assertIsNone(data["session_id"])
        conn = sqlite3.connect(self._db_path)
        count = conn.execute("SELECT COUNT(*) FROM recognition_records").fetchone()[0]
        conn.close()
        self.assertEqual(count, 0)

    # ---------- C-04/C-05 session ----------

    def test_session_start_and_stop(self):
        headers = self._auth()
        r = self.client.post("/api/v1/detect/session/start", json={}, headers=headers)
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertIn("S", data["session_code"])
        self.assertTrue(data["expires_at"] > data["started_at"])
        # 重复 start：残留 active 自动停旧建新（2026-08-17 决策：不再 409）
        r = self.client.post("/api/v1/detect/session/start", json={}, headers=headers)
        self.assertEqual(r.status_code, 200)
        new_id = r.json()["data"]["session_id"]
        self.assertNotEqual(new_id, data["session_id"])
        # 旧会话应已被自动归档为 completed
        conn = sqlite3.connect(self._db_path)
        old_status = conn.execute(
            "SELECT status FROM recognition_sessions WHERE id=?", (data["session_id"],)
        ).fetchone()[0]
        conn.close()
        self.assertEqual(old_status, "completed")
        # stop（新会话）
        r = self.client.post("/api/v1/detect/session/stop", json={"session_id": new_id}, headers=headers)
        self.assertEqual(r.status_code, 200)
        stop = r.json()["data"]
        self.assertEqual(stop["status"], "completed")
        self.assertEqual(stop["target_count"], 60)  # 默认 60s / 1s 节流
        # 再次 stop 400
        r = self.client.post("/api/v1/detect/session/stop", json={"session_id": new_id}, headers=headers)
        self.assertEqual(r.status_code, 400)

    def test_session_stop_404(self):
        headers = self._auth()
        r = self.client.post("/api/v1/detect/session/stop", json={"session_id": 999}, headers=headers)
        self.assertEqual(r.status_code, 404)

    def test_session_stop_other_user_403(self):
        alice = self._auth("alice")
        self._auth("bob")
        r = self.client.post("/api/v1/detect/session/start", json={}, headers=alice)
        session_id = r.json()["data"]["session_id"]
        bob_headers = self.client.post(
            "/api/v1/auth/login",
            json={"username": "bob", "password": "secret1", "device_token": "d", "device_name": "n"},
        )
        bob_token = bob_headers.json()["data"]["token"]
        r = self.client.post(
            "/api/v1/detect/session/stop",
            json={"session_id": session_id},
            headers={"Authorization": f"Bearer {bob_token}"},
        )
        self.assertEqual(r.status_code, 403)

    def test_session_start_lazy_archive_expired(self):
        """残留 active 会话超上限（断线未 stop）→ 再 start 自动归档旧会话并建新。"""
        headers = self._auth()
        r = self.client.post("/api/v1/detect/session/start", json={}, headers=headers)
        old_id = r.json()["data"]["session_id"]
        # 把旧会话 started_at 改成 100 秒前（超 60s 上限）
        past = (datetime.now(timezone.utc) - timedelta(seconds=100)).isoformat()
        conn = sqlite3.connect(self._db_path)
        conn.execute("UPDATE recognition_sessions SET started_at=? WHERE id=?", (past, old_id))
        conn.commit()
        conn.close()
        # 再次 start → 200（懒归档旧会话）
        r = self.client.post("/api/v1/detect/session/start", json={}, headers=headers)
        self.assertEqual(r.status_code, 200)
        new_id = r.json()["data"]["session_id"]
        self.assertNotEqual(new_id, old_id)
        conn = sqlite3.connect(self._db_path)
        status = conn.execute("SELECT status FROM recognition_sessions WHERE id=?", (old_id,)).fetchone()[0]
        conn.close()
        self.assertEqual(status, "completed")

    # ---------- status 派生 ----------

    def test_status_derivation(self):
        headers = self._auth()
        cases = [
            ([Detection(3, "hazardous waste", 0.9, (0, 0, 10, 10), 100)], "alert"),
            ([Detection(0, "kitchen waste", 0.4, (0, 0, 10, 10), 100)], "low_confidence"),
            ([Detection(0, "kitchen waste", 0.8, (0, 0, 10, 10), 100)], "normal"),
            ([], "normal"),
        ]
        for detections, expected in cases:
            with self.subTest(expected=expected):
                with patch("services.yolo_service.recognize_image", return_value=_make_result(detections)):
                    r = self._upload(headers)
                self.assertEqual(r.json()["data"]["status"], expected)

    # ---------- save_original 缺省回退（DB 设置 upload.save_original） ----------

    def test_upload_save_original_default_db_true(self):
        """省略 save_original → 按 DB 设置（显式置 true）存原图。"""
        headers = self._auth()
        with SettingsRepository(self._db_path) as repo:
            repo.upsert("upload.save_original", True, value_type="bool",
                        updated_at="2026-08-17T00:00:00+00:00")
        with patch("services.yolo_service.recognize_image", return_value=_make_result([Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)])):
            r = self._upload(headers)
        self.assertEqual(r.status_code, 200)
        conn = sqlite3.connect(self._db_path)
        row = conn.execute("SELECT source_image_path FROM recognition_records").fetchone()
        conn.close()
        self.assertIsNotNone(row[0])
        self.assertTrue(os.path.exists(row[0]))

    def test_upload_save_original_db_false(self):
        """DB upload.save_original=false + 省略参数 → 不存原图。"""
        headers = self._auth()
        with SettingsRepository(self._db_path) as repo:
            repo.upsert("upload.save_original", False, value_type="bool",
                        updated_at="2026-08-17T00:00:00+00:00")
        with patch("services.yolo_service.recognize_image", return_value=_make_result([Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)])):
            r = self._upload(headers)
        self.assertEqual(r.status_code, 200)
        conn = sqlite3.connect(self._db_path)
        row = conn.execute("SELECT source_image_path FROM recognition_records").fetchone()
        conn.close()
        self.assertIsNone(row[0])

    def test_upload_save_original_param_false_overrides_db_true(self):
        """显式 save_original=false 覆盖 DB true → 不存。"""
        headers = self._auth()
        with SettingsRepository(self._db_path) as repo:
            repo.upsert("upload.save_original", True, value_type="bool",
                        updated_at="2026-08-17T00:00:00+00:00")
        with patch("services.yolo_service.recognize_image", return_value=_make_result([Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)])):
            r = self.client.post(
                "/api/v1/detect/upload",
                files={"file": ("a.jpg", _jpg_bytes(), "image/jpeg")},
                data={"save_original": "false"},
                headers=headers,
            )
        self.assertEqual(r.status_code, 200)
        conn = sqlite3.connect(self._db_path)
        row = conn.execute("SELECT source_image_path FROM recognition_records").fetchone()
        conn.close()
        self.assertIsNone(row[0])

    def test_batch_save_original_default_db_true(self):
        """C-02 批量省略 save_original → 按 DB 设置（显式置 true）存原图。"""
        headers = self._auth()
        with SettingsRepository(self._db_path) as repo:
            repo.upsert("upload.save_original", True, value_type="bool",
                        updated_at="2026-08-17T00:00:00+00:00")
        with patch("services.yolo_service.recognize_image", return_value=_make_result([Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)])):
            r = self.client.post(
                "/api/v1/detect/batch",
                files=[("files", ("a.jpg", _jpg_bytes(), "image/jpeg"))],
                headers=headers,
            )
        self.assertEqual(r.status_code, 200)
        conn = sqlite3.connect(self._db_path)
        row = conn.execute("SELECT source_image_path FROM recognition_records").fetchone()
        conn.close()
        self.assertIsNotNone(row[0])
        self.assertTrue(os.path.exists(row[0]))


if __name__ == "__main__":
    unittest.main()
