"""训练路由（接口设计 G-01~G-03，需登录）。

- G-01：创建 training_tasks 行（queued）+ 后台线程训练 + 轮询 results.csv 回填进度
- G-02：状态（2s 轮询），curves 从 results.csv 转置
- G-03：任务列表分页
training_service 保留内存态作训练启动 + 进度读取；DB 行由后台线程回填。
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query

from config import DATA_YAML_PATH
from repositories.training_repository import TrainingRepository
from services import training_service

from ..deps import get_settings, get_training_repo, require_user
from ..response import AppError, ok
from ..schemas.training import TrainRequest

router = APIRouter(prefix="/api/v1/train", tags=["train"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run_and_track(task_id: int, config: training_service.TrainingConfig, db_path: str | Path) -> None:
    """后台线程：启动内存态训练 + 轮询 results.csv 回填 DB 行（queued→running→completed/failed）。"""
    with TrainingRepository(db_path) as repo:
        repo.update_task(task_id, status="running", started_at=_now())
        try:
            training_service.start_training(config)
            while training_service.training_is_running():
                progress_data = training_service.read_training_progress()
                if progress_data:
                    epoch_count = int(progress_data.get("epoch_count", 0) or 0)
                    total = config.epochs or 1
                    repo.update_task(
                        task_id,
                        progress=round(min(epoch_count / total * 100, 100), 1),
                        current_epoch=epoch_count,
                        total_epochs=config.epochs,
                    )
                time.sleep(2)
            error = training_service.training_error()
            if error:
                repo.update_task(task_id, status="failed", error_message=error, completed_at=_now())
            else:
                progress_data = training_service.read_training_progress() or {}
                repo.update_task(
                    task_id, status="completed", progress=100, completed_at=_now(),
                    result_summary=json.dumps({"epochs": progress_data.get("epoch_count", 0)}),
                )
        except Exception as exc:  # noqa: BLE001 - 训练失败回填 failed
            repo.update_task(task_id, status="failed", error_message=str(exc), completed_at=_now())


def _build_curves() -> dict[str, list[float]]:
    """results.csv 转置 → {epoch, mAP50, box_loss}；列名映射契约键，缺列降级。"""
    progress_data = training_service.read_training_progress()
    if not progress_data:
        return {}
    rows = progress_data.get("rows") or []
    if not rows:
        return {}
    columns = progress_data.get("columns") or []
    curves: dict[str, list[float]] = {}
    for col in columns:
        values = [float(row.get(col, 0.0) or 0.0) for row in rows]
        if col == "epoch":
            curves["epoch"] = values
        elif "mAP50" in col:
            curves["mAP50"] = values
        elif "box_loss" in col:
            curves["box_loss"] = values
    return curves


@router.post("")
def create_train(
    body: TrainRequest,
    user: dict[str, Any] = Depends(require_user),
    repo: TrainingRepository = Depends(get_training_repo),
) -> dict[str, Any]:
    """G-01 创建训练任务（409 重复；后台执行 + 回填）。"""
    if repo.has_running(user["id"]):
        raise AppError(409, "训练已在运行中")
    try:
        config = training_service.TrainingConfig(
            base_model=body.base_model,
            epochs=body.epochs or 30,
            imgsz=body.imgsz or 640,
            batch=body.batch or 16,
        )
        config.validate()
    except ValueError as exc:
        raise AppError(422, str(exc))
    task_id = repo.create_task(
        user["id"], config.base_model, config.epochs, config.imgsz, config.batch,
        str(DATA_YAML_PATH),
    )
    db_path = get_settings().database_path
    threading.Thread(target=_run_and_track, args=(task_id, config, db_path), daemon=True).start()
    return ok({
        "task_id": task_id,
        "status": "queued",
        "base_model": config.base_model,
        "epochs": config.epochs,
        "imgsz": config.imgsz,
        "batch": config.batch,
    })


@router.get("/status")
def train_status(
    task_id: int | None = Query(default=None),
    user: dict[str, Any] = Depends(require_user),
    repo: TrainingRepository = Depends(get_training_repo),
) -> dict[str, Any]:
    """G-02 训练状态（task_id 缺省取最新；curves 从 results.csv）。"""
    task = repo.get_task(task_id) if task_id else repo.get_latest(user["id"])
    if task is None or task["user_id"] != user["id"]:
        raise AppError(404, "任务不存在")
    return ok({
        "task_id": task["id"],
        "status": task["status"],
        "base_model": task["base_model"],
        "epochs": task["epochs"],
        "current_epoch": task["current_epoch"],
        "total_epochs": task["total_epochs"],
        "progress": task["progress"],
        "curves": _build_curves(),
        "error_message": task["error_message"],
        "result_summary": task["result_summary"],
    })


@router.get("/tasks")
def train_tasks(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: dict[str, Any] = Depends(require_user),
    repo: TrainingRepository = Depends(get_training_repo),
) -> dict[str, Any]:
    """G-03 训练任务列表（分页）。"""
    items, total = repo.list_by_user(user["id"], page, size)
    return ok({"total": total, "page": page, "size": size, "items": items})
