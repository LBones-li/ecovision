"""RF-14 结构对照：前端 mock（data.ts）↔ 真实后端响应字段一致性。

用 TestClient（临时库）调核心端点，与前端 mock 字段清单对比，
校验「mock 字段 ⊆ 真实响应字段」且信封 {code,message,data} 一致。
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

# 前端 mock 字段清单（data.ts 已对齐 contracts/openapi.yaml）
MOCK_FIELDS = {
    "/stats/summary": [
        "today_record_count", "average_confidence", "latest_model_version",
        "recent_records", "class_counts", "daily_counts", "hourly_counts", "today_hourly_classes",
    ],
    "/records": ["total", "page", "size", "items"],
    "/stats/overview": ["kpi", "category_distribution", "source_compare", "hourly", "heatmap", "category_table"],
    "/evaluate/snapshot": ["model_version", "mAP50", "per_class", "images", "confusion_matrix"],
}

ENVELOPE = ("code", "message", "data")


def main() -> None:
    tmpdir = tempfile.mkdtemp()
    os.environ["WASTE_DATABASE_PATH"] = os.path.join(tmpdir, "app.db")
    try:
        from api.settings import get_settings

        get_settings.cache_clear()
        from repositories.database import initialize_database

        initialize_database(os.environ["WASTE_DATABASE_PATH"])
        from api.main import create_app
        from fastapi.testclient import TestClient

        failed = 0
        with TestClient(create_app()) as client:
            for path, mock_fields in MOCK_FIELDS.items():
                r = client.get(f"/api/v1{path}")
                body = r.json()
                # 信封
                for field in ENVELOPE:
                    if field not in body:
                        print(f"FAIL {path}: envelope 缺 {field}")
                        failed += 1
                        continue
                data = body.get("data") or {}
                missing = [f for f in mock_fields if f not in data]
                if missing:
                    print(f"FAIL {path}: mock 字段缺失于真实响应 -> {missing}")
                    failed += 1
                else:
                    print(f"OK   {path}: {len(mock_fields)} 字段全部对齐")
        if failed:
            print(f"结构对照失败 {failed} 项")
            raise SystemExit(1)
        print("结构对照 PASS (mock <-> real response fields aligned)")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()
