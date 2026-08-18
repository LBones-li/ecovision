"""日志聚合路由（接口设计 J-02，游客可读）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query

from repositories.recognition_repository import RecognitionRepository
from services import metrics_service

from ..deps import get_recognition_repo, optional_current_user
from ..response import AppError, ok

router = APIRouter(prefix="/api/v1/logs", tags=["logs"])


@router.get("")
def list_logs(
    type: str = Query(default="system"),
    level: str | None = Query(default=None),
    start_time: str | None = Query(default=None),
    end_time: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """J-01 日志列表：游客强制 type=system；登录用户可查 system + 自己 operation。"""
    if user is None:
        type_ = "system"
        user_id: int | None = None
    else:
        type_ = type
        user_id = user["id"] if type_ == "operation" else None
    items = repo.get_logs(
        type_=type_, user_id=user_id, level=level,
        start_time=start_time, end_time=end_time,
        limit=size, offset=(page - 1) * size,
    )
    total = repo.count_logs_filtered(
        type_=type_, user_id=user_id, level=level,
        start_time=start_time, end_time=end_time,
    )
    return ok({"total": total, "page": page, "size": size, "items": items})


def _day_bounds(date: str | None) -> tuple[str, str]:
    """业务日界（Asia/Shanghai）转 UTC ISO；date 为空则取今天。"""
    if not date:
        return metrics_service.utc_day_bounds()
    try:
        day = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise AppError(400, "date 格式须为 YYYY-MM-DD")
    tz = metrics_service.REPORT_TIMEZONE
    start_local = day.replace(tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    return (
        start_local.astimezone(timezone.utc).isoformat(),
        end_local.astimezone(timezone.utc).isoformat(),
    )


@router.get("/summary")
def logs_summary(
    date: str | None = Query(default=None),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """J-02 日志聚合：{total, errors_today, levels}（type=system）。"""
    start, end = _day_bounds(date)
    return ok(metrics_service.build_log_summary(repo, start, end))
