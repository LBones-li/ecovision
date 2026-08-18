"""向指定 SQLite 注入一条确定性材质识别记录（供端到端材质冒烟）。

注入数据：
- user：mat_e2e_user / mat_e2e_pass（幂等，已存在则复用）
- recognition_records：source_type=upload
- recognition_detections：recyclable waste + material=plastic + material_confidence=0.92

用法：
    python scripts/seed_material_record.py --db <sqlite_path>
输出（stdout）：
    record_id=1 user=mat_e2e_user password=mat_e2e_pass material=plastic conf=0.92
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

USER = "mat_e2e_user"
PASSWORD = "mat_e2e_pass"
MATERIAL = "plastic"
MATERIAL_CONF = 0.92


def main() -> None:
    parser = argparse.ArgumentParser(description="注入确定性材质识别记录")
    parser.add_argument("--db", required=True, help="目标 SQLite 路径（临时库）")
    args = parser.parse_args()

    db = Path(args.db)
    if not db.is_file():
        raise SystemExit(f"[error] db not found: {db}")

    now = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(str(db))

    # user（幂等）
    row = conn.execute("SELECT id FROM users WHERE username=?", (USER,)).fetchone()
    if row:
        user_id = int(row[0])
    else:
        cur = conn.execute(
            "INSERT INTO users (username, password, role, nickname, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?)",
            (USER, PASSWORD, "user", USER, now, now),
        )
        user_id = int(cur.lastrowid)

    # record
    cur = conn.execute(
        "INSERT INTO recognition_records"
        " (user_id, source_type, source_name, backend, model_version, device, run_device,"
        "  inference_time_ms, confidence, status, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, "upload", "mat-e2e.jpg", "yolov8", "yolov8n", "gpu", "cuda:0",
         12.5, 0.91, "normal", now),
    )
    record_id = int(cur.lastrowid)

    # detection（可回收框 + 材质）
    conn.execute(
        "INSERT INTO recognition_detections"
        " (record_id, class_id, class_name, confidence, x1, y1, x2, y2, area, material,"
        "  material_confidence)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (record_id, 0, "recyclable waste", 0.91, 20.0, 30.0, 300.0, 310.0, 78400.0,
         MATERIAL, MATERIAL_CONF),
    )

    conn.commit()
    conn.close()
    print(f"record_id={record_id} user={USER} password={PASSWORD} material={MATERIAL} conf={MATERIAL_CONF}")


if __name__ == "__main__":
    main()
