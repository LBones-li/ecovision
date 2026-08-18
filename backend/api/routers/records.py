"""记录路由（接口设计 D-01~D-04，游客只读 / 删除需登录）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from repositories.recognition_repository import RecognitionRepository
from services import metrics_service

from ..deps import get_recognition_repo, optional_current_user, require_user
from ..response import AppError, ok
from ..schemas.records import to_record_item

router = APIRouter(prefix="/api/v1/records", tags=["records"])


def _user_id(user: dict[str, Any] | None) -> int | None:
    return user["id"] if user else None


@router.get("/summary")
def records_summary(
    source_type: str | None = Query(default=None),
    start_time: str | None = Query(default=None),
    end_time: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """D-04 记录概览（游客只读）。"""
    summary = metrics_service.build_records_summary(
        repo,
        start_time=start_time, end_time=end_time, user_id=_user_id(user),
        source_type=source_type, status=status, keyword=keyword,
    )
    return ok(summary)


@router.get("")
def list_records(
    source_type: str | None = Query(default=None),
    start_time: str | None = Query(default=None),
    end_time: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    sort_by: str = Query(default="time"),
    order: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """D-01 记录列表（游客只读全局，登录用户按 user_id 过滤）。"""
    items, total = repo.query_records(
        page=page, size=size,
        start_time=start_time, end_time=end_time, user_id=_user_id(user),
        source_type=source_type, status=status, keyword=keyword,
        sort_by=sort_by, order=order,
    )
    return ok({"total": total, "page": page, "size": size, "items": [to_record_item(row) for row in items]})


@router.get("/{record_id}")
def get_record_detail(
    record_id: int,
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """D-02 记录详情（游客只读；登录用户归属校验）。"""
    row = repo.get_record(record_id)
    if row is None:
        raise AppError(404, "记录不存在")
    user_id = _user_id(user)
    if user_id is not None and row.get("user_id") != user_id:
        raise AppError(403, "无权查看他人记录")
    return ok({"record": to_record_item(row), "detections": row.get("detections", [])})


@router.delete("/{record_id}")
def delete_record(
    record_id: int,
    user: dict[str, Any] = Depends(require_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """D-03 删除记录（需登录，归属校验；级联删 detections + 回填会话 actual_count）。"""
    row = repo.get_record(record_id)
    if row is None:
        raise AppError(404, "记录不存在")
    if row.get("user_id") != user["id"]:
        raise AppError(403, "无权删除他人记录")
    repo.delete_record(record_id)
    return ok(None)
