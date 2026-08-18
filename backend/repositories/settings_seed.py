"""settings 键目录种子：唯一权威数据 + 幂等插入（零依赖，避免 repositories ↔ scripts 环）。"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

# settings 键目录（数据库设计 §3.6，key = (默认值, value_type, scope, category, description)）
# 唯一权威：database.py 新库种子 与 migrate_schema 迁移种子 均从本模块导入
SETTINGS_SEED: dict[str, tuple[str, str, str, str, str]] = {
    "threshold.unified": ("true", "bool", "persist", "识别参数", "统一阈值开关"),
    "threshold.value": ("0.60", "float", "persist", "识别参数", "统一阈值（0.10-0.90）"),
    "threshold.realtime": ("0.50", "float", "persist", "识别参数", "分源·实时阈值"),
    "threshold.upload": ("0.60", "float", "persist", "识别参数", "分源·上传阈值"),
    "model.resolution": ("640", "enum", "session", "识别参数", "分辨率（刷新失效）"),
    "model.version": ("yolov8n-waste-baseline", "string", "session", "识别参数", "模型选择（刷新失效）"),
    "realtime.fps_max": ("30", "int", "persist", "实时识别", "FPS 上限"),
    "realtime.throttle_seconds": ("1", "enum", "persist", "实时识别", "写库节流 >=1 / 3 / 5s"),
    "realtime.session_seconds": ("60", "int", "persist", "实时识别", "单会话上限"),
    "realtime.auto_start": ("false", "bool", "persist", "实时识别", "自动开始"),
    "upload.batch_max": ("20", "int", "persist", "上传识别", "单批上限"),
    "upload.auto_compress": ("true", "bool", "persist", "上传识别", ">10MB 自动压缩"),
    "upload.save_original": ("true", "bool", "persist", "上传识别", "保存原图"),
    "retention.realtime_days": ("90", "enum", "persist", "历史与告警", "实时留存 30 / 90 / 180 天"),
    "retention.upload_days": ("90", "enum", "persist", "历史与告警", "上传留存 30 / 90 / 180 天"),
    "retention.auto_archive": ("true", "bool", "persist", "历史与告警", "自动归档"),
    "alert.harmful": ("true", "bool", "persist", "历史与告警", "有害命中告警"),
    "alert.low_confidence_threshold": ("0.60", "float", "persist", "历史与告警", "低置信阈值"),
    "alert.desktop_notification": ("false", "bool", "session", "历史与告警", "桌面通知"),
    "pref.night_mode": ("true", "bool", "persist", "系统偏好", "夜间模式"),
    "pref.compact_mode": ("false", "bool", "persist", "系统偏好", "紧凑模式"),
    "pref.refresh_interval": ("15", "enum", "persist", "系统偏好", "自动刷新 15 / 30 / 60s"),
}


def seed_settings_if_empty(conn: sqlite3.Connection) -> int:
    """settings 表为空时全量种子 22 键；非空跳过（不覆盖用户改值、可重跑）。

    只 INSERT 不 commit，由调用方在事务中提交（保证 migrate 单事务原子性）。
    调用方需确保 settings 表已存在（database.initialize_connection 建表后 / migrate 建新表后）。
    返回插入行数（表非空返回 0）。
    """
    count = conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0]
    if count > 0:
        return 0
    now = datetime.now(timezone.utc).isoformat()
    rows = [
        (key, value, scope, value_type, category, description, now)
        for key, (value, value_type, scope, category, description) in SETTINGS_SEED.items()
    ]
    conn.executemany(
        """
        INSERT INTO settings (key, value, scope, value_type, category, description, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)
