"""SQLite repository for users and login history (阶段 2 · RA-09)."""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

try:
    from config import DATABASE_PATH
except ModuleNotFoundError:
    from ..config import DATABASE_PATH

try:
    from repositories.database import (
        DatabasePath,
        normalise_database_path,
        get_connection,
        initialize_connection,
        initialize_database,
    )
except ModuleNotFoundError:
    from .database import (
        DatabasePath,
        normalise_database_path,
        get_connection,
        initialize_connection,
        initialize_database,
    )


class UserRepository:
    """users / login_history 数据访问（含设备管理按 device_token 分组派生）。"""

    def __init__(self, database_path: DatabasePath = DATABASE_PATH):
        self.database_path = normalise_database_path(database_path)
        self._connection: sqlite3.Connection | None = None
        self._closed = False
        if self.database_path == ":memory:":
            self._connection = self._get_connection()
            try:
                initialize_connection(self._connection)
            except Exception:
                self._connection.close()
                self._connection = None
                raise
        else:
            self.database_path = initialize_database(self.database_path)

    def _get_connection(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("repository is closed")
        if self._connection is not None:
            return self._connection
        return get_connection(self.database_path)

    def _close_operation_connection(self, connection: sqlite3.Connection) -> None:
        if connection is not self._connection:
            connection.close()

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        self._closed = True

    def __enter__(self) -> "UserRepository":
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    # ---------- users CRUD ----------

    def create_user(
        self,
        username: str,
        password: str,
        nickname: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        created_at: str | None = None,
    ) -> int:
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO users (username, password, nickname, email, phone, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        username,
                        password,
                        nickname,
                        email,
                        phone,
                        created_at,
                        created_at,
                    ),
                )
                return int(cursor.lastrowid)
        finally:
            self._close_operation_connection(connection)

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close_operation_connection(connection)

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close_operation_connection(connection)

    def update_profile(
        self,
        user_id: int,
        *,
        nickname: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        two_factor_enabled: bool | None = None,
        avatar_path: str | None = None,
        updated_at: str,
    ) -> bool:
        connection = self._get_connection()
        try:
            sets: list[str] = []
            params: list[Any] = []
            if nickname is not None:
                sets.append("nickname = ?")
                params.append(nickname)
            if email is not None:
                sets.append("email = ?")
                params.append(email)
            if phone is not None:
                sets.append("phone = ?")
                params.append(phone)
            if two_factor_enabled is not None:
                sets.append("two_factor_enabled = ?")
                params.append(int(two_factor_enabled))
            if avatar_path is not None:
                sets.append("avatar_path = ?")
                params.append(avatar_path)
            if not sets:
                return False
            sets.append("updated_at = ?")
            params.append(updated_at)
            params.append(user_id)
            with connection:
                cursor = connection.execute(
                    f"UPDATE users SET {', '.join(sets)} WHERE id = ?", params
                )
                return cursor.rowcount > 0
        finally:
            self._close_operation_connection(connection)

    def update_password(self, user_id: int, password: str, updated_at: str) -> bool:
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute(
                    "UPDATE users SET password = ?, updated_at = ? WHERE id = ?",
                    (password, updated_at, user_id),
                )
                return cursor.rowcount > 0
        finally:
            self._close_operation_connection(connection)

    def touch_last_login(self, user_id: int, login_at: str) -> None:
        connection = self._get_connection()
        try:
            with connection:
                connection.execute(
                    "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
                    (login_at, login_at, user_id),
                )
        finally:
            self._close_operation_connection(connection)

    # ---------- login_history ----------

    def add_login_record(
        self,
        *,
        user_id: int,
        login_at: str,
        status: str,
        device_token: str,
        device_name: str,
        device_os: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
        ip_location: str | None = None,
    ) -> int:
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO login_history (
                        user_id, login_at, status, device_token, device_name,
                        device_os, user_agent, ip_address, ip_location
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        login_at,
                        status,
                        device_token,
                        device_name,
                        device_os,
                        user_agent,
                        ip_address,
                        ip_location,
                    ),
                )
                return int(cursor.lastrowid)
        finally:
            self._close_operation_connection(connection)

    def rename_device(self, user_id: int, device_token: str, device_name: str) -> int:
        """统一该设备全部登录历史 device_name（登录后调用：切换语言后历史语言一致）。"""
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute(
                    "UPDATE login_history SET device_name = ? WHERE user_id = ? AND device_token = ?",
                    (device_name, user_id, device_token),
                )
                return cursor.rowcount
        finally:
            self._close_operation_connection(connection)

    def get_login_history(
        self,
        user_id: int,
        limit: int = 5,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        connection = self._get_connection()
        try:
            rows = connection.execute(
                """
                SELECT * FROM login_history
                WHERE user_id = ?
                ORDER BY login_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (user_id, limit, offset),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            self._close_operation_connection(connection)

    def count_login_history(self, user_id: int) -> int:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT COUNT(*) AS c FROM login_history WHERE user_id = ?", (user_id,)
            ).fetchone()
            return int(row["c"])
        finally:
            self._close_operation_connection(connection)

    # ---------- 设备管理（按 device_token 分组派生） ----------

    def list_devices(self, user_id: int) -> list[dict[str, Any]]:
        """设备列表：按 device_token 分组（同设备仅一条），device_name/device_os 取最新登录。"""
        connection = self._get_connection()
        try:
            rows = connection.execute(
                """
                SELECT
                    lh.device_token,
                    (SELECT device_name FROM login_history
                     WHERE user_id = lh.user_id AND device_token = lh.device_token
                     ORDER BY login_at DESC, id DESC LIMIT 1) AS device_name,
                    (SELECT device_os FROM login_history
                     WHERE user_id = lh.user_id AND device_token = lh.device_token
                     ORDER BY login_at DESC, id DESC LIMIT 1) AS device_os,
                    MAX(lh.login_at) AS last_active,
                    MAX(lh.ip_location) AS ip_location,
                    MAX(CASE WHEN lh.revoked_at IS NULL THEN 0 ELSE 1 END) AS revoked
                FROM login_history lh
                WHERE lh.user_id = ?
                GROUP BY lh.device_token
                ORDER BY last_active DESC
                """,
                (user_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            self._close_operation_connection(connection)

    def is_device_current(self, user_id: int, device_token: str) -> bool:
        """当前会话设备 = 该 token 最新一条且未被吊销的登录。"""
        connection = self._get_connection()
        try:
            row = connection.execute(
                """
                SELECT device_token, revoked_at FROM login_history
                WHERE user_id = ? AND device_token = ?
                ORDER BY login_at DESC, id DESC LIMIT 1
                """,
                (user_id, device_token),
            ).fetchone()
            return row is not None and row["revoked_at"] is None
        finally:
            self._close_operation_connection(connection)

    def is_device_revoked(self, user_id: int, device_token: str) -> bool:
        """该设备 token 最新一条登录是否已被吊销（A-02 登录拦截；无历史 = 允许）。"""
        connection = self._get_connection()
        try:
            row = connection.execute(
                """
                SELECT revoked_at FROM login_history
                WHERE user_id = ? AND device_token = ?
                ORDER BY login_at DESC, id DESC LIMIT 1
                """,
                (user_id, device_token),
            ).fetchone()
            return row is not None and row["revoked_at"] is not None
        finally:
            self._close_operation_connection(connection)

    def revoke_device(self, user_id: int, device_token: str, revoked_at: str) -> int:
        """踢设备下线：将该 token 全部未吊销行写 revoked_at。返回受影响行数。"""
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute(
                    """
                    UPDATE login_history SET revoked_at = ?
                    WHERE user_id = ? AND device_token = ? AND revoked_at IS NULL
                    """,
                    (revoked_at, user_id, device_token),
                )
                return cursor.rowcount
        finally:
            self._close_operation_connection(connection)

    def revoke_all_devices(self, user_id: int, revoked_at: str) -> int:
        """改密后吊销该用户全部设备（下次这些设备 token 登录被拒）。返回受影响行数。"""
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute(
                    """
                    UPDATE login_history SET revoked_at = ?
                    WHERE user_id = ? AND revoked_at IS NULL
                    """,
                    (revoked_at, user_id),
                )
                return cursor.rowcount
        finally:
            self._close_operation_connection(connection)

    # ---------- 个人 mini 指标（D-1：运行时聚合） ----------

    def profile_metrics(self, user_id: int) -> dict[str, int]:
        """累计识别 / 上传批次 / 报告导出 / 活跃天数（聚合查询，不落列）。"""
        connection = self._get_connection()
        try:
            row = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM recognition_records WHERE user_id = ?) AS total_records,
                    (SELECT COUNT(*) FROM recognition_sessions
                     WHERE user_id = ? AND source_type = 'upload') AS upload_batches,
                    (SELECT COUNT(DISTINCT DATE(login_at)) FROM login_history WHERE user_id = ?) AS active_days,
                    (SELECT COUNT(*) FROM system_logs WHERE user_id = ? AND action = 'export_csv') AS report_exports
                """,
                (user_id, user_id, user_id, user_id),
            ).fetchone()
            return dict(row)
        finally:
            self._close_operation_connection(connection)
