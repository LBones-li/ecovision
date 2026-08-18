"""会话路由（接口设计 E-01/E-02，游客只读）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from repositories.recognition_repository import RecognitionRepository

from ..deps import get_recognition_repo, optional_current_user
from ..response import AppError, ok
from ..schemas.records import to_record_item

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


def _user_id(user: dict[str, Any] | None) -> int | None:
    return user["id"] if user else None


@router.get("")
def list_sessions(
    source_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """E-01 会话列表（游客只读全局，登录用户按 user_id 过滤）。"""
    items, total = repo.list_sessions(
        source_type=source_type, status=status, keyword=keyword,
        page=page, size=size, user_id=_user_id(user),
    )
    return ok({"total": total, "page": page, "size": size, "items": items})


@router.get("/{session_id}")
def get_session_detail(
    session_id: int,
    user: dict[str, Any] | None = Depends(optional_current_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """E-02 会话详情（会话 + 子记录；登录用户归属校验）。"""
    session = repo.get_session(session_id)
    if session is None:
        raise AppError(404, "会话不存在")
    user_id = _user_id(user)
    if user_id is not None and session.get("user_id") != user_id:
        raise AppError(403, "无权查看他人会话")
    records = repo.get_records_by_session(session_id)
    return ok({"session": session, "records": [to_record_item(row) for row in records]})
