"""阶段 4 契约测试：认证 / 鉴权 / 统计（unittest + FastAPI TestClient + 临时库）。

- 框架：unittest（仓库惯例），TestClient 底层即 httpx，零新依赖
- 隔离：WASTE_DATABASE_PATH 指向临时文件库（须在 import api 前设置）
- 覆盖：A-01~A-04 认证流程与错误码、L1 AUTH_TOKEN 部署级、L2 角色鉴权、
  F-01 stats/summary 默认值与数据归属、J-02 logs/summary、H-01 evaluate/snapshot
"""

import importlib  # noqa: F401
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import path_setup  # noqa: F401  # 注入 backend 导入路径

from fastapi.testclient import TestClient


class _ApiContractBase(unittest.TestCase):
    """基类：临时库 + create_app() 构建隔离 app（每个鉴权态一个子类）。"""

    auth_token: str = ""
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp()
        cls._db_path = os.path.join(cls._tmpdir, "app.db")
        os.environ["WASTE_DATABASE_PATH"] = cls._db_path
        if cls.auth_token:
            os.environ["WASTE_AUTH_TOKEN"] = cls.auth_token
        else:
            os.environ.pop("WASTE_AUTH_TOKEN", None)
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
        os.environ.pop("WASTE_AUTH_TOKEN", None)
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    # ---------- 造数辅助 ----------

    def setUp(self):
        """清空各表：unittest 方法间共享类级临时库，避免数据污染。"""
        conn = sqlite3.connect(self._db_path)
        try:
            for table in (
                "recognition_detections",
                "recognition_records",
                "login_history",
                "users",
                "system_logs",
                "recognition_sessions",
                "settings",
                "training_tasks",
            ):
                conn.execute(f"DELETE FROM {table}")
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def _today_created_at(cls) -> tuple[str, str]:
        """两条落在"今天"（上海时区当日 0 点起）区间内的记录时间。

        stats/summary 用 utc_day_bounds() 统计当日记录，硬编码日期会随
        运行日期失效，这里按同一口径动态生成（与 utc_day_bounds 返回的
        UTC isoformat 格式严格一致，避免字符串比较不一致）。
        """
        from datetime import datetime, timedelta

        from services.metrics_service import utc_day_bounds

        start_str, _ = utc_day_bounds()
        start = datetime.fromisoformat(start_str)
        return (
            (start + timedelta(hours=2)).isoformat(),
            (start + timedelta(hours=3)).isoformat(),
        )

    @classmethod
    def _insert_record(cls, user_id: int | None, created_at: str) -> int:
        """直接 SQL 插入识别记录（含检测），用于数据归属测试。"""
        conn = sqlite3.connect(cls._db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO recognition_records (
                    user_id, source_type, source_name, backend, model_version,
                    device, inference_time_ms, confidence, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    "realtime",
                    "camera",
                    "ultralytics-yolo",
                    "yolov8n-waste-baseline",
                    "cuda:0",
                    15.0,
                    0.85,
                    "normal",
                    created_at,
                ),
            )
            record_id = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO recognition_detections (
                    record_id, class_id, class_name, confidence, x1, y1, x2, y2, area
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (record_id, 0, "kitchen waste", 0.9, 0, 0, 10, 10, 100),
            )
            conn.commit()
            return record_id
        finally:
            conn.close()

    @classmethod
    def _insert_log(cls, created_at: str, level: str, message: str) -> int:
        conn = sqlite3.connect(cls._db_path)
        try:
            cur = conn.execute(
                "INSERT INTO system_logs (created_at, level, module, message) VALUES (?, ?, ?, ?)",
                (created_at, level, "contract-test", message),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()

    # ---------- 断言辅助 ----------

    def _register(self, username="alice", password="secret1"):
        return self.client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": password, "confirm_password": password},
        )

    def _login(self, username="alice", password="secret1", device="dev-1"):
        return self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password, "device_token": device, "device_name": "test"},
        )


class AuthApiTests(_ApiContractBase):
    """认证流程、错误码、统计默认值（内网模式 auth_token 为空）。"""

    def test_register_success(self):
        r = self._register()
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data["user"]["username"], "alice")
        self.assertEqual(data["user"]["role"], "user")
        self.assertIsNotNone(data["user"]["id"])
        self.assertNotIn("password", str(r.json()))  # 响应不含明文密码

    def test_register_username_exists(self):
        self._register()
        r = self._register()
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["code"], 409)

    def test_register_username_format_invalid(self):
        for bad in ["ab", "abc 123", "中文"]:
            r = self.client.post(
                "/api/v1/auth/register",
                json={"username": bad, "password": "secret1", "confirm_password": "secret1"},
            )
            self.assertEqual(r.status_code, 422, f"username={bad}")

    def test_register_password_too_short(self):
        r = self.client.post(
            "/api/v1/auth/register",
            json={"username": "bob", "password": "12345", "confirm_password": "12345"},
        )
        self.assertEqual(r.status_code, 422)

    def test_register_password_mismatch(self):
        r = self.client.post(
            "/api/v1/auth/register",
            json={"username": "bob", "password": "secret1", "confirm_password": "secret2"},
        )
        self.assertEqual(r.status_code, 400)

    def test_register_empty_fields(self):
        r = self.client.post(
            "/api/v1/auth/register",
            json={"username": "", "password": "", "confirm_password": ""},
        )
        self.assertEqual(r.status_code, 400)

    def test_login_success(self):
        self._register()
        r = self._login()
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertTrue(data["token"])
        self.assertEqual(data["user"]["username"], "alice")

    def test_login_wrong_password(self):
        self._register()
        r = self._login(password="wrongpw")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["message"], "用户名或密码错误")

    def test_login_unknown_user(self):
        r = self._login(username="ghost")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["message"], "用户名或密码错误")

    def test_login_device_revoked(self):
        self._register()
        r = self._login(device="dev-1")
        token = r.json()["data"]["token"]
        # 登出时吊销 dev-1 → 同设备再登录被拦
        self.client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
            json={"device_token": "dev-1"},
        )
        r = self._login(device="dev-1")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["message"], "该设备已被下线，请重新登录")

    def test_login_failure_writes_history(self):
        self._register()
        self._login(password="wrongpw")
        conn = sqlite3.connect(self._db_path)
        row = conn.execute("SELECT status FROM login_history").fetchone()
        conn.close()
        self.assertEqual(row[0], "failed")

    def test_logout_guest_403(self):
        r = self.client.post("/api/v1/auth/logout")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["message"], "游客模式无法执行此操作，请先登录")

    def test_logout_invalid_token_401(self):
        r = self.client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": "Bearer invalid.token.value"},
            json={},
        )
        self.assertEqual(r.status_code, 401)

    def test_logout_success(self):
        self._register()
        token = self._login().json()["data"]["token"]
        r = self.client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
            json={},
        )
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["data"])

    def test_me_guest(self):
        r = self.client.get("/api/v1/auth/me")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"], {"authenticated": False, "user": None})

    def test_me_logged_in(self):
        self._register()
        token = self._login().json()["data"]["token"]
        r = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["data"]["authenticated"])
        self.assertEqual(r.json()["data"]["user"]["username"], "alice")

    def test_me_invalid_token_guest_safe(self):
        r = self.client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["authenticated"], False)

    def test_stats_summary_empty_defaults(self):
        r = self.client.get("/api/v1/stats/summary")
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data["today_record_count"], 0)
        self.assertIsNone(data["average_confidence"])
        self.assertIsNone(data["latest_model_version"])
        self.assertEqual(data["recent_records"], [])
        self.assertEqual(data["class_counts"], {})
        self.assertEqual(len(data["daily_counts"]), 7)
        self.assertEqual(len(data["hourly_counts"]), 24)
        self.assertEqual(len(data["today_hourly_classes"]), 24)
        for slot in data["today_hourly_classes"]:
            self.assertIn("hour", slot)
            self.assertIn("counts", slot)

    def test_logs_summary_empty(self):
        r = self.client.get("/api/v1/logs/summary")
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data, {"total": 0, "errors_today": 0, "levels": {"ERROR": 0, "WARN": 0, "INFO": 0, "DEBUG": 0}})

    def test_logs_summary_counts_today_only(self):
        # 昨天 ERROR + 今天 ERROR/INFO → total(今天)=2, errors_today=1
        self._insert_log("2026-08-10T08:00:00", "ERROR", "old error")
        self._insert_log("2026-08-12T02:00:00", "ERROR", "today error")
        self._insert_log("2026-08-12T03:00:00", "INFO", "today info")
        r = self.client.get("/api/v1/logs/summary", params={"date": "2026-08-12"})
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["errors_today"], 1)
        self.assertEqual(data["levels"]["INFO"], 1)

    def test_logs_summary_bad_date_400(self):
        r = self.client.get("/api/v1/logs/summary", params={"date": "not-a-date"})
        self.assertEqual(r.status_code, 400)

    def test_evaluate_snapshot_null(self):
        with patch("services.metrics_service.load_evaluation_snapshot", return_value=None):
            r = self.client.get("/api/v1/evaluate/snapshot")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["data"])

    def test_404_unified(self):
        r = self.client.get("/api/v1/not-exist")
        self.assertEqual(r.status_code, 404)
        body = r.json()
        self.assertEqual(body["code"], 404)
        self.assertIn("message", body)
        self.assertIn("data", body)

    def test_envelope_code_matches_http(self):
        for path in ["/api/v1/auth/me", "/api/v1/stats/summary", "/api/v1/logs/summary"]:
            r = self.client.get(path)
            self.assertEqual(r.json()["code"], r.status_code, path)


class DeployAuthTests(_ApiContractBase):
    """L1 部署级 AUTH_TOKEN：非空时全路由校验，豁免 register/login，用户 token 放行。"""

    auth_token = "deploy-secret"

    def test_missing_token_401(self):
        r = self.client.get("/api/v1/stats/summary")
        self.assertEqual(r.status_code, 401)

    def test_wrong_token_401(self):
        r = self.client.get("/api/v1/stats/summary", headers={"Authorization": "Bearer wrong"})
        self.assertEqual(r.status_code, 401)

    def test_correct_token_200(self):
        r = self.client.get("/api/v1/stats/summary", headers={"Authorization": "Bearer deploy-secret"})
        self.assertEqual(r.status_code, 200)

    def test_register_login_exempt(self):
        r = self._register()
        self.assertEqual(r.status_code, 200)
        r = self._login()
        self.assertEqual(r.status_code, 200)

    def test_user_token_allowed(self):
        self._register()
        token = self._login().json()["data"]["token"]
        r = self.client.get("/api/v1/stats/summary", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(r.status_code, 200)


class DataIsolationTests(_ApiContractBase):
    """数据归属：游客见全局（含 NULL 归属），登录用户仅见自己。"""

    def _create_logged_in_client(self, username="alice"):
        self._register(username=username)
        token = self._login(username=username).json()["data"]["token"]
        return {"Authorization": f"Bearer {token}"}

    def test_stats_guest_sees_global(self):
        t2, t3 = self._today_created_at()
        self._insert_record(user_id=None, created_at=t2)
        self._insert_record(user_id=1, created_at=t3)
        r = self.client.get("/api/v1/stats/summary")
        data = r.json()["data"]
        self.assertEqual(data["today_record_count"], 2)

    def test_stats_logged_user_sees_own(self):
        t2, t3 = self._today_created_at()
        self._insert_record(user_id=None, created_at=t2)
        self._insert_record(user_id=1, created_at=t3)
        headers = self._create_logged_in_client()
        r = self.client.get("/api/v1/stats/summary", headers=headers)
        data = r.json()["data"]
        # 登录用户 user_id=1：仅见自己的 1 条（NULL 归属行不可见）
        self.assertEqual(data["today_record_count"], 1)


if __name__ == "__main__":
    unittest.main()
