"""报表导出路由（接口设计 K-01/K-02，需登录；CSV 带 UTF-8 BOM + _safe_cell 防注入）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Response

from repositories.recognition_repository import RecognitionRepository
from services import report_service

from ..deps import get_recognition_repo, require_user
from ..response import AppError

router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


@router.get("/recognition.csv")
def export_recognition_csv(
    source_type: str | None = Query(default=None),
    start_time: str | None = Query(default=None),
    end_time: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    limit: int = Query(default=1000, ge=1, le=1000),
    user: dict[str, Any] = Depends(require_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> Response:
    """K-01 识别记录 CSV（按当前用户 user_id 过滤）。"""
    try:
        csv_text = report_service.export_recognition_csv(
            repo, start_time=start_time, end_time=end_time, limit=limit,
            source_type=source_type, keyword=keyword, user_id=user["id"],
        )
    except ValueError as exc:
        raise AppError(400, str(exc))
    return Response(
        content="﻿" + csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="recognition.csv"'},
    )


@router.get("/logs.csv")
def export_log_csv(
    level: str | None = Query(default=None),
    start_time: str | None = Query(default=None),
    end_time: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    user: dict[str, Any] = Depends(require_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> Response:
    """K-02 日志 CSV。"""
    try:
        csv_text = report_service.export_log_csv(
            repo, start_time=start_time, end_time=end_time, limit=limit, level=level,
        )
    except ValueError as exc:
        raise AppError(400, str(exc))
    return Response(
        content="﻿" + csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="logs.csv"'},
    )
