"""评估快照路由（接口设计 H-01，游客可读，预留阶段 8）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from services import metrics_service

from ..response import ok

router = APIRouter(prefix="/api/v1/evaluate", tags=["evaluate"])


def _image_url(path: Path | None) -> str | None:
    """评估图 URL（M-01 文件端点未实现，URL 先返回占位）。"""
    if path is None:
        return None
    return f"/api/v1/files/eval/{path.name}"


@router.get("/snapshot")
def evaluate_snapshot() -> dict[str, Any]:
    """H-01 评估快照：复用 load_evaluation_snapshot；无数据返回 data=null。"""
    snapshot = metrics_service.load_evaluation_snapshot()
    if snapshot is None:
        return ok(None)
    per_class = [
        {
            "class_name": name,
            "ap50": values.get("ap50", values.get("mAP50")),
            "ap": values.get("ap"),
            "p": values.get("p"),
            "r": values.get("r"),
        }
        for name, values in snapshot.per_class.items()
    ]
    data = {
        "model_version": snapshot.model_version,
        "device": snapshot.device,
        "created_at": snapshot.created_at,
        "mAP50": snapshot.mAP50,
        "mAP50_95": snapshot.mAP50_95,
        "precision": snapshot.precision,
        "recall": snapshot.recall,
        "class_names": list(snapshot.names),
        "per_class": per_class,
        "images": {
            "confusion_matrix": _image_url(snapshot.confusion_matrix_png),
            "pr_curve": _image_url(snapshot.pr_curve_png),
            "f1_curve": _image_url(snapshot.f1_curve_png),
        },
        # 结构化矩阵/曲线数据源待阶段 8.2 与 run_eval.py 导出核对后补全
        "confusion_matrix": [],
        "pr_curve": [],
        "f1_curve": [],
    }
    return ok(data)
