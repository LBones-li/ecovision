"""SQLite repository for recognition records and detection details."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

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

if TYPE_CHECKING:
    try:
        from services.recognition_service import RecognitionRecord
    except ModuleNotFoundError:
        from ..services.recognition_service import RecognitionRecord


LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARN", "ERROR"})


class RecognitionRepository:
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

    def __enter__(self) -> "RecognitionRepository":
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    def _insert_record(
        self,
        connection: sqlite3.Connection,
        record: "RecognitionRecord",
    ) -> int:
        cursor = connection.execute(
            """
            INSERT INTO recognition_records (
                source_type, source_name, backend, model_version,
                device, inference_time_ms, created_at,
                user_id, session_id, run_device, confidence, status,
                remark, source_image_path, annotated_image_path, thumbnail_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.source_type,
                record.source_name,
                record.backend,
                record.model_version,
                record.device,
                record.inference_time_ms,
                record.created_at,
                record.user_id,
                record.session_id,
                record.run_device,
                record.confidence,
                record.status or "normal",
                record.remark,
                record.source_image_path,
                record.annotated_image_path,
                record.thumbnail_path,
            ),
        )
        record_id = int(cursor.lastrowid)
        connection.executemany(
            """
            INSERT INTO recognition_detections (
                record_id, class_id, class_name, confidence,
                x1, y1, x2, y2, area, material, material_confidence
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    record_id,
                    detection.class_id,
                    detection.class_name,
                    detection.confidence,
                    detection.box[0],
                    detection.box[1],
                    detection.box[2],
                    detection.box[3],
                    detection.area,
                    detection.material,
                    detection.material_confidence,
                )
                for detection in record.detections
            ],
        )
        return record_id

    def _insert_log(
        self,
        connection: sqlite3.Connection,
        created_at: str,
        level: str,
        module: str,
        message: str,
    ) -> int:
        if level not in LOG_LEVELS:
            raise ValueError("level must be DEBUG, INFO, WARN, or ERROR")
        if not module or not message:
            raise ValueError("module and message must not be empty")
        cursor = connection.execute(
            """
            INSERT INTO system_logs (created_at, level, module, message)
            VALUES (?, ?, ?, ?)
            """,
            (created_at, level, module, message),
        )
        return int(cursor.lastrowid)

    def create_record(self, record: "RecognitionRecord") -> int:
        connection = self._get_connection()
        try:
            with connection:
                return self._insert_record(connection, record)
        finally:
            self._close_operation_connection(connection)

    def create_record_with_log(
        self,
        record: "RecognitionRecord",
        log_created_at: str,
        level: str,
        module: str,
        message: str,
    ) -> int:
        """Atomically persist one recognition record and its audit event."""
        connection = self._get_connection()
        try:
            with connection:
                record_id = self._insert_record(connection, record)
                self._insert_log(connection, log_created_at, level, module, message)
                return record_id
        finally:
            self._close_operation_connection(connection)

    def get_record(self, record_id: int) -> dict[str, Any] | None:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT * FROM recognition_records WHERE id = ?",
                (record_id,),
            ).fetchone()
            if row is None:
                return None
            return self._record_dict(connection, row)
        finally:
            self._close_operation_connection(connection)

    def get_recent_records(
        self,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[dict[str, Any]]:
        if limit <= 0:
            raise ValueError("limit must be greater than zero")
        where, params = self._time_filter(None, None, alias="r", user_id=user_id)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"""
                SELECT * FROM recognition_records AS r
                {where}
                ORDER BY julianday(r.created_at) DESC, r.id DESC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
            return [self._record_dict(connection, row) for row in rows]
        finally:
            self._close_operation_connection(connection)

    def get_records(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int = 1000,
        user_id: int | None = None,
        source_type: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
        sort_by: str = "time",
        order: str = "desc",
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """记录列表（D-01）：时间/用户/来源/状态/关键词筛选 + 排序 + 分页；JOIN sessions 带 session_code。"""
        if limit <= 0:
            raise ValueError("limit must be greater than zero")
        where, params = self._record_filter(
            start_time, end_time, alias="r", user_id=user_id,
            source_type=source_type, status=status, keyword=keyword,
        )
        order_sql = self._record_order(sort_by, order)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"""
                SELECT r.*, s.session_code AS session_code
                FROM recognition_records AS r
                LEFT JOIN recognition_sessions AS s ON s.id = r.session_id
                {where}
                {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
            return [self._record_dict(connection, row) for row in rows]
        finally:
            self._close_operation_connection(connection)

    def query_records(
        self,
        *,
        page: int = 1,
        size: int = 20,
        start_time: str | None = None,
        end_time: str | None = None,
        user_id: int | None = None,
        source_type: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
        sort_by: str = "time",
        order: str = "desc",
    ) -> tuple[list[dict[str, Any]], int]:
        """分页查询记录（D-01）：返回 (items, total)。"""
        total = self.count_records(
            start_time=start_time, end_time=end_time, user_id=user_id,
            source_type=source_type, status=status, keyword=keyword,
        )
        items = self.get_records(
            start_time=start_time, end_time=end_time, limit=size, offset=(page - 1) * size,
            user_id=user_id, source_type=source_type, status=status, keyword=keyword,
            sort_by=sort_by, order=order,
        )
        return items, total

    def get_records_by_session(
        self,
        session_id: int,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        """会话子记录（E-02）。"""
        if limit <= 0:
            raise ValueError("limit must be greater than zero")
        connection = self._get_connection()
        try:
            rows = connection.execute(
                """
                SELECT r.*, s.session_code AS session_code
                FROM recognition_records AS r
                LEFT JOIN recognition_sessions AS s ON s.id = r.session_id
                WHERE r.session_id = ?
                ORDER BY julianday(r.created_at) DESC, r.id DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
            return [self._record_dict(connection, row) for row in rows]
        finally:
            self._close_operation_connection(connection)

    def update_record_paths(
        self,
        record_id: int,
        *,
        source_image_path: str | None = None,
        annotated_image_path: str | None = None,
        thumbnail_path: str | None = None,
    ) -> None:
        """落盘后回填识别记录图片路径（M-01 配套）。"""
        assignments: list[str] = []
        params: list[str] = []
        for column, value in (
            ("source_image_path", source_image_path),
            ("annotated_image_path", annotated_image_path),
            ("thumbnail_path", thumbnail_path),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        if not assignments:
            return
        params.append(record_id)
        connection = self._get_connection()
        try:
            with connection:
                connection.execute(
                    f"UPDATE recognition_records SET {', '.join(assignments)} WHERE id = ?",
                    params,
                )
        finally:
            self._close_operation_connection(connection)

    def delete_record(self, record_id: int) -> bool:
        """删除记录（D-03）：级联删 detections + 回填会话 actual_count（事务原子）。"""
        connection = self._get_connection()
        try:
            with connection:
                row = connection.execute(
                    "SELECT session_id FROM recognition_records WHERE id = ?", (record_id,)
                ).fetchone()
                if row is None:
                    return False
                session_id = row["session_id"]
                connection.execute("DELETE FROM recognition_records WHERE id = ?", (record_id,))
                if session_id is not None:
                    count = connection.execute(
                        "SELECT COUNT(*) AS count FROM recognition_records WHERE session_id = ?",
                        (session_id,),
                    ).fetchone()["count"]
                    connection.execute(
                        "UPDATE recognition_sessions SET actual_count = ? WHERE id = ?",
                        (int(count), session_id),
                    )
                return True
        finally:
            self._close_operation_connection(connection)

    def count_by_class(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        user_id: int | None = None,
    ) -> dict[str, int]:
        where, params = self._time_filter(start_time, end_time, user_id=user_id)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"""
                SELECT d.class_name, COUNT(*) AS count
                FROM recognition_detections AS d
                JOIN recognition_records AS r ON r.id = d.record_id
                {where}
                GROUP BY d.class_name
                ORDER BY count DESC, d.class_name ASC
                """,
                params,
            ).fetchall()
            return {str(row["class_name"]): int(row["count"]) for row in rows}
        finally:
            self._close_operation_connection(connection)

    def count_by_time_range(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        timezone_offset_minutes: int = 0,
        user_id: int | None = None,
    ) -> list[dict[str, Any]]:
        modifier = self._sqlite_timezone_modifier(timezone_offset_minutes)
        where, filter_params = self._time_filter(start_time, end_time, alias="r", user_id=user_id)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"""
                SELECT date(r.created_at, ?) AS period, COUNT(*) AS count
                FROM recognition_records AS r
                {where}
                GROUP BY period
                ORDER BY period ASC
                """,
                [modifier, *filter_params],
            ).fetchall()
            return [
                {"period": str(row["period"]), "count": int(row["count"])}
                for row in rows
            ]
        finally:
            self._close_operation_connection(connection)

    def count_records(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        user_id: int | None = None,
        source_type: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
    ) -> int:
        where, params = self._record_filter(
            start_time, end_time, alias="r", user_id=user_id,
            source_type=source_type, status=status, keyword=keyword,
        )
        connection = self._get_connection()
        try:
            row = connection.execute(
                f"""
                SELECT COUNT(*) AS count
                FROM recognition_records AS r
                LEFT JOIN recognition_sessions AS s ON s.id = r.session_id
                {where}
                """,
                params,
            ).fetchone()
            return int(row["count"])
        finally:
            self._close_operation_connection(connection)

    def source_distribution(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        user_id: int | None = None,
    ) -> dict[str, int]:
        """来源分布（D-04）：{source_type: count}。"""
        where, params = self._time_filter(start_time, end_time, alias="r", user_id=user_id)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"SELECT r.source_type, COUNT(*) AS count FROM recognition_records AS r {where} GROUP BY r.source_type",
                params,
            ).fetchall()
            return {str(row["source_type"]): int(row["count"]) for row in rows}
        finally:
            self._close_operation_connection(connection)

    def status_counts(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        user_id: int | None = None,
    ) -> dict[str, int]:
        """状态分布（D-04）：{status: count}。"""
        where, params = self._time_filter(start_time, end_time, alias="r", user_id=user_id)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"SELECT r.status, COUNT(*) AS count FROM recognition_records AS r {where} GROUP BY r.status",
                params,
            ).fetchall()
            return {str(row["status"]): int(row["count"]) for row in rows}
        finally:
            self._close_operation_connection(connection)

    def avg_inference_time(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        source_type: str | None = None,
        user_id: int | None = None,
    ) -> float | None:
        """识别记录平均推理耗时（F-02 kpi.realtime_avg_ms）。"""
        clauses: list[str] = []
        params: list[str | int] = []
        if start_time is not None:
            clauses.append("julianday(created_at) >= julianday(?)")
            params.append(start_time)
        if end_time is not None:
            clauses.append("julianday(created_at) < julianday(?)")
            params.append(end_time)
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        connection = self._get_connection()
        try:
            row = connection.execute(
                f"SELECT AVG(inference_time_ms) AS avg_ms FROM recognition_records {where}",
                params,
            ).fetchone()
            return None if row["avg_ms"] is None else float(row["avg_ms"])
        finally:
            self._close_operation_connection(connection)

    def average_confidence(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        user_id: int | None = None,
    ) -> float | None:
        where, params = self._time_filter(start_time, end_time, alias="r", user_id=user_id)
        connection = self._get_connection()
        try:
            row = connection.execute(
                f"""
                SELECT AVG(d.confidence) AS average
                FROM recognition_detections AS d
                JOIN recognition_records AS r ON r.id = d.record_id
                {where}
                """,
                params,
            ).fetchone()
            return None if row["average"] is None else float(row["average"])
        finally:
            self._close_operation_connection(connection)

    def count_by_hour(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        timezone_offset_minutes: int = 0,
        user_id: int | None = None,
    ) -> list[dict[str, Any]]:
        modifier = self._sqlite_timezone_modifier(timezone_offset_minutes)
        where, filter_params = self._time_filter(start_time, end_time, alias="r", user_id=user_id)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"""
                SELECT strftime('%H', r.created_at, ?) AS period, COUNT(*) AS count
                FROM recognition_records AS r
                {where}
                GROUP BY period
                ORDER BY period ASC
                """,
                [modifier, *filter_params],
            ).fetchall()
            return [
                {"period": str(row["period"]), "count": int(row["count"])}
                for row in rows
            ]
        finally:
            self._close_operation_connection(connection)

    def count_by_hour_class(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        timezone_offset_minutes: int = 480,
        user_id: int | None = None,
    ) -> dict[str, dict[str, int]]:
        """按小时 + 类别分组（F-01 today_hourly_classes；返回 {hour: {class: count}}）。"""
        modifier = self._sqlite_timezone_modifier(timezone_offset_minutes)
        where, params = self._time_filter(start_time, end_time, alias="r", user_id=user_id)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"""
                SELECT strftime('%H', r.created_at, ?) AS hour,
                       d.class_name AS class_name,
                       COUNT(*) AS count
                FROM recognition_detections AS d
                JOIN recognition_records AS r ON r.id = d.record_id
                {where}
                GROUP BY hour, d.class_name
                ORDER BY hour ASC, d.class_name ASC
                """,
                [modifier, *params],
            ).fetchall()
            result: dict[str, dict[str, int]] = {}
            for row in rows:
                hour = str(row["hour"])
                result.setdefault(hour, {})[str(row["class_name"])] = int(row["count"])
            return result
        finally:
            self._close_operation_connection(connection)

    # ---------- 会话（recognition_sessions，C-04/C-05 用）----------

    def create_session(
        self,
        user_id: int,
        source_type: str,
        run_device: str | None,
        target_count: int,
        started_at: str,
        created_at: str | None = None,
    ) -> int:
        """创建会话（status='active'，actual/failed=0，progress=0）。返回 session_id。"""
        connection = self._get_connection()
        try:
            with connection:
                if created_at is None:
                    created_at = started_at
                code = self._generate_session_code(connection, source_type, started_at)
                cursor = connection.execute(
                    """
                    INSERT INTO recognition_sessions (
                        session_code, user_id, source_type, status, run_device,
                        started_at, target_count, actual_count, failed_count, progress, created_at
                    ) VALUES (?, ?, ?, 'active', ?, ?, ?, 0, 0, 0, ?)
                    """,
                    (code, user_id, source_type, run_device, started_at, target_count, created_at),
                )
                return int(cursor.lastrowid)
        finally:
            self._close_operation_connection(connection)

    def get_session(self, session_id: int) -> dict[str, Any] | None:
        connection = self._get_connection()
        try:
            row = connection.execute(
                "SELECT * FROM recognition_sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close_operation_connection(connection)

    def count_sessions(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        source_type: str | None = None,
        user_id: int | None = None,
    ) -> int:
        """会话计数（F-02 kpi.realtime_sessions_today / upload_batches_today）。"""
        clauses: list[str] = []
        params: list[str | int] = []
        if start_time is not None:
            clauses.append("julianday(started_at) >= julianday(?)")
            params.append(start_time)
        if end_time is not None:
            clauses.append("julianday(started_at) < julianday(?)")
            params.append(end_time)
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        connection = self._get_connection()
        try:
            row = connection.execute(
                f"SELECT COUNT(*) AS count FROM recognition_sessions {where}", params,
            ).fetchone()
            return int(row["count"])
        finally:
            self._close_operation_connection(connection)

    def avg_session_target(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        source_type: str | None = None,
        user_id: int | None = None,
    ) -> float | None:
        """会话平均 target_count（F-02 kpi.avg_targets_per_batch）。"""
        clauses: list[str] = []
        params: list[str | int] = []
        if start_time is not None:
            clauses.append("julianday(started_at) >= julianday(?)")
            params.append(start_time)
        if end_time is not None:
            clauses.append("julianday(started_at) < julianday(?)")
            params.append(end_time)
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        connection = self._get_connection()
        try:
            row = connection.execute(
                f"SELECT AVG(target_count) AS avg_target FROM recognition_sessions {where}",
                params,
            ).fetchone()
            return None if row["avg_target"] is None else float(row["avg_target"])
        finally:
            self._close_operation_connection(connection)

    def list_sessions(
        self,
        source_type: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
        page: int = 1,
        size: int = 20,
        user_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """会话列表（E-01）：来源/状态/编号筛选 + user_id 归属 + 分页 → (items, total)。"""
        clauses: list[str] = []
        params: list[str | int] = []
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if keyword:
            clauses.append("session_code LIKE ?")
            params.append(f"%{keyword}%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        connection = self._get_connection()
        try:
            total = int(connection.execute(
                f"SELECT COUNT(*) AS count FROM recognition_sessions {where}", params,
            ).fetchone()["count"])
            rows = connection.execute(
                f"""
                SELECT * FROM recognition_sessions
                {where}
                ORDER BY julianday(started_at) DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                [*params, size, (page - 1) * size],
            ).fetchall()
            return [dict(row) for row in rows], total
        finally:
            self._close_operation_connection(connection)

    def active_realtime_session_exists(self, user_id: int) -> int | None:
        """进行中的实时会话 id（C-04 唯一性检查；无则 None）。"""
        connection = self._get_connection()
        try:
            row = connection.execute(
                """
                SELECT id FROM recognition_sessions
                WHERE user_id = ? AND source_type = 'realtime' AND status = 'active'
                ORDER BY id DESC LIMIT 1
                """,
                (user_id,),
            ).fetchone()
            return int(row["id"]) if row else None
        finally:
            self._close_operation_connection(connection)

    def update_session(
        self,
        session_id: int,
        *,
        status: str | None = None,
        ended_at: str | None = None,
        duration_seconds: float | None = None,
        actual_count: int | None = None,
        failed_count: int | None = None,
        avg_confidence: float | None = None,
        top_class: str | None = None,
        progress: int | None = None,
        error_message: str | None = None,
    ) -> None:
        """通用会话更新（仅更新非 None 字段）。"""
        assignments: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("status", status),
            ("ended_at", ended_at),
            ("duration_seconds", duration_seconds),
            ("actual_count", actual_count),
            ("failed_count", failed_count),
            ("avg_confidence", avg_confidence),
            ("top_class", top_class),
            ("progress", progress),
            ("error_message", error_message),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        if not assignments:
            return
        params.append(session_id)
        connection = self._get_connection()
        try:
            with connection:
                connection.execute(
                    f"UPDATE recognition_sessions SET {', '.join(assignments)} WHERE id = ?",
                    params,
                )
        finally:
            self._close_operation_connection(connection)

    def increment_session(
        self,
        session_id: int,
        confidence: float | None,
        top_class: str | None,
    ) -> None:
        """识别落库后联动：actual_count+1、avg_confidence 加权、top_class 累计最多、progress 推进。"""
        connection = self._get_connection()
        try:
            with connection:
                row = connection.execute(
                    "SELECT actual_count, avg_confidence, top_class, target_count FROM recognition_sessions WHERE id = ?",
                    (session_id,),
                ).fetchone()
                if row is None:
                    return
                current_count = int(row["actual_count"])
                new_count = current_count + 1
                old_avg = row["avg_confidence"]
                if old_avg is not None and confidence is not None:
                    new_avg = (float(old_avg) * current_count + confidence) / new_count
                else:
                    new_avg = confidence if confidence is not None else old_avg
                new_top = top_class if top_class else row["top_class"]
                progress = min(100, int(new_count * 100 // max(1, int(row["target_count"]))))
                connection.execute(
                    """
                    UPDATE recognition_sessions
                    SET actual_count = ?, avg_confidence = ?, top_class = ?, progress = ?
                    WHERE id = ?
                    """,
                    (new_count, new_avg, new_top, progress, session_id),
                )
        finally:
            self._close_operation_connection(connection)

    @staticmethod
    def _generate_session_code(
        connection: sqlite3.Connection,
        source_type: str,
        started_at: str,
    ) -> str:
        """会话码：realtime `S{YYYYMMDD}_{HHMM}_{i}`，upload `S{YYYYMMDD}_U{HHMM}_{i}`；i=当天序号。"""
        dt = datetime.fromisoformat(started_at)
        date_str = dt.strftime("%Y%m%d")
        time_str = dt.strftime("%H%M")
        prefix = f"S{date_str}_U{time_str}_" if source_type == "upload" else f"S{date_str}_{time_str}_"
        row = connection.execute(
            "SELECT MAX(CAST(SUBSTR(session_code, ?) AS INTEGER)) AS max_i "
            "FROM recognition_sessions WHERE session_code LIKE ?",
            (len(prefix) + 1, prefix + "%"),
        ).fetchone()
        index = int(row["max_i"]) + 1 if row["max_i"] is not None else 1
        return f"{prefix}{index}"

    def create_log(
        self,
        created_at: str,
        level: str,
        module: str,
        message: str,
    ) -> int:
        connection = self._get_connection()
        try:
            with connection:
                return self._insert_log(
                    connection, created_at, level, module, message
                )
        finally:
            self._close_operation_connection(connection)

    def get_logs(
        self,
        level: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int = 100,
        offset: int = 0,
        type_: str | None = None,
        user_id: int | None = None,
        op_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """日志列表（J-01/L-03）：type/user_id/op_type 过滤 + 分页。"""
        if limit <= 0:
            raise ValueError("limit must be greater than zero")
        if level is not None and level not in LOG_LEVELS:
            raise ValueError("level must be DEBUG, INFO, WARN, or ERROR")
        clauses: list[str] = []
        params: list[str | int] = []
        if level is not None:
            clauses.append("level = ?")
            params.append(level)
        if start_time is not None:
            clauses.append("julianday(created_at) >= julianday(?)")
            params.append(start_time)
        if end_time is not None:
            clauses.append("julianday(created_at) < julianday(?)")
            params.append(end_time)
        if type_ is not None:
            clauses.append("type = ?")
            params.append(type_)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        if op_type is not None:
            clauses.append("op_type = ?")
            params.append(op_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.extend([limit, offset])
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"""
                SELECT id, created_at, level, module, message, type, user_id, op_type, action, ip_address
                FROM system_logs
                {where}
                ORDER BY julianday(created_at) DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            self._close_operation_connection(connection)

    def count_logs_filtered(
        self,
        level: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        type_: str | None = None,
        user_id: int | None = None,
        op_type: str | None = None,
    ) -> int:
        """日志计数（J-01/L-03 分页 total）。"""
        clauses: list[str] = []
        params: list[str | int] = []
        if level is not None:
            clauses.append("level = ?")
            params.append(level)
        if start_time is not None:
            clauses.append("julianday(created_at) >= julianday(?)")
            params.append(start_time)
        if end_time is not None:
            clauses.append("julianday(created_at) < julianday(?)")
            params.append(end_time)
        if type_ is not None:
            clauses.append("type = ?")
            params.append(type_)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        if op_type is not None:
            clauses.append("op_type = ?")
            params.append(op_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        connection = self._get_connection()
        try:
            row = connection.execute(
                f"SELECT COUNT(*) AS count FROM system_logs {where}", params,
            ).fetchone()
            return int(row["count"])
        finally:
            self._close_operation_connection(connection)

    def create_operation_log(
        self,
        user_id: int,
        op_type: str,
        action: str,
        message: str,
        ip_address: str | None = None,
        created_at: str | None = None,
    ) -> int:
        """写操作日志（type='operation'，L-02/B-02/B-03/B-05 审计）。"""
        created_at = created_at or datetime.now(timezone.utc).isoformat()
        connection = self._get_connection()
        try:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO system_logs (
                        created_at, level, module, message, type, user_id, op_type, action, ip_address
                    ) VALUES (?, 'INFO', 'operation', ?, 'operation', ?, ?, ?, ?)
                    """,
                    (created_at, message, user_id, op_type, action, ip_address),
                )
                return int(cursor.lastrowid)
        finally:
            self._close_operation_connection(connection)

    def count_logs(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        type_: str = "system",
    ) -> int:
        where, params = self._log_type_filter(start_time, end_time, type_)
        connection = self._get_connection()
        try:
            row = connection.execute(
                f"SELECT COUNT(*) AS count FROM system_logs {where}",
                params,
            ).fetchone()
            return int(row["count"])
        finally:
            self._close_operation_connection(connection)

    def count_logs_by_level(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        type_: str = "system",
    ) -> dict[str, int]:
        where, params = self._log_type_filter(start_time, end_time, type_)
        connection = self._get_connection()
        try:
            rows = connection.execute(
                f"""
                SELECT level, COUNT(*) AS count
                FROM system_logs
                {where}
                GROUP BY level
                """,
                params,
            ).fetchall()
            return {str(row["level"]): int(row["count"]) for row in rows}
        finally:
            self._close_operation_connection(connection)

    @staticmethod
    def _log_type_filter(
        start_time: str | None,
        end_time: str | None,
        type_: str,
    ) -> tuple[str, list[str]]:
        clauses = ["type = ?"]
        params: list[str] = [type_]
        if start_time is not None:
            clauses.append("julianday(created_at) >= julianday(?)")
            params.append(start_time)
        if end_time is not None:
            clauses.append("julianday(created_at) < julianday(?)")
            params.append(end_time)
        return "WHERE " + " AND ".join(clauses), params

    @staticmethod
    def _sqlite_timezone_modifier(offset_minutes: int) -> str:
        if not isinstance(offset_minutes, int) or isinstance(offset_minutes, bool):
            raise ValueError("timezone_offset_minutes must be an integer")
        if not -24 * 60 <= offset_minutes <= 24 * 60:
            raise ValueError("timezone_offset_minutes is out of range")
        sign = "+" if offset_minutes >= 0 else "-"
        absolute = abs(offset_minutes)
        return f"{sign}{absolute // 60:02d}:{absolute % 60:02d}"

    @staticmethod
    def _time_filter(
        start_time: str | None,
        end_time: str | None,
        alias: str = "r",
        user_id: int | None = None,
    ) -> tuple[str, list[str]]:
        clauses = []
        params: list[str] = []
        if start_time is not None:
            clauses.append(f"julianday({alias}.created_at) >= julianday(?)")
            params.append(start_time)
        if end_time is not None:
            clauses.append(f"julianday({alias}.created_at) < julianday(?)")
            params.append(end_time)
        if user_id is not None:
            clauses.append(f"{alias}.user_id = ?")
            params.append(str(user_id))
        if not clauses:
            return "", params
        return "WHERE " + " AND ".join(clauses), params

    @staticmethod
    def _record_filter(
        start_time: str | None,
        end_time: str | None,
        alias: str = "r",
        user_id: int | None = None,
        source_type: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
    ) -> tuple[str, list[str]]:
        """记录筛选 WHERE（D-01）：时间/用户/来源/状态/关键词。

        keyword 跨 source_name/remark/session_code/class_name（detections EXISTS）；
        依赖 `LEFT JOIN recognition_sessions AS s`（session_code 部分）。
        """
        clauses = []
        params: list[str] = []
        if start_time is not None:
            clauses.append(f"julianday({alias}.created_at) >= julianday(?)")
            params.append(start_time)
        if end_time is not None:
            clauses.append(f"julianday({alias}.created_at) < julianday(?)")
            params.append(end_time)
        if user_id is not None:
            clauses.append(f"{alias}.user_id = ?")
            params.append(str(user_id))
        if source_type is not None:
            clauses.append(f"{alias}.source_type = ?")
            params.append(source_type)
        if status is not None:
            clauses.append(f"{alias}.status = ?")
            params.append(status)
        if keyword:
            kw = f"%{keyword}%"
            clauses.append(
                f"({alias}.source_name LIKE ? OR {alias}.remark LIKE ? "
                f"OR s.session_code LIKE ? OR EXISTS ("
                f"SELECT 1 FROM recognition_detections AS d "
                f"WHERE d.record_id = {alias}.id AND d.class_name LIKE ?))"
            )
            params.extend([kw, kw, kw, kw])
        if not clauses:
            return "", params
        return "WHERE " + " AND ".join(clauses), params

    @staticmethod
    def _record_order(sort_by: str, order: str) -> str:
        column = "r.confidence" if sort_by == "confidence" else "julianday(r.created_at)"
        direction = "ASC" if order == "asc" else "DESC"
        return f"ORDER BY {column} {direction}, r.id DESC"

    @staticmethod
    def _record_dict(connection: Any, row: Any) -> dict[str, Any]:
        detections = connection.execute(
            """
            SELECT class_id, class_name, confidence, x1, y1, x2, y2, area,
                   material, material_confidence
            FROM recognition_detections
            WHERE record_id = ?
            ORDER BY id ASC
            """,
            (row["id"],),
        ).fetchall()
        return {
            "id": int(row["id"]),
            "user_id": row["user_id"],
            "session_id": row["session_id"],
            "session_code": (row["session_code"] if "session_code" in row.keys() else None),
            "source_type": str(row["source_type"]),
            "source_name": row["source_name"],
            "backend": str(row["backend"]),
            "model_version": str(row["model_version"]),
            "device": str(row["device"]),
            "run_device": row["run_device"],
            "inference_time_ms": float(row["inference_time_ms"]),
            "confidence": row["confidence"],
            "status": row["status"],
            "remark": row["remark"],
            "source_image_path": row["source_image_path"],
            "annotated_image_path": row["annotated_image_path"],
            "thumbnail_path": row["thumbnail_path"],
            "created_at": str(row["created_at"]),
            "detections": [
                {
                    "class_id": int(detection["class_id"]),
                    "class_name": str(detection["class_name"]),
                    "confidence": float(detection["confidence"]),
                    "box": [
                        float(detection["x1"]),
                        float(detection["y1"]),
                        float(detection["x2"]),
                        float(detection["y2"]),
                    ],
                    "area": float(detection["area"]),
                    "material": detection["material"],
                    "material_confidence": detection["material_confidence"],
                }
                for detection in detections
            ],
        }
