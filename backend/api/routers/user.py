"""用户域路由（接口设计 B-01~B-06，全部需登录）。"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from repositories.recognition_repository import RecognitionRepository
from repositories.user_repository import UserRepository

from ..deps import get_recognition_repo, get_user_repo, require_user
from ..response import AppError, ok
from ..schemas.auth import to_user_brief
from ..schemas.user import PasswordChangeRequest, ProfileUpdateRequest

router = APIRouter(prefix="/api/v1/user", tags=["user"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _current_device_token(repo: UserRepository, user_id: int) -> str | None:
    history = repo.get_login_history(user_id, limit=1)
    return history[0]["device_token"] if history else None


@router.get("/profile")
def get_profile(
    user: dict[str, Any] = Depends(require_user),
    repo: UserRepository = Depends(get_user_repo),
) -> dict[str, Any]:
    """B-01 个人资料 + mini 指标。"""
    profile = repo.get_user(user["id"])
    metrics = repo.profile_metrics(user["id"])
    return ok({"user": to_user_brief(profile), "metrics": metrics})


@router.put("/profile")
def update_profile(
    body: ProfileUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_user),
    repo: UserRepository = Depends(get_user_repo),
    log_repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """B-02 更新资料（至少一项）+ 操作日志；avatar(base64) → avatar_path。"""
    updates = body.model_dump(exclude_none=True)
    if "avatar" in updates:
        updates["avatar_path"] = updates.pop("avatar")
    if "nickname" in updates:
        # 昵称校验：去首尾空格、非空、≤20 字符
        nickname = str(updates["nickname"]).strip()
        if not nickname:
            raise AppError(400, "昵称不能为空")
        if len(nickname) > 20:
            raise AppError(400, "昵称长度不能超过20个字符")
        updates["nickname"] = nickname
    if not updates:
        raise AppError(400, "至少提交一项修改")
    repo.update_profile(user["id"], updated_at=_now(), **updates)
    for field in updates:
        log_repo.create_operation_log(
            user["id"], "account", f"update_{field}", f"更新 {field}", ip_address=_client_ip(request),
        )
    return ok({"user": to_user_brief(repo.get_user(user["id"]))})


@router.post("/password")
def change_password(
    body: PasswordChangeRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_user),
    repo: UserRepository = Depends(get_user_repo),
    log_repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """B-03 修改密码（原密码错 400）+ 操作日志。"""
    current = repo.get_user(user["id"])
    if current["password"] != body.old_password:
        raise AppError(400, "原密码错误")
    if body.new_password != body.confirm_password:
        raise AppError(400, "两次新密码不一致")
    if not (6 <= len(body.new_password) <= 20):
        raise AppError(422, "密码长度须为6-20个字符")
    if re.search(r"[一-鿿]", body.new_password):
        raise AppError(400, "密码不能包含中文")
    repo.update_password(user["id"], body.new_password, _now())
    # 改密后吊销该用户全部设备：旧设备 token 登录被拒，前端强制重新登录
    repo.revoke_all_devices(user["id"], _now())
    log_repo.create_operation_log(
        user["id"], "account", "change_password", "修改密码", ip_address=_client_ip(request),
    )
    return ok(None)


@router.get("/devices")
def list_devices(
    user: dict[str, Any] = Depends(require_user),
    repo: UserRepository = Depends(get_user_repo),
) -> dict[str, Any]:
    """B-04 登录设备（路由层派生 is_current：对比当前登录设备）。"""
    current_token = _current_device_token(repo, user["id"])
    items = [
        {
            "device_token": d["device_token"],
            "device_name": d["device_name"],
            "device_os": d.get("device_os"),
            "last_active": d.get("last_active"),
            "ip_location": d.get("ip_location"),
            "is_current": d["device_token"] == current_token,
            "is_revoked": bool(d.get("revoked")),
        }
        for d in repo.list_devices(user["id"])
    ]
    return ok({"devices": items})


@router.post("/devices/{device_token}/revoke")
def revoke_device(
    device_token: str,
    request: Request,
    user: dict[str, Any] = Depends(require_user),
    repo: UserRepository = Depends(get_user_repo),
    log_repo: RecognitionRepository = Depends(get_recognition_repo),
) -> dict[str, Any]:
    """B-05 下线设备（拒绝当前设备 400）+ 操作日志。"""
    if device_token == _current_device_token(repo, user["id"]):
        raise AppError(400, "不能下线当前设备")
    repo.revoke_device(user["id"], device_token, _now())
    log_repo.create_operation_log(
        user["id"], "account", "revoke_device", f"下线设备 {device_token}", ip_address=_client_ip(request),
    )
    return ok(None)


@router.get("/login-history")
def login_history(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=5, ge=1, le=50),
    user: dict[str, Any] = Depends(require_user),
    repo: UserRepository = Depends(get_user_repo),
) -> dict[str, Any]:
    """B-06 登录历史（size 默认 5 最大 50；路由层派生 is_current）。"""
    rows = repo.get_login_history(user["id"], limit=size, offset=(page - 1) * size)
    total = repo.count_login_history(user["id"])
    current_token = _current_device_token(repo, user["id"])
    items = [
        {
            "id": row["id"],
            "login_at": row["login_at"],
            "status": row["status"],
            "device_name": row["device_name"],
            "device_os": row.get("device_os"),
            "ip_address": row.get("ip_address"),
            "ip_location": row.get("ip_location"),
            "is_current": row["device_token"] == current_token,
        }
        for row in rows
    ]
    return ok({"total": total, "page": page, "size": size, "items": items})
