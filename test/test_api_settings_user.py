"""阶段 7 契约测试：设置（L）/ 用户（B）/ 报表（K）。"""

import os
import shutil
import sqlite3
import tempfile
import unittest

import path_setup  # noqa: F401

from fastapi.testclient import TestClient
from repositories.settings_repository import SettingsRepository
from repositories.user_repository import UserRepository
from scripts.migrate_schema import SETTINGS_SEED


class SettingsUserApiTests(unittest.TestCase):
    """L/B/K 契约测试（临时库 + settings 种子）。"""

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
        # settings 种子（真实库迁移已有；临时库手动，带 value_type 保证反序列化类型）
        with SettingsRepository(self._db_path) as repo:
            for key, (value, value_type, scope, category, description) in SETTINGS_SEED.items():
                repo.upsert(
                    key, value, scope=scope, value_type=value_type,
                    category=category, description=description,
                    updated_at="2026-08-12T00:00:00+00:00",
                )

    def _auth(self, username="alice") -> dict[str, str]:
        self.client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "secret1", "confirm_password": "secret1"},
        )
        token = self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "secret1", "device_token": "dev", "device_name": "n"},
        ).json()["data"]["token"]
        return {"Authorization": f"Bearer {token}"}

    # ---------- L ----------

    def test_settings_get_requires_login(self):
        r = self.client.get("/api/v1/settings")
        self.assertEqual(r.status_code, 403)

    def test_settings_get_and_update(self):
        auth = self._auth()
        r = self.client.get("/api/v1/settings", headers=auth)
        data = r.json()["data"]["settings"]
        self.assertEqual(len(data), 22)
        self.assertEqual(data["threshold.value"]["value"], 0.60)
        r = self.client.put("/api/v1/settings", json={"settings": {"threshold.value": 0.75}}, headers=auth)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["settings"]["threshold.value"]["value"], 0.75)
        # 未知 key 400
        r = self.client.put("/api/v1/settings", json={"settings": {"bogus.key": 1}}, headers=auth)
        self.assertEqual(r.status_code, 400)

    def test_settings_log(self):
        auth = self._auth()
        self.client.put("/api/v1/settings", json={"settings": {"threshold.value": 0.75}}, headers=auth)
        r = self.client.get("/api/v1/settings/log", headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["op_type"], "settings")
        self.assertIn("update_", data["items"][0]["action"])

    def test_settings_log_single_aggregate(self):
        """一次保存多个 key 变化 → 仅 1 条聚合日志（契约 L-02：一次保存 = 一条变更记录）。"""
        auth = self._auth()
        r = self.client.put(
            "/api/v1/settings",
            json={"settings": {"threshold.value": 0.75, "threshold.upload": 0.70}},
            headers=auth,
        )
        self.assertEqual(r.status_code, 200)
        r = self.client.get("/api/v1/settings/log", headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["action"], "update_settings")
        # 语言无关中性格式（key:旧->新），显示名由前端按界面语言翻译
        self.assertIn("threshold.value:0.6->0.75", data["items"][0]["message"])
        self.assertIn("threshold.upload:0.6->0.7", data["items"][0]["message"])

    def test_settings_log_no_change_no_log(self):
        """保存相同值 → 无实际变更 → 不写日志。"""
        auth = self._auth()
        r = self.client.put("/api/v1/settings", json={"settings": {"threshold.value": 0.6}}, headers=auth)
        self.assertEqual(r.status_code, 200)
        r = self.client.get("/api/v1/settings/log", headers=auth)
        self.assertEqual(r.json()["data"]["total"], 0)

    # ---------- B ----------

    def test_profile(self):
        auth = self._auth()
        r = self.client.get("/api/v1/user/profile", headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["user"]["username"], "alice")
        self.assertIn("total_records", data["metrics"])
        r = self.client.put("/api/v1/user/profile", json={"nickname": "Alice"}, headers=auth)
        self.assertEqual(r.json()["data"]["user"]["nickname"], "Alice")

    def test_change_password(self):
        auth = self._auth()
        r = self.client.post(
            "/api/v1/user/password",
            json={"old_password": "wrong", "new_password": "secret2", "confirm_password": "secret2"},
            headers=auth,
        )
        self.assertEqual(r.status_code, 400)
        r = self.client.post(
            "/api/v1/user/password",
            json={"old_password": "secret1", "new_password": "secret2", "confirm_password": "secret2"},
            headers=auth,
        )
        self.assertEqual(r.status_code, 200)

    def test_profile_update_invalid_nickname(self):
        """昵称校验：空 → 400；超长 → 400；去首尾空格后存去空格值。"""
        auth = self._auth()
        r = self.client.put("/api/v1/user/profile", json={"nickname": ""}, headers=auth)
        self.assertEqual(r.status_code, 400)
        r = self.client.put("/api/v1/user/profile", json={"nickname": "x" * 21}, headers=auth)
        self.assertEqual(r.status_code, 400)
        r = self.client.put("/api/v1/user/profile", json={"nickname": "  Alice  "}, headers=auth)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["user"]["nickname"], "Alice")

    def test_change_password_revokes_devices(self):
        """改密成功 → 吊销该用户全部设备（login_history 全部 revoked_at 非空）。"""
        auth = self._auth()  # 登录一次（device_token="dev"）
        r = self.client.post(
            "/api/v1/user/password",
            json={"old_password": "secret1", "new_password": "secret2", "confirm_password": "secret2"},
            headers=auth,
        )
        self.assertEqual(r.status_code, 200)
        conn = sqlite3.connect(self._db_path)
        rows = conn.execute("SELECT revoked_at FROM login_history WHERE user_id=1").fetchall()
        conn.close()
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(row[0] is not None for row in rows))

    def test_register_password_no_chinese(self):
        """注册密码含中文 → 400。"""
        r = self.client.post(
            "/api/v1/auth/register",
            json={"username": "chinese_pwd", "password": "密码123456", "confirm_password": "密码123456"},
        )
        self.assertEqual(r.status_code, 400)

    def test_change_password_no_chinese(self):
        """改密新密码含中文 → 400。"""
        auth = self._auth()
        r = self.client.post(
            "/api/v1/user/password",
            json={"old_password": "secret1", "new_password": "密码123456", "confirm_password": "密码123456"},
            headers=auth,
        )
        self.assertEqual(r.status_code, 400)

    def test_devices_and_login_history(self):
        auth = self._auth()
        r = self.client.get("/api/v1/user/devices", headers=auth)
        data = r.json()["data"]
        self.assertEqual(len(data["devices"]), 1)
        self.assertTrue(data["devices"][0]["is_current"])
        # 下线当前设备 400
        r = self.client.post("/api/v1/user/devices/dev/revoke", headers=auth)
        self.assertEqual(r.status_code, 400)
        # 登录历史
        r = self.client.get("/api/v1/user/login-history", headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["total"], 1)
        self.assertTrue(data["items"][0]["is_current"])

    def test_devices_dedup_by_token_rename_history(self):
        """同一 device_token 两次登录不同语言 → 设备仅 1 条（最新名），历史统一为最新语言。"""
        auth = self._auth()  # 首次登录 dev / "n"
        r = self.client.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "secret1", "device_token": "dev", "device_name": "Local · Browser"},
        )
        self.assertEqual(r.status_code, 200)
        # 设备去重：同一 token 仅 1 条，名称为最新
        r = self.client.get("/api/v1/user/devices", headers=auth)
        data = r.json()["data"]
        self.assertEqual(len(data["devices"]), 1)
        self.assertEqual(data["devices"][0]["device_name"], "Local · Browser")
        # 历史统一为最新语言
        r = self.client.get("/api/v1/user/login-history", headers=auth)
        data = r.json()["data"]
        self.assertEqual(data["total"], 2)
        self.assertTrue(all(i["device_name"] == "Local · Browser" for i in data["items"]))

    # ---------- K ----------

    def test_reports_csv(self):
        auth = self._auth()
        with UserRepository(self._db_path) as repo:
            repo.add_login_record(
                user_id=1, login_at="2026-08-12T02:00:00+00:00", status="success",
                device_token="dev", device_name="n",
            )
        r = self.client.get("/api/v1/reports/recognition.csv", headers=auth)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content[:3], b"\xef\xbb\xbf")  # UTF-8 BOM
        self.assertIn(b"record_id", r.content)
        # 游客 403
        r = self.client.get("/api/v1/reports/recognition.csv")
        self.assertEqual(r.status_code, 403)
        r = self.client.get("/api/v1/reports/logs.csv", headers=auth)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content[:3], b"\xef\xbb\xbf")


if __name__ == "__main__":
    unittest.main()
