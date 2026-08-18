"""鉴权依赖注入（接口设计 §2.3 两层鉴权）。

L1 部署级：WASTE_AUTH_TOKEN 非空时全路由 Bearer 校验，豁免仅 register/login。
L2 角色：游客只读（optional_current_user 返回 None）；操作端点 require_user 守卫。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fastapi import Depends, Request

from repositories.recognition_repository import RecognitionRepository
from repositories.settings_repository import SettingsRepository
from repositories.training_repository import TrainingRepository
from repositories.user_repository import UserRepository

from .response import AppError
from .security import decode_token, effective_token_secret
from .settings import get_settings

# 部署级 AUTH_TOKEN 豁免（接口设计 §2.3.1）：注册与登录
AUTH_TOKEN_EXEMPT = ("/auth/register", "/auth/login")


def get_user_repo() -> Iterator[UserRepository]:
    repo = UserRepository(get_settings().database_path)
    try:
        yield repo
    finally:
        repo.close()


def get_recognition_repo() -> Iterator[RecognitionRepository]:
    repo = RecognitionRepository(get_settings().database_path)
    try:
        yield repo
    finally:
        repo.close()


def get_settings_repo() -> Iterator[SettingsRepository]:
    repo = SettingsRepository(get_settings().database_path)
    try:
        yield repo
    finally:
        repo.close()


def get_training_repo() -> Iterator[TrainingRepository]:
    repo = TrainingRepository(get_settings().database_path)
    try:
        yield repo
    finally:
        repo.close()


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    return header.split(" ", 1)[1].strip()


def deploy_auth(request: Request) -> None:
    """L1 部署级 AUTH_TOKEN：空=内网全开；非空=除 register/login 外全路由校验。

    放行条件为 OR：值 == auth_token（部署机器 token）或用户登录 token 签名有效
    （外部部署下用户请求带的是 `Bearer <用户token>`，必须放行）。
    token 来源：Authorization 头（HTTP）或 query `token`。
    由 main.py 的 HTTP middleware 调用（不作用于 WebSocket；WS 在 realtime 内部校验 query token）。
    """
    settings = get_settings()
    if not settings.auth_token:
        return
    path = request.url.path.rstrip("/")
    if path in {settings.api_prefix + exempt for exempt in AUTH_TOKEN_EXEMPT}:
        return
    token = _bearer_token(request)
    if token is None:
        token = request.query_params.get("token")
    if token is None:
        raise AppError(401, "缺少访问令牌")
    if token == settings.auth_token:
        return
    if decode_token(token, effective_token_secret(settings.token_secret)) is not None:
        return
    raise AppError(401, "无效的访问令牌")


def optional_current_user(
    request: Request,
    repo: UserRepository = Depends(get_user_repo),
) -> dict[str, Any] | None:
    """解析 Bearer 用户 token → 用户行；游客/无效 token 返回 None（永不抛错，guest-safe）。"""
    token = _bearer_token(request)
    if token is None:
        return None
    settings = get_settings()
    payload = decode_token(token, effective_token_secret(settings.token_secret))
    if not payload:
        return None
    try:
        user_id = int(payload["user_id"])
    except (KeyError, TypeError, ValueError):
        return None
    return repo.get_user(user_id)


def require_user(
    request: Request,
    repo: UserRepository = Depends(get_user_repo),
) -> dict[str, Any]:
    """操作端点守卫：无 token → 403 游客拦截；token 无效/用户不存在 → 401 凭证失效。"""
    token = _bearer_token(request)
    if token is None:
        raise AppError(403, "游客模式无法执行此操作，请先登录")
    settings = get_settings()
    payload = decode_token(token, effective_token_secret(settings.token_secret))
    if not payload:
        raise AppError(401, "登录已失效，请重新登录")
    try:
        user_id = int(payload["user_id"])
    except (KeyError, TypeError, ValueError):
        raise AppError(401, "登录已失效，请重新登录")
    user = repo.get_user(user_id)
    if user is None:
        raise AppError(401, "登录已失效，请重新登录")
    return user
