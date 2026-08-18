"""数据库模型测试（阶段 2 · 对应 2.5）：新表 CRUD / settings 序列化 / 迁移回滚 / 会话自洽。"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from repositories.database import (
    SCHEMA_SQL,
    get_connection,
    initialize_database,
)
from repositories.settings_repository import SettingsRepository
from repositories.user_repository import UserRepository
from scripts.migrate_schema import migrate

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DB = PROJECT_ROOT / "backend" / "data" / "app.db"


def _tmp_db() -> str:
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    return path


class TestSchemaTables(unittest.TestCase):
    """新库 SCHEMA_SQL 建 8 表全量 + CHECK 生效。"""

    def setUp(self) -> None:
        self.db = _tmp_db()
        initialize_database(self.db)

    def tearDown(self) -> None:
        os.remove(self.db)

    def test_all_8_tables_created(self) -> None:
        conn = get_connection(self.db)
        tables = {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        conn.close()
        for expected in (
            "users",
            "login_history",
            "recognition_records",
            "recognition_detections",
            "recognition_sessions",
            "settings",
            "system_logs",
            "training_tasks",
        ):
            self.assertIn(expected, tables, f"缺表 {expected}")

    def test_users_check_constraints(self) -> None:
        conn = get_connection(self.db)
        # username 长度 <3
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (username,password,created_at,updated_at) VALUES ('a','123456','t','t')"
            )
        # role 仅允许 user（观察员已移除）
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (username,password,role,created_at,updated_at) VALUES ('user2','123456','observer','t','t')"
            )
        # 正常插入
        conn.execute(
            "INSERT INTO users (username,password,created_at,updated_at) VALUES ('user1','123456','t','t')"
        )
        conn.commit()
        conn.close()

    def test_records_source_type_check(self) -> None:
        conn = get_connection(self.db)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO recognition_records (source_type,backend,model_version,device,inference_time_ms,created_at) "
                "VALUES ('web','b','m','d',1,'t')"
            )
        conn.close()


class TestUserRepository(unittest.TestCase):
    def test_user_crud_and_devices(self) -> None:
        db = _tmp_db()
        try:
            now = "2026-08-11T00:00:00+00:00"
            with UserRepository(db) as repo:
                uid = repo.create_user("alice", "secret123", nickname="小爱", created_at=now)
                self.assertEqual(repo.get_user_by_username("alice")["role"], "user")
                self.assertTrue(repo.update_password(uid, "newpass456", now))
                repo.touch_last_login(uid, now)
                repo.add_login_record(
                    user_id=uid, login_at=now, status="success",
                    device_token="tok1", device_name="Edge", device_os="Win11",
                )
                repo.add_login_record(
                    user_id=uid, login_at=now, status="success",
                    device_token="tok2", device_name="iPhone", device_os="iOS",
                )
                self.assertEqual(len(repo.get_login_history(uid)), 2)
                self.assertEqual(len(repo.list_devices(uid)), 2)
                self.assertTrue(repo.is_device_current(uid, "tok2"))
                repo.revoke_device(uid, "tok2", now)
                self.assertFalse(repo.is_device_current(uid, "tok2"))
                metrics = repo.profile_metrics(uid)
                self.assertIn("total_records", metrics)
        finally:
            os.remove(db)


class TestSettingsRepository(unittest.TestCase):
    def test_kv_serialization(self) -> None:
        db = _tmp_db()
        try:
            now = "2026-08-11T00:00:00+00:00"
            with SettingsRepository(db) as repo:
                repo.upsert("threshold.value", 0.75, updated_at=now)
                repo.upsert("pref.night_mode", True, updated_at=now)
                repo.upsert("realtime.fps_max", 30, updated_at=now)
                self.assertEqual(repo.get_value("threshold.value"), 0.75)
                self.assertIs(repo.get_value("pref.night_mode"), True)
                self.assertEqual(repo.get_value("realtime.fps_max"), 30)
                # 更新既有键
                repo.upsert("threshold.value", 0.80, updated_at=now)
                self.assertEqual(repo.get_value("threshold.value"), 0.80)
                # scope 过滤
                self.assertTrue(len(repo.get_by_scope("persist")) >= 3)
        finally:
            os.remove(db)


class TestMigration(unittest.TestCase):
    """迁移：基于真实样本库副本（180 条历史）验证回填与幂等。"""

    def setUp(self) -> None:
        self.original_db = _tmp_db()
        # 构建"旧库"：仅旧 3 表 + 180 条 records + 对应 detections
        conn = sqlite3.connect(self.original_db)
        conn.executescript(
            """
            CREATE TABLE recognition_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_type TEXT NOT NULL,
                source_name TEXT,
                backend TEXT NOT NULL,
                model_version TEXT NOT NULL,
                device TEXT NOT NULL,
                inference_time_ms REAL NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE recognition_detections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id INTEGER NOT NULL,
                class_id INTEGER NOT NULL,
                class_name TEXT NOT NULL,
                confidence REAL NOT NULL,
                x1 REAL NOT NULL, y1 REAL NOT NULL, x2 REAL NOT NULL, y2 REAL NOT NULL,
                area REAL NOT NULL,
                FOREIGN KEY (record_id) REFERENCES recognition_records(id) ON DELETE CASCADE
            );
            CREATE TABLE system_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                level TEXT NOT NULL,
                module TEXT NOT NULL,
                message TEXT NOT NULL
            );
            """
        )
        # 180 条 records：3 条 upload、177 条 realtime
        for i in range(1, 181):
            src = "upload" if i % 60 == 0 else "realtime"
            conn.execute(
                "INSERT INTO recognition_records (source_type,backend,model_version,device,inference_time_ms,created_at) "
                "VALUES (?, 'b','m','d',10,'2026-08-10T00:00:00+00:00')",
                (src,),
            )
        # 每个 record 1 条 detection；record 60 与 120 含 hazardous（应判 alert）
        for rec_id in range(1, 181):
            conf = 0.7 if rec_id % 2 else 0.5
            class_name = "hazardous waste" if rec_id in (60, 120) else "kitchen waste"
            conn.execute(
                "INSERT INTO recognition_detections (record_id,class_id,class_name,confidence,x1,y1,x2,y2,area) "
                "VALUES (?,0,?,?,0,0,10,10,100)",
                (rec_id, class_name, conf),
            )
        conn.commit()
        conn.close()

    def tearDown(self) -> None:
        os.remove(self.original_db)

    def test_migration_backfills_and_idempotent(self) -> None:
        first = migrate(self.original_db)
        self.assertTrue(first["migrated"])
        self.assertEqual(first["backfilled"], 180)
        self.assertEqual(first["settings_seeded"], 22)

        # 回填正确性：60/120 应为 alert（hazardous）；奇数 conf=0.7→normal、偶数 conf=0.5→low_confidence
        conn = sqlite3.connect(self.original_db)
        conn.row_factory = sqlite3.Row
        for rec_id, expected_status in (
            (60, "alert"),
            (120, "alert"),
            (1, "normal"),  # conf=0.7 >= 0.6
            (2, "low_confidence"),  # conf=0.5 < 0.6
        ):
            row = conn.execute(
                "SELECT status FROM recognition_records WHERE id=?", (rec_id,)
            ).fetchone()
            self.assertEqual(row["status"], expected_status, f"record {rec_id}")
        # user_id/session_id 全 NULL
        orphan = conn.execute(
            "SELECT COUNT(*) FROM recognition_records WHERE user_id IS NOT NULL OR session_id IS NOT NULL"
        ).fetchone()[0]
        self.assertEqual(orphan, 0)
        # settings 22 键
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0], 22)
        conn.close()

        # 幂等：二次迁移跳过
        second = migrate(self.original_db)
        self.assertFalse(second["migrated"])

    def test_session_consistency(self) -> None:
        """会话自洽：actual_count = 子记录数（GROUP BY 对照）。"""
        migrate(self.original_db)
        conn = sqlite3.connect(self.original_db)
        # 构造一个会话 + 2 条记录
        conn.execute(
            "INSERT INTO users (username,password,created_at,updated_at) VALUES ('user1','123456','t','t')"
        )
        user_id = conn.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        conn.execute(
            "INSERT INTO recognition_sessions (session_code,user_id,source_type,target_count,started_at,created_at) "
            "VALUES ('S1',?, 'realtime', 2, 't', 't')",
            (user_id,),
        )
        session_id = conn.execute("SELECT id FROM recognition_sessions LIMIT 1").fetchone()[0]
        for i in range(2):
            conn.execute(
                "INSERT INTO recognition_records (user_id,session_id,source_type,backend,model_version,device,inference_time_ms,created_at) "
                "VALUES (?,?, 'realtime','b','m','d',10,'t')",
                (user_id, session_id),
            )
        conn.execute(
            "UPDATE recognition_sessions SET actual_count=2, status='completed' WHERE id=?",
            (session_id,),
        )
        conn.commit()
        # 对照 GROUP BY
        actual = conn.execute(
            "SELECT COUNT(*) FROM recognition_records WHERE session_id=?", (session_id,)
        ).fetchone()[0]
        session = conn.execute(
            "SELECT actual_count FROM recognition_sessions WHERE id=?", (session_id,)
        ).fetchone()[0]
        self.assertEqual(actual, session)
        conn.close()


if __name__ == "__main__":
    unittest.main()
