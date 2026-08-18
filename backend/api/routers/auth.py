"""认证域路由（接口设计 A-01~A-04）。"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends

from repositories.user_repository import UserRepository

from ..deps import get_user_repo, optional_current_user, require_user
from ..response import AppError, ok
from ..schemas.auth import LoginRequest, LogoutRequest, RegisterRequest, to_user_brief
from ..security import create_token, effective_token_secret
from ..settings import get_settings

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _login_history_fields(body: LoginRequest) -> dict[str, Any]:
    return {
        "device_os": body.device_os,
        "user_agent": body.user_agent,
        "ip_address": body.ip_address,
        "ip_location": body.ip_location,
    }


@router.post("/register")
def register(
    body: RegisterRequest,
    repo: UserRepository = Depends(get_user_repo),
) -> dict[str, Any]:
    """A-01 注册：校验顺序 empty → format → exists → password length → confirm match。"""
    username = body.username.strip()
    if not username or not body.password or not body.confirm_password:
        raise AppError(400, "用户名和密码不能为空")
    if not _USERNAME_RE.match(username):
        raise AppError(422, "用户名仅支持字母、数字、下划线，长度3-20位")
    if repo.get_user_by_username(username) is not None:
        raise AppError(409, "用户名已存在")
    if not (6 <= len(body.password) <= 20):
        raise AppError(422, "密码长度须为6-20个字符")
    if re.search(r"[一-鿿]", body.password):
        raise AppError(400, "密码不能包含中文")
    if body.password != body.confirm_password:
        raise AppError(400, "两次输入的密码不一致")
    try:
        user_id = repo.create_user(username, body.password, created_at=_now())
    except sqlite3.IntegrityError:
        raise AppError(422, "用户名已存在")
    user = repo.get_user(user_id)
    return ok({"user": to_user_brief(user)})


@router.post("/login")
def login(
    body: LoginRequest,
    repo: UserRepository = Depends(get_user_repo),
) -> dict[str, Any]:
    """A-02 登录：凭证统一 401；被踢设备 401；成功签发 token + 写登录历史（成败都写）。"""
    now = _now()
    user = repo.get_user_by_username(body.username.strip())
    if user is None or user["password"] != body.password:
        if user is not None:
            repo.add_login_record(
                user_id=user["id"], login_at=now, status="failed",
                device_token=body.device_token, device_name=body.device_name,
                **_login_history_fields(body),
            )
        raise AppError(401, "用户名或密码错误")
    if repo.is_device_revoked(user["id"], body.device_token):
        repo.add_login_record(
            user_id=user["id"], login_at=now, status="failed",
            device_token=body.device_token, device_name=body.device_name,
            **_login_history_fields(body),
        )
        raise AppError(401, "该设备已被下线，请重新登录")
    settings = get_settings()
    token = create_token(
        user["id"],
        effective_token_secret(settings.token_secret),
        settings.token_ttl_hours * 3600,
    )
    repo.add_login_record(
        user_id=user["id"], login_at=now, status="success",
        device_token=body.device_token, device_name=body.device_name,
        **_login_history_fields(body),
    )
    # 统一该设备历史 device_name 为本次语言（切换语言后登录历史语言一致）
    repo.rename_device(user["id"], body.device_token, body.device_name)
    repo.touch_last_login(user["id"], now)
    return ok({"token": token, "user": to_user_brief(user)})


@router.post("/logout")
def logout(
    body: LogoutRequest | None = None,
    user: dict[str, Any] = Depends(require_user),
    repo: UserRepository = Depends(get_user_repo),
) -> dict[str, Any]:
    """A-03 登出：传 device_token 则吊销该设备；不传为无状态登出（服务端 no-op）。"""
    if body is not None and body.device_token:
        repo.revoke_device(user["id"], body.device_token, _now())
    return ok(None)


@router.get("/me")
def me(user: dict[str, Any] | None = Depends(optional_current_user)) -> dict[str, Any]:
    """A-04 当前用户：游客 guest-safe，返回 {authenticated, user}。"""
    if user is None:
        return ok({"authenticated": False, "user": None})
    return ok({"authenticated": True, "user": to_user_brief(user)})
