"""阶段 4 第三批契约测试：实时 WS（C-07 /detect/realtime）。

- unittest + TestClient.websocket_connect（临时库）
- mock `services.yolo_service.recognize_image`
- 覆盖：推理链路 / 心跳 / guest 只读 / 会话校验 / 节流落库 / FrameQuota
"""

import io
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import path_setup  # noqa: F401

from fastapi.testclient import TestClient
from PIL import Image
from repositories.settings_repository import SettingsRepository
from services.yolo_service import Detection, RecognitionResult
from starlette.websockets import WebSocketDisconnect

from api.routers.realtime import FrameQuota  # noqa: E402


def _make_result() -> RecognitionResult:
    det = Detection(0, "kitchen waste", 0.9, (0, 0, 10, 10), 100)
    return RecognitionResult(
        detections=(det,),
        counts={"kitchen waste": 1},
        annotated_image=Image.new("RGB", (8, 8), "red"),
        inference_time_ms=5.0,
        device="cuda:0",
        model_version="yolov8n-waste-baseline",
        backend="ultralytics-yolo",
        created_at="2026-08-12T02:00:00+00:00",
        source_type="realtime",
        source_name="camera",
    )


def _jpg_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), "red").save(buffer, "JPEG")
    return buffer.getvalue()


def _frame_bytes(frame_id: int) -> bytes:
    return frame_id.to_bytes(4, "big") + _jpg_bytes()


class RealtimeApiTests(unittest.TestCase):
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
                "settings",
            ):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM sqlite_sequence")
            conn.commit()
        finally:
            conn.close()

    # ---------- helper ----------

    def _auth(self, username="alice") -> tuple[str, str]:
        self.client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "secret1", "confirm_password": "secret1"},
        )
        token = self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "secret1", "device_token": "d", "device_name": "n"},
        ).json()["data"]["token"]
        return token, {"Authorization": f"Bearer {token}"}

    def _start_session(self, auth_headers) -> int:
        return self.client.post(
            "/api/v1/detect/session/start", json={}, headers=auth_headers,
        ).json()["data"]["session_id"]

    def _ws(self, session_id: int | None, token: str | None = None):
        query = f"session_id={session_id}" if session_id is not None else ""
        if token:
            query += f"&token={token}"
        return self.client.websocket_connect(f"/api/v1/detect/realtime?{query}")

    # ---------- 推理链路 ----------

    def test_inference_and_persist(self):
        token, auth = self._auth()
        sid = self._start_session(auth)
        with patch("services.yolo_service.recognize_image", return_value=_make_result()):
            with self._ws(sid, token) as ws:
                ws.send_bytes(_frame_bytes(100))
                msg = ws.receive_json()
        self.assertEqual(msg["frame_id"], 100)
        self.assertEqual(len(msg["detections"]), 1)
        self.assertEqual(msg["detections"][0]["class_name"], "kitchen waste")
        self.assertIsNone(msg["error"])
        # 首帧必然落库（last_persisted_at None）
        conn = sqlite3.connect(self._db_path)
        rec = conn.execute("SELECT user_id, session_id, status FROM recognition_records").fetchone()
        sess = conn.execute("SELECT actual_count, target_count FROM recognition_sessions WHERE id=?", (sid,)).fetchone()
        conn.close()
        self.assertEqual(rec[0], 1)
        self.assertEqual(rec[1], sid)
        self.assertEqual(sess[0], 1)

    # ---------- 心跳 ----------

    def test_heartbeat_pong(self):
        token, auth = self._auth()
        sid = self._start_session(auth)
        with self._ws(sid, token) as ws:
            ws.send_text('{"type":"ping"}')
            msg = ws.receive_json()
        self.assertEqual(msg, {"type": "pong"})

    # ---------- guest 只读 ----------

    def test_guest_read_only_403(self):
        _, auth = self._auth()
        sid = self._start_session(auth)
        # guest（无 token）连接
        with self._ws(sid) as ws:
            ws.send_bytes(_frame_bytes(200))
            msg = ws.receive_json()
        self.assertEqual(msg["error"], "游客模式无法执行此操作，请先登录")
        self.assertEqual(msg["persisted"], False)
        conn = sqlite3.connect(self._db_path)
        count = conn.execute("SELECT COUNT(*) FROM recognition_records").fetchone()[0]
        conn.close()
        self.assertEqual(count, 0)

    # ---------- 会话校验 ----------

    def test_bad_session_closed(self):
        token, auth = self._auth()
        with patch("services.yolo_service.recognize_image", return_value=_make_result()):
            with self.assertRaises(WebSocketDisconnect):
                with self._ws(99999, token) as ws:
                    ws.send_bytes(_frame_bytes(1))
                    ws.receive_json()

    def test_other_user_session_closed(self):
        token_alice, auth_alice = self._auth("alice")
        sid = self._start_session(auth_alice)
        token_bob, _ = self._auth("bob")
        with patch("services.yolo_service.recognize_image", return_value=_make_result()):
            with self.assertRaises(WebSocketDisconnect):
                with self._ws(sid, token_bob) as ws:
                    ws.send_bytes(_frame_bytes(1))
                    ws.receive_json()

    def test_completed_session_closed(self):
        token, auth = self._auth()
        sid = self._start_session(auth)
        self.client.post("/api/v1/detect/session/stop", json={"session_id": sid}, headers=auth)
        with patch("services.yolo_service.recognize_image", return_value=_make_result()):
            with self.assertRaises(WebSocketDisconnect):
                with self._ws(sid, token) as ws:
                    ws.send_bytes(_frame_bytes(1))
                    ws.receive_json()

    # ---------- 节流落库 ----------

    def test_throttle_skip_persist(self):
        token, auth = self._auth()
        sid = self._start_session(auth)
        # 节流间隔调大：第二帧（<100s）不落库
        # 用 upsert 而非裸 INSERT：自动种子后 lifespan 可能补种该键（偶发 UNIQUE 冲突，ON CONFLICT 更稳）
        with SettingsRepository(self._db_path) as repo:
            repo.upsert(
                "realtime.throttle_seconds", "100", scope="persist", value_type="enum",
                category="实时识别", description="写库节流 >=1 / 3 / 5s",
                updated_at="2026-08-12T02:00:00+00:00",
            )
        with patch("services.yolo_service.recognize_image", return_value=_make_result()):
            with self._ws(sid, token) as ws:
                ws.send_bytes(_frame_bytes(1))
                first = ws.receive_json()
                ws.send_bytes(_frame_bytes(2))
                second = ws.receive_json()
        self.assertTrue(first["persisted"])
        self.assertFalse(second["persisted"])
        conn = sqlite3.connect(self._db_path)
        count = conn.execute("SELECT COUNT(*) FROM recognition_records").fetchone()[0]
        conn.close()
        self.assertEqual(count, 1)

    # ---------- FrameQuota ----------

    def test_frame_quota_degrade_and_429(self):
        quota = FrameQuota()
        allocated = []
        for session_id in range(1, 8):
            fps, degraded = quota.register(session_id)
            allocated.append((session_id, fps, degraded))
        # 前 5 个 10fps，第 6 个降频 5fps，第 7 个 429（None）
        for i, (sid, fps, degraded) in enumerate(allocated[:5], 1):
            self.assertEqual((fps, degraded), (10, False), f"session {sid}")
        self.assertEqual(allocated[5], (6, 5, True))
        self.assertIsNone(allocated[6][1])
        # 释放 10fps 会话后恢复余量：第 8 会话可分配（降频 5fps，used 45→50）
        quota.unregister(1)
        fps, degraded = quota.register(8)
        self.assertEqual((fps, degraded), (5, True))


if __name__ == "__main__":
    unittest.main()
