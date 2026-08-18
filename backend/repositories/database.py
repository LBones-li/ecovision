"""SQLite connection and schema management."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import TypeAlias

try:
    from config import DATABASE_PATH, PROJECT_ROOT
except ModuleNotFoundError:
    from ..config import DATABASE_PATH, PROJECT_ROOT

try:
    from repositories.settings_seed import seed_settings_if_empty
except ModuleNotFoundError:
    from .settings_seed import seed_settings_if_empty


DatabasePath: TypeAlias = str | Path

SCHEMA_SQL = """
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

CREATE TABLE IF NOT EXISTS recognition_records (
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
);

CREATE TABLE IF NOT EXISTS recognition_detections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id INTEGER NOT NULL,
    class_id INTEGER NOT NULL,
    class_name TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    x1 REAL NOT NULL,
    y1 REAL NOT NULL,
    x2 REAL NOT NULL,
    y2 REAL NOT NULL,
    area REAL NOT NULL CHECK (area >= 0),
    material TEXT,
    material_confidence REAL,
    FOREIGN KEY (record_id) REFERENCES recognition_records(id) ON DELETE CASCADE
);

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

CREATE TABLE IF NOT EXISTS system_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    level TEXT NOT NULL,
    module TEXT NOT NULL,
    message TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'system',
    user_id INTEGER,
    op_type TEXT,
    action TEXT,
    ip_address TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    CHECK (level IN ('DEBUG','INFO','WARN','ERROR')),
    CHECK (type IN ('system','operation')),
    CHECK (op_type IN ('settings','account'))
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

CREATE INDEX IF NOT EXISTS idx_recognition_records_created_at   ON recognition_records(created_at);
CREATE INDEX IF NOT EXISTS idx_recognition_records_source_type  ON recognition_records(source_type);
CREATE INDEX IF NOT EXISTS idx_recognition_records_user_time    ON recognition_records(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_records_user_source  ON recognition_records(user_id, source_type, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_records_user_status  ON recognition_records(user_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_records_session_id   ON recognition_records(session_id);
CREATE INDEX IF NOT EXISTS idx_recognition_records_model_version ON recognition_records(model_version);
CREATE INDEX IF NOT EXISTS idx_recognition_records_confidence   ON recognition_records(confidence);
CREATE INDEX IF NOT EXISTS idx_recognition_detections_record_id ON recognition_detections(record_id);
CREATE INDEX IF NOT EXISTS idx_recognition_detections_class_name ON recognition_detections(class_name);
CREATE INDEX IF NOT EXISTS idx_recognition_sessions_user_source ON recognition_sessions(user_id, source_type, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_recognition_sessions_user_status ON recognition_sessions(user_id, status);
CREATE INDEX IF NOT EXISTS idx_system_logs_created_at           ON system_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_system_logs_level_created_at     ON system_logs(level, created_at);
CREATE INDEX IF NOT EXISTS idx_system_logs_type_created_at      ON system_logs(type, created_at);
CREATE INDEX IF NOT EXISTS idx_system_logs_user_created_at      ON system_logs(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_training_tasks_status_created    ON training_tasks(status, created_at);
CREATE INDEX IF NOT EXISTS idx_training_tasks_user_created      ON training_tasks(user_id, created_at);
"""


def normalise_database_path(database_path: DatabasePath) -> str | Path:
    if isinstance(database_path, str) and database_path == ":memory:":
        return database_path
    path = Path(database_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve(strict=False)


def get_connection(database_path: DatabasePath = DATABASE_PATH) -> sqlite3.Connection:
    path = normalise_database_path(database_path)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        # WAL + busy timeout 减少文件型 SQLite 的写锁竞争
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def initialize_connection(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA_SQL)
    # 新库种子 settings 22 键（空表才插，幂等；含 :memory: 与文件库全部初始化入口）。
    # 注：database.py 属保留清单文件，此为经批准的"新增种子步骤"，不改动既有建表逻辑。
    seed_settings_if_empty(connection)
    connection.commit()


def initialize_database(database_path: DatabasePath = DATABASE_PATH) -> str | Path:
    path = normalise_database_path(database_path)
    connection = get_connection(path)
    try:
        initialize_connection(connection)
    finally:
        connection.close()
    return path
