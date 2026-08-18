"""新库 settings 自动种子测试（真 bug：initialize_connection 此前不种子，全新库 GET /settings 返回 {}）。

- 验证 initialize_database 后 settings 自动落 22 键（无需手动跑 migrate_schema）
- 幂等可重跑、不覆盖用户已改值
"""

import os
import shutil
import sqlite3
import tempfile
import unittest

import path_setup  # noqa: F401

from fastapi.testclient import TestClient
from repositories.settings_repository import SettingsRepository


class SettingsSeedTests(unittest.TestCase):
    """临时库 + initialize_database 自动种子；setUp 清表后各测试自行重新初始化。"""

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

    def _reinit(self):
        """重新初始化（建表 + 自动种子），模拟全新库。"""
        from repositories.database import initialize_database

        initialize_database(self._db_path)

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

    def test_fresh_db_seeded_22(self):
        self._reinit()
        with SettingsRepository(self._db_path) as repo:
            all_ = repo.get_all()
        self.assertEqual(len(all_), 22)
        # 按 value_type 反序列化：bool→真值、float→数值、enum→字符串原样
        self.assertIs(all_["pref.night_mode"]["value"], True)
        self.assertEqual(all_["threshold.value"]["value"], 0.60)
        self.assertEqual(all_["model.resolution"]["value"], "640")

    def test_seed_idempotent(self):
        self._reinit()
        self._reinit()
        with SettingsRepository(self._db_path) as repo:
            self.assertEqual(len(repo.get_all()), 22)

    def test_seed_preserves_user_value(self):
        self._reinit()
        with SettingsRepository(self._db_path) as repo:
            repo.upsert("threshold.value", 0.75, value_type="float",
                        updated_at="2026-08-17T00:00:00+00:00")
        # 再次初始化（如服务重启）不得覆盖用户改值
        self._reinit()
        with SettingsRepository(self._db_path) as repo:
            self.assertEqual(repo.get_value("threshold.value"), 0.75)
            self.assertEqual(len(repo.get_all()), 22)

    def test_get_settings_22_without_manual_seed(self):
        """回归真 bug：全新库（不手动种子）GET /settings 即返回 22 键，PUT 可更新。"""
        self._reinit()
        auth = self._auth()
        r = self.client.get("/api/v1/settings", headers=auth)
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]["settings"]
        self.assertEqual(len(data), 22)
        self.assertIs(data["pref.night_mode"]["value"], True)
        # PUT 不报「未知设置项」
        r = self.client.put("/api/v1/settings", json={"settings": {"pref.night_mode": False}}, headers=auth)
        self.assertEqual(r.status_code, 200)
        self.assertIs(r.json()["data"]["settings"]["pref.night_mode"]["value"], False)


if __name__ == "__main__":
    unittest.main()
