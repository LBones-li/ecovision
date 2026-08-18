"""设置路由（接口设计 L-01~L-03，全部需登录）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from repositories.recognition_repository import RecognitionRepository
from repositories.settings_repository import SettingsRepository

from ..deps import get_recognition_repo, get_settings_repo, require_user
from ..response import AppError, ok
from ..schemas.settings import SettingUpdateRequest

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


@router.get("")
def get_settings(
    user: dict[str, Any] = Depends(require_user),
    repo: SettingsRepository = Depends(get_settings_repo),
) -> dict[str, Any]:
    """L-01 全部设置（按 category 分组由前端处理，返回完整 map）。"""
    return ok({"settings": repo.get_all()})


@router.put("")
def update_settings(
    body: SettingUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_user),
    repo: SettingsRepository = Depends(get_settings_repo),
    log_repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """L-02 批量更新：校验 key 存在 + 写操作日志（旧→新）。"""
    current = repo.get_all()
    now = datetime.now(timezone.utc).isoformat()
    validated: dict[str, Any] = {}
    messages: list[str] = []
    for key, value in body.settings.items():
        if key not in current:
            raise AppError(400, f"未知设置项: {key}")
        # 只收实际变化的 key：契约 L-02 一次保存 = 一条聚合日志，避免"保存一次 N 条记录"
        if current[key]["value"] != value:
            # 语言无关中性格式（key:旧->新）；显示名由前端按界面语言翻译
            messages.append(f"{key}:{current[key]['value']}->{value}")
            validated[key] = value
    if validated:
        repo.upsert_many(validated, updated_at=now)
        log_repo.create_operation_log(
            user["id"], "settings", "update_settings",
            "；".join(messages),
            ip_address=request.client.host if request.client else None,
        )
    return ok({"settings": repo.get_all()})


@router.get("/log")
def settings_log(
    op_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: dict[str, Any] = Depends(require_user),
    repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """L-03 设置/账户操作日志（type='operation'，当前用户）。"""
    items = repo.get_logs(
        type_="operation", user_id=user["id"], op_type=op_type,
        limit=size, offset=(page - 1) * size,
    )
    total = repo.count_logs_filtered(type_="operation", user_id=user["id"], op_type=op_type)
    return ok({"total": total, "page": page, "size": size, "items": items})
