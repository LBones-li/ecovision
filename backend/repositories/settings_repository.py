"""SQLite repository for settings KV store (阶段 2 · RA-09)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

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


class SettingsRepository:
    """settings 键值对访问（按 value_type 反序列化；session/persist scope）。"""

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

    def __enter__(self) -> "SettingsRepository":
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    @staticmethod
    def _deserialize(value: str, value_type: str) -> Any:
        if value_type == "bool":
            return value in ("true", "1", "True")
        if value_type == "int":
            return int(value)
        if value_type == "float":
            return float(value)
        if value_type == "json":
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value
        return value  # string / enum

    @staticmethod
    def _serialize(value: Any) -> tuple[str, str]:
        if isinstance(value, bool):
            return ("true" if value else "false"), "bool"
        if isinstance(value, int):
            return str(value), "int"
        if isinstance(value, float):
            return str(value), "float"
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False), "json"
        return str(value), "string"

    # ---------- 读 ----------

    def get_all(self) -> dict[str, dict[str, Any]]:
        """返回 {key: {value, value_type, scope, category, description, updated_at}}。"""
        connection = self._get_connection()
        try:
            rows = connection.execute(
                "SELECT * FROM settings ORDER BY key ASC"
            ).fetchall()
            result: dict[str, dict[str, Any]] = {}
            for row in rows:
                item = dict(row)
                item["value"] = self._deserialize(str(item["value"]), str(item["value_type"]))
                result[str(item["key"])] = item
            return result
        finally:
            self._close_operation_connection(connection)

    def get_by_scope(self, scope: str) -> dict[str, dict[str, Any]]:
        connection = self._get_connection()
        try:
            rows = connection.execute(
                "SELECT * FROM settings WHERE scope = ? ORDER BY key ASC", (scope,)
            ).fetchall()
            result: dict[str, dict[str, Any]] = {}
            for row in rows:
                item = dict(row)
                item["value"] = self._deserialize(str(item["value"]), str(item["value_type"]))
                result[str(item["key"])] = item
            return result
        finally:
            self._close_operation_connection(connection)

    def get(self, key: str) -> dict[str, Any] | None:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT * FROM settings WHERE key = ?", (key,)
            ).fetchone()
            if row is None:
                return None
            item = dict(row)
            item["value"] = self._deserialize(str(item["value"]), str(item["value_type"]))
            return item
        finally:
            self._close_operation_connection(connection)

    def get_value(self, key: str, default: Any = None) -> Any:
        item = self.get(key)
        return item["value"] if item else default

    # ---------- 写 ----------

    def upsert(self, key: str, value: Any, *, scope: str | None = None,
               value_type: str | None = None, category: str | None = None,
               description: str | None = None, updated_at: str) -> None:
        serialized, inferred_type = self._serialize(value)
        connection = self._get_connection()
        try:
            with connection:
                existing = connection.execute(
                    "SELECT scope, value_type FROM settings WHERE key = ?", (key,)
                ).fetchone()
                final_scope = scope or (str(existing["scope"]) if existing else "persist")
                final_type = value_type or inferred_type
                connection.execute(
                    """
                    INSERT INTO settings (key, value, scope, value_type, category, description, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        scope = excluded.scope,
                        value_type = excluded.value_type,
                        category = COALESCE(excluded.category, settings.category),
                        description = COALESCE(excluded.description, settings.description),
                        updated_at = excluded.updated_at
                    """,
                    (key, serialized, final_scope, final_type, category, description, updated_at),
                )
        finally:
            self._close_operation_connection(connection)

    def upsert_many(self, values: dict[str, Any], *, updated_at: str) -> int:
        """批量更新设置。返回更新键数。"""
        for key, value in values.items():
            self.upsert(key, value, updated_at=updated_at)
        return len(values)

    def delete(self, key: str) -> bool:
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute("DELETE FROM settings WHERE key = ?", (key,))
                return cursor.rowcount > 0
        finally:
            self._close_operation_connection(connection)
