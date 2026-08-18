"""统计聚合路由（接口设计 F-01 / J-02 / H-01，游客可读）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from repositories.recognition_repository import RecognitionRepository
from services import metrics_service

from ..deps import get_recognition_repo, optional_current_user
from ..response import ok
from ..schemas.records import to_record_item

router = APIRouter(prefix="/api/v1", tags=["stats"])




@router.get("/stats/summary")
def stats_summary(
    timezone_offset_minutes: int = Query(default=480),
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """F-01 首页统计：登录用户按 user_id 过滤，游客全局只读视图。"""
    user_id = user["id"] if user else None
    start, end = metrics_service.utc_day_bounds()
    snapshot = metrics_service.build_dashboard_snapshot(repo, user_id=user_id)
    hourly_classes = metrics_service.build_today_hourly_classes(
        repo,
        start,
        end,
        timezone_offset_minutes=timezone_offset_minutes,
        user_id=user_id,
    )
    data = {
        "today_record_count": snapshot.today_record_count,
        "average_confidence": snapshot.average_confidence,
        "latest_model_version": snapshot.latest_model_version,
        "recent_records": [to_record_item(row) for row in snapshot.recent_records],
        "class_counts": snapshot.class_counts,
        "daily_counts": list(snapshot.daily_counts),
        "hourly_counts": list(snapshot.hourly_counts),
        "today_hourly_classes": hourly_classes,
    }
    return ok(data)


@router.get("/stats/overview")
def stats_overview(
    source_type: str = Query(default="all"),
    range: str = Query(default="week"),
    timezone_offset_minutes: int = Query(default=480),
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """F-02 数据概览（kpi/category_distribution/source_compare/hourly/heatmap/category_table）。"""
    data = metrics_service.build_stats_overview(
        repo,
        source_type=source_type, range_=range,
        timezone_offset_minutes=timezone_offset_minutes,
        user_id=user["id"] if user else None,
    )
    return ok(data)


@router.get("/stats/trend")
def stats_trend(
    granularity: str = Query(...),
    source_type: str | None = Query(default=None),
    start_time: str | None = Query(default=None),
    end_time: str | None = Query(default=None),
    timezone_offset_minutes: int = Query(default=480),
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """F-03 趋势（granularity=day/hour）。"""
    if granularity not in ("day", "hour"):
        from ..response import AppError

        raise AppError(422, "granularity 须为 day 或 hour")
    data = metrics_service.build_stats_trend(
        repo,
        granularity=granularity, source_type=source_type,
        start_time=start_time, end_time=end_time,
        timezone_offset_minutes=timezone_offset_minutes,
        user_id=user["id"] if user else None,
    )
    return ok(data)
