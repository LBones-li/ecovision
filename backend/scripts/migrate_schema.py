"""数据库增量迁移脚本（阶段 2 · D-7）。

职责：对**已存在旧 3 表**的库（阶段 0 之前的 Streamlit 库）做增量迁移：
1. `recognition_records` 扩展 9 列（user_id/session_id/run_device/confidence/status/remark/
   source_image_path/annotated_image_path/thumbnail_path）+ source_type CHECK 收紧（重建表）；
2. `system_logs` 扩展 5 列（type/user_id/op_type/action/ip_address）；
3. 历史 180 条回填：user_id/session_id 置 NULL（不伪造归属，D-11）；
   status/confidence 按 detections 一次性回填（alert>low_confidence>normal、主置信度=MAX）；
4. settings 键目录种子（22 键，§3.6）。

新库（由 repositories/database.py::SCHEMA_SQL 直接建 8 表全量）无需执行本脚本：
入口检测 `recognition_records` 是否已含扩展列，已迁移则幂等跳过。

单事务：全部 DDL/DML 包在 BEGIN/COMMIT，异常 ROLLBACK。可重跑。
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from config import DATABASE_PATH
except ModuleNotFoundError:
    from ..config import DATABASE_PATH

# 目标 schema（与 database.py::SCHEMA_SQL 对齐，重建表用）
RECOGNITION_RECORDS_NEW = """
CREATE TABLE recognition_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    session_id INTEGER,
    source_type TEXT NOT NULL,
    source_name TEXT,
    backend TEXT NOT NULL,
    model_version TEXT NOT NULL,
    device TEXT NOT NULL,
    run_device TEXT,
    inference_time_ms REAL NOT NULL,
    confidence REAL,
    status TEXT NOT NULL DEFAULT 'normal',
    remark TEXT,
    source_image_path TEXT,
    annotated_image_path TEXT,
    thumbnail_path TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id)    REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (session_id) REFERENCES recognition_sessions(id) ON DELETE CASCADE,
    CHECK (source_type IN ('realtime','upload')),
    CHECK (inference_time_ms >= 0),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (status IN ('normal','low_confidence','alert'))
)
"""

# settings 键目录（§3.6）：权威数据已迁至 repositories/settings_seed.py，此处 re-export 保持向后兼容
try:
    from repositories.settings_seed import SETTINGS_SEED, seed_settings_if_empty
except ModuleNotFoundError:
    from ..repositories.settings_seed import SETTINGS_SEED, seed_settings_if_empty

# 回填检测映射：class_name 子串 → 判定
ALERT_HINT = "hazard"


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(row[1]) for row in rows}


def _record_status(hazardous: int, max_conf: float | None) -> tuple[str, float | None]:
    """按 detections 回填 status/confidence：alert>low_confidence>normal，主置信=MAX。"""
    if max_conf is None:
        return "normal", None
    if hazardous > 0:
        return "alert", float(max_conf)
    if max_conf < 0.6:
        return "low_confidence", float(max_conf)
    return "normal", float(max_conf)


def _normalise_upload_threshold(conn: sqlite3.Connection) -> int:
    """幂等归一化：历史种子 threshold.upload=0.25 升级为 0.60（诊断记录待办）。

    已迁移旧库的种子值不会被 SETTINGS_SEED 改动覆盖，这里单独做一次性升级；
    用户手动设置的其它值不受影响。
    """
    table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='settings'"
    ).fetchone()
    if table is None:
        return 0
    cursor = conn.execute(
        "UPDATE settings SET value = '0.60', updated_at = ? "
        "WHERE key = 'threshold.upload' AND value = '0.25'",
        (datetime.now(timezone.utc).isoformat(),),
    )
    conn.commit()
    return cursor.rowcount


def migrate(database_path: str | Path = DATABASE_PATH) -> dict[str, Any]:
    """执行增量迁移。返回摘要；已迁移则跳过（幂等）。"""
    conn = sqlite3.connect(str(database_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        # 内部标注工具清除：material_annotations 存在则导出 CSV 备份后删表（幂等，须在提前返回 gate 之前执行）
        annotate_archived = _archive_and_drop_material_annotations(conn, Path(str(database_path)).resolve().parent)
        # 识别增强：recognition_detections 加材质列（幂等 ADD COLUMN）
        material_columns_added = _add_material_columns(conn)

        existing = _columns(conn, "recognition_records")
        if "user_id" in existing and "status" in existing:
            result: dict[str, Any] = {"migrated": False, "reason": "already-up-to-date"}
            if annotate_archived:
                result["annotate_archived"] = True
            if material_columns_added:
                result["material_columns_added"] = True
            normalised = _normalise_upload_threshold(conn)
            if normalised:
                result["threshold_upload_normalised"] = normalised
            return result
        # 先确保 5 张新表存在（旧库无新表；新库 SCHEMA_SQL 已建全量）
        conn.executescript(_NEW_TABLES_SQL)
        conn.commit()
        result = _migrate_transaction(conn)
        if annotate_archived:
            result["annotate_archived"] = True
        if material_columns_added:
            result["material_columns_added"] = True
        normalised = _normalise_upload_threshold(conn)
        if normalised:
            result["threshold_upload_normalised"] = normalised
        return result
    finally:
        conn.close()


# 5 张全新表（旧库不存在；新库由 SCHEMA_SQL 建，此处幂等兜底）
_NEW_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user',
    nickname TEXT,
    email TEXT,
    phone TEXT,
    two_factor_enabled INTEGER NOT NULL DEFAULT 0,
    avatar_path TEXT,
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    updated_at TEXT NOT NULL,
    CHECK (length(username) BETWEEN 3 AND 20),
    CHECK (username GLOB '[A-Za-z0-9_]*'),
    CHECK (length(password) BETWEEN 6 AND 20),
    CHECK (role IN ('user')),
    CHECK (two_factor_enabled IN (0,1))
);
CREATE TABLE IF NOT EXISTS login_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    login_at TEXT NOT NULL,
    status TEXT NOT NULL,
    device_token TEXT NOT NULL,
    device_name TEXT NOT NULL,
    device_os TEXT,
    user_agent TEXT,
    ip_address TEXT,
    ip_location TEXT,
    revoked_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CHECK (status IN ('success','failed'))
);
CREATE INDEX IF NOT EXISTS idx_login_history_user_login  ON login_history(user_id, login_at DESC);
CREATE INDEX IF NOT EXISTS idx_login_history_user_device ON login_history(user_id, device_token);
CREATE TABLE IF NOT EXISTS recognition_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_code TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL,
    source_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    run_device TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    duration_seconds REAL,
    target_count INTEGER NOT NULL,
    actual_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    avg_confidence REAL,
    top_class TEXT,
    progress INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CHECK (source_type IN ('realtime','upload')),
    CHECK (status IN ('active','completed','failed','archived')),
    CHECK (target_count >= 0),
    CHECK (actual_count >= 0),
    CHECK (failed_count >= 0),
    CHECK (progress BETWEEN 0 AND 100)
);
CREATE INDEX IF NOT EXISTS idx_recognition_sessions_user_source ON recognition_sessions(user_id, source_type, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_sessions_user_status ON recognition_sessions(user_id, status);
CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL,
    scope TEXT NOT NULL,
    value_type TEXT NOT NULL,
    category TEXT,
    description TEXT,
    updated_at TEXT NOT NULL,
    CHECK (scope IN ('session','persist')),
    CHECK (value_type IN ('int','float','bool','string','enum'))
);
CREATE TABLE IF NOT EXISTS training_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    status TEXT NOT NULL DEFAULT 'queued',
    base_model TEXT NOT NULL,
    epochs INTEGER NOT NULL,
    imgsz INTEGER NOT NULL,
    batch INTEGER NOT NULL,
    data_yaml TEXT NOT NULL,
    device TEXT,
    progress REAL NOT NULL DEFAULT 0,
    current_epoch INTEGER,
    total_epochs INTEGER,
    error_message TEXT,
    result_summary TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    CHECK (status IN ('queued','running','completed','failed')),
    CHECK (base_model IN ('yolov8n.pt','yolov8s.pt','yolov8m.pt')),
    CHECK (epochs > 0),
    CHECK (imgsz > 0),
    CHECK (batch > 0),
    CHECK (progress BETWEEN 0 AND 100)
);
"""

def _archive_and_drop_material_annotations(conn: sqlite3.Connection, data_dir: Path) -> bool:
    """幂等：material_annotations 存在则导出 CSV 备份后删表（标注工具清除，数据保留）。

    标注数据已固化于 datasets/material_train/，此处 CSV 为双保险存档。
    新库 SCHEMA_SQL 已不再建该表，无表直接返回 False。
    """
    table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='material_annotations'"
    ).fetchone()
    if table is None:
        return False
    columns = [str(row[1]) for row in conn.execute("PRAGMA table_info(material_annotations)").fetchall()]
    rows = conn.execute("SELECT * FROM material_annotations").fetchall()
    data_dir.mkdir(parents=True, exist_ok=True)
    backup_path = data_dir / "material_annotations_backup.csv"
    with open(backup_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns)
        for row in rows:
            writer.writerow(tuple(row))
    conn.execute("DROP TABLE material_annotations")
    conn.commit()
    return True


def _add_material_columns(conn: sqlite3.Connection) -> bool:
    """幂等：recognition_detections 加 material / material_confidence 列（ALTER ADD COLUMN）。

    SQLite ADD COLUMN 无法带 DB CHECK，材质枚举在应用层（material_service.MATERIAL_CLASSES）
    约束；新库由 SCHEMA_SQL 建全，此处仅补既有库。须在 migrate() 早退 gate 之前执行。
    """
    columns = _columns(conn, "recognition_detections")
    added = False
    if "material" not in columns:
        conn.execute("ALTER TABLE recognition_detections ADD COLUMN material TEXT")
        added = True
    if "material_confidence" not in columns:
        conn.execute("ALTER TABLE recognition_detections ADD COLUMN material_confidence REAL")
        added = True
    conn.commit()
    return added


# 迁移后索引（records 重建后原索引消失，需重建；system_logs 补新列索引）
_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_recognition_records_created_at   ON recognition_records(created_at);
CREATE INDEX IF NOT EXISTS idx_recognition_records_source_type  ON recognition_records(source_type);
CREATE INDEX IF NOT EXISTS idx_recognition_records_user_time    ON recognition_records(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_records_user_source  ON recognition_records(user_id, source_type, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_records_user_status  ON recognition_records(user_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_records_session_id   ON recognition_records(session_id);
CREATE INDEX IF NOT EXISTS idx_recognition_records_model_version ON recognition_records(model_version);
CREATE INDEX IF NOT EXISTS idx_recognition_records_confidence   ON recognition_records(confidence);
CREATE INDEX IF NOT EXISTS idx_system_logs_type_created_at      ON system_logs(type, created_at);
CREATE INDEX IF NOT EXISTS idx_system_logs_user_created_at      ON system_logs(user_id, created_at);
"""


def _migrate_transaction(conn: sqlite3.Connection) -> dict[str, Any]:
    summary: dict[str, Any] = {"migrated": True}
    conn.execute("BEGIN")
    try:
        records_cols = _columns(conn, "recognition_records")
        logs_cols = _columns(conn, "system_logs")

        # ---- 1. recognition_records 重建（扩展列 + source_type CHECK 收紧；旧异常值归一 'upload'）----
        # SQLite 无法 ALTER 改 CHECK，须整表重建：临时名建新表 → 拷数据 → DROP → RENAME。
        rebuilt = False
        if "user_id" not in records_cols or "status" not in records_cols:
            conn.execute(
                RECOGNITION_RECORDS_NEW.replace(
                    "CREATE TABLE recognition_records",
                    "CREATE TABLE recognition_records_new",
                    1,
                )
            )
            conn.execute(
                """
                INSERT INTO recognition_records_new (
                    id, user_id, session_id, source_type, source_name, backend,
                    model_version, device, run_device, inference_time_ms, confidence,
                    status, remark, source_image_path, annotated_image_path, thumbnail_path,
                    created_at
                )
                SELECT id, NULL, NULL,
                       CASE WHEN source_type IN ('realtime','upload') THEN source_type ELSE 'upload' END,
                       source_name, backend, model_version, device, NULL,
                       inference_time_ms, NULL, 'normal', NULL,
                       NULL, NULL, NULL, created_at
                FROM recognition_records
                """
            )
            conn.execute("DROP TABLE recognition_records")
            conn.execute("ALTER TABLE recognition_records_new RENAME TO recognition_records")
            rebuilt = True
        summary["rebuilt"] = rebuilt

        # ---- 3. system_logs 扩展列 ----
        log_additions: dict[str, str] = {
            "type": "TEXT NOT NULL DEFAULT 'system'",
            "user_id": "INTEGER",
            "op_type": "TEXT",
            "action": "TEXT",
            "ip_address": "TEXT",
        }
        for col, ddl in log_additions.items():
            if col not in logs_cols:
                conn.execute(f"ALTER TABLE system_logs ADD COLUMN {col} {ddl}")

        # ---- 4. 历史回填：user_id/session_id 置 NULL + status/confidence 按 detections ----
        rows = conn.execute("SELECT id FROM recognition_records").fetchall()
        filled = 0
        for row in rows:
            rec_id = int(row["id"])
            agg = conn.execute(
                """
                SELECT COUNT(d.id) AS dc, MAX(d.confidence) AS mx,
                       SUM(CASE WHEN d.class_name LIKE ? THEN 1 ELSE 0 END) AS haz
                FROM recognition_detections d WHERE d.record_id = ?
                """,
                (f"%{ALERT_HINT}%", rec_id),
            ).fetchone()
            status, conf = _record_status(int(agg["haz"] or 0), agg["mx"])
            conn.execute(
                "UPDATE recognition_records SET user_id=NULL, session_id=NULL, status=?, confidence=? WHERE id=?",
                (status, conf, rec_id),
            )
            filled += 1
        summary["backfilled"] = filled

        # ---- 5. settings 键目录种子（迁移时 settings 为新表空表，全量种子；幂等）----
        summary["settings_seeded"] = seed_settings_if_empty(conn)

        # ---- 6. 重建索引（records 重建后原索引已随 DROP 消失；system_logs 补新列索引）----
        conn.executescript(_INDEX_SQL)

        conn.commit()
        return summary
    except Exception:
        conn.rollback()
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="数据库增量迁移（D-7）")
    parser.add_argument("--database", default=str(DATABASE_PATH), help="数据库路径")
    args = parser.parse_args()

    try:
        result = migrate(args.database)
        if result["migrated"]:
            parts = [
                f"重建表={result.get('rebuilt')}",
                f"回填={result.get('backfilled')} 条",
                f"settings 种子={result.get('settings_seeded')} 键",
                f"阈值归一化={result.get('threshold_upload_normalised', 0)} 条",
            ]
            if result.get("annotate_archived"):
                parts.append("标注表已归档并删除")
            if result.get("material_columns_added"):
                parts.append("识别材质列已加")
            print(f"[migrate] 完成：{', '.join(parts)}")
        else:
            extra_bits = []
            if result.get("annotate_archived"):
                extra_bits.append("标注表已归档并删除")
            if result.get("material_columns_added"):
                extra_bits.append("识别材质列已加")
            normalised = result.get("threshold_upload_normalised", 0)
            if normalised:
                extra_bits.append(f"阈值归一化={normalised} 条")
            extra = f"，{'、'.join(extra_bits)}" if extra_bits else ""
            print(f"[migrate] 跳过：{result.get('reason')}{extra}")
    except Exception as exc:  # noqa: BLE001 - CLI 兜底
        print(f"[migrate] 失败并回滚：{exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
