"""训练任务仓库（training_tasks 表，G-01~G-03）。

阶段 2 已建 training_tasks 表；本仓库提供任务行 CRUD + 状态回填。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

try:
    from config import DATABASE_PATH
except ModuleNotFoundError:
    from ..config import DATABASE_PATH

try:
    from repositories.database import (
        DatabasePath,
        get_connection,
        initialize_database,
    )
except ModuleNotFoundError:
    from .database import (
        DatabasePath,
        get_connection,
        initialize_database,
    )


class TrainingRepository:
    def __init__(self, database_path: DatabasePath = DATABASE_PATH):
        self.database_path = initialize_database(database_path)
        self._connection: sqlite3.Connection | None = None
        self._closed = False

    def _get_connection(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("repository is closed")
        if self._connection is None:
            self._connection = get_connection(self.database_path)
        return self._connection

    def _close_operation_connection(self, connection: sqlite3.Connection) -> None:
        if connection is not self._connection:
            connection.close()

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        self._closed = True

    def __enter__(self) -> "TrainingRepository":
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    def create_task(
        self,
        user_id: int,
        base_model: str,
        epochs: int,
        imgsz: int,
        batch: int,
        data_yaml: str,
        device: str | None = None,
        created_at: str | None = None,
    ) -> int:
        """创建训练任务（status='queued', progress=0）。"""
        created_at = created_at or datetime.now(timezone.utc).isoformat()
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO training_tasks (
                        user_id, status, base_model, epochs, imgsz, batch,
                        data_yaml, device, progress, created_at
                    ) VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (user_id, base_model, epochs, imgsz, batch, data_yaml, device, created_at),
                )
                return int(cursor.lastrowid)
        finally:
            self._close_operation_connection(connection)

    def update_task(
        self,
        task_id: int,
        *,
        status: str | None = None,
        progress: float | None = None,
        current_epoch: int | None = None,
        total_epochs: int | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        error_message: str | None = None,
        result_summary: str | None = None,
    ) -> None:
        assignments: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("status", status),
            ("progress", progress),
            ("current_epoch", current_epoch),
            ("total_epochs", total_epochs),
            ("started_at", started_at),
            ("completed_at", completed_at),
            ("error_message", error_message),
            ("result_summary", result_summary),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        if not assignments:
            return
        params.append(task_id)
        connection = self._get_connection()
        try:
            with connection:
                connection.execute(
                    f"UPDATE training_tasks SET {', '.join(assignments)} WHERE id = ?",
                    params,
                )
        finally:
            self._close_operation_connection(connection)

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT * FROM training_tasks WHERE id = ?", (task_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close_operation_connection(connection)

    def get_latest(self, user_id: int) -> dict[str, Any] | None:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT * FROM training_tasks WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close_operation_connection(connection)

    def has_running(self, user_id: int) -> bool:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT id FROM training_tasks WHERE user_id = ? AND status IN ('queued','running') LIMIT 1",
                (user_id,),
            ).fetchone()
            return row is not None
        finally:
            self._close_operation_connection(connection)

    def list_by_user(
        self,
        user_id: int,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        connection = self._get_connection()
        try:
            total = int(connection.execute(
                "SELECT COUNT(*) AS count FROM training_tasks WHERE user_id = ?",
                (user_id,),
            ).fetchone()["count"])
            rows = connection.execute(
                """
                SELECT * FROM training_tasks WHERE user_id = ?
                ORDER BY id DESC LIMIT ? OFFSET ?
                """,
                (user_id, size, (page - 1) * size),
            ).fetchall()
            return [dict(row) for row in rows], total
        finally:
            self._close_operation_connection(connection)
