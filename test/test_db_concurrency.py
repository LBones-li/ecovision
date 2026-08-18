"""File-backed SQLite concurrency tests (WAL mode + busy timeout)."""

import path_setup
import tempfile
import threading
import unittest
from pathlib import Path

from repositories.database import get_connection, initialize_database


class DatabaseConcurrencyTests(unittest.TestCase):
    def test_file_database_uses_wal_and_busy_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "app.db"
            initialize_database(db)
            conn = get_connection(db)
            try:
                mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
                self.assertEqual(mode.lower(), "wal")
                timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
                self.assertEqual(timeout, 5000)
            finally:
                conn.close()

    def test_memory_database_skips_wal(self) -> None:
        conn = get_connection(":memory:")
        try:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(mode.lower(), "memory")
        finally:
            conn.close()

    def test_concurrent_writes_to_file_database_succeed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "app.db"
            initialize_database(db)
            errors = []

            def writer(index: int) -> None:
                try:
                    conn = get_connection(db)
                    try:
                        conn.execute(
                            "INSERT INTO system_logs "
                            "(created_at, level, module, message) VALUES (?, ?, ?, ?)",
                            (f"2026-01-01T00:00:0{index}+00:00", "INFO", "test", f"msg-{index}"),
                        )
                        conn.commit()
                    finally:
                        conn.close()
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

            self.assertEqual(errors, [])
            conn = get_connection(db)
            try:
                count = conn.execute("SELECT COUNT(*) FROM system_logs").fetchone()[0]
                self.assertEqual(count, 8)
            finally:
                conn.close()


class DatabaseLockContentionTests(unittest.TestCase):
    """文件型 SQLite 高并发锁竞争验收（WAL + busy_timeout 兜底）。"""

    @staticmethod
    def _insert_log(connection, minute: int, second: int, tag: str) -> None:
        connection.execute(
            "INSERT INTO system_logs "
            "(created_at, level, module, message) VALUES (?, ?, ?, ?)",
            (
                f"2026-01-01T00:{minute:02d}:{second:02d}+00:00",
                "INFO",
                "concurrency",
                f"{tag}-{minute}-{second}",
            ),
        )
        connection.commit()

    @staticmethod
    def _count_rows(db: Path) -> int:
        connection = get_connection(db)
        try:
            return int(connection.execute("SELECT COUNT(*) FROM system_logs").fetchone()[0])
        finally:
            connection.close()

    def test_mixed_read_write_concurrency_succeeds(self) -> None:
        """并发写 + 并发读统计：busy_timeout 兜底锁竞争，无 database is locked。"""
        with tempfile.TemporaryDirectory() as temporary_directory:
            db = Path(temporary_directory) / "app.db"
            initialize_database(db)
            errors: list[Exception] = []
            written = 0
            state_lock = threading.Lock()

            def writer(thread_id: int) -> None:
                nonlocal written
                try:
                    connection = get_connection(db)
                    try:
                        for i in range(10):
                            self._insert_log(connection, thread_id, i, "write")
                            with state_lock:
                                written += 1
                    finally:
                        connection.close()
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            def reader() -> None:
                try:
                    connection = get_connection(db)
                    try:
                        for _ in range(20):
                            connection.execute("SELECT COUNT(*) FROM system_logs").fetchone()
                            connection.execute(
                                "SELECT level, COUNT(*) FROM system_logs GROUP BY level"
                            ).fetchall()
                    finally:
                        connection.close()
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            writers = [threading.Thread(target=writer, args=(t,)) for t in range(4)]
            readers = [threading.Thread(target=reader) for _ in range(4)]
            for thread in writers + readers:
                thread.start()
            for thread in writers + readers:
                thread.join()

            self.assertEqual(errors, [])
            self.assertEqual(self._count_rows(db), written)

    def test_high_contention_writes_are_not_lost(self) -> None:
        """16 线程 × 5 条 = 80 条全部落库：WAL 并发写不丢数据。"""
        with tempfile.TemporaryDirectory() as temporary_directory:
            db = Path(temporary_directory) / "app.db"
            initialize_database(db)
            errors: list[Exception] = []

            def writer(thread_id: int) -> None:
                try:
                    connection = get_connection(db)
                    try:
                        for i in range(5):
                            self._insert_log(connection, thread_id, i, "hi")
                    finally:
                        connection.close()
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=writer, args=(t,)) for t in range(16)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

            self.assertEqual(errors, [])
            self.assertEqual(self._count_rows(db), 80)

    def test_failed_transaction_isolates_from_concurrent_writes(self) -> None:
        """一个事务因 CHECK 约束失败回滚，不影响并发成功事务。"""
        with tempfile.TemporaryDirectory() as temporary_directory:
            db = Path(temporary_directory) / "app.db"
            initialize_database(db)
            outcomes: dict[str, str] = {}
            errors: list[Exception] = []

            def bad_writer() -> None:
                connection = get_connection(db)
                try:
                    connection.execute(
                        "INSERT INTO system_logs "
                        "(created_at, level, module, message) VALUES (?, ?, ?, ?)",
                        ("2026-01-01T00:00:00+00:00", "BOGUS", "test", "should fail"),
                    )
                    connection.commit()
                    outcomes["bad"] = "unexpected success"
                except Exception as exc:  # noqa: BLE001
                    connection.rollback()
                    outcomes["bad"] = type(exc).__name__
                finally:
                    connection.close()

            def good_writer(thread_id: int) -> None:
                try:
                    connection = get_connection(db)
                    try:
                        self._insert_log(connection, thread_id, 0, "good")
                    finally:
                        connection.close()
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            bad = threading.Thread(target=bad_writer)
            good_threads = [threading.Thread(target=good_writer, args=(i,)) for i in range(8)]
            bad.start()
            for thread in good_threads:
                thread.start()
            bad.join()
            for thread in good_threads:
                thread.join()

            self.assertEqual(outcomes["bad"], "IntegrityError")
            self.assertEqual(errors, [])
            self.assertEqual(self._count_rows(db), 8)

    def test_restart_persists_and_resumes(self) -> None:
        """多轮写入 + 关闭/重开连接（模拟重启）：数据持久且可继续写入。"""
        with tempfile.TemporaryDirectory() as temporary_directory:
            db = Path(temporary_directory) / "app.db"
            initialize_database(db)
            expected = 0
            for round_idx in range(3):
                connection = get_connection(db)
                try:
                    for i in range(5):
                        self._insert_log(connection, round_idx, i, "round")
                    expected += 5
                finally:
                    connection.close()
                self.assertEqual(self._count_rows(db), expected)


if __name__ == "__main__":
    unittest.main()
