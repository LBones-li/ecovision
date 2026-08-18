"""认证域 Pydantic 请求模型与 UserBrief 序列化（接口设计 A-01~A-04）。

- 请求模型供 /docs 自动生成文档（接口设计 §2.5 字段约束）
- to_user_brief：DB 行 → 契约字段，letter 派生、two_factor_enabled 转 bool、响应永不含 password
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class RegisterRequest(BaseModel):
    username: str
    password: str
    confirm_password: str


class LoginRequest(BaseModel):
    username: str
    password: str
    device_token: str
    device_name: str
    device_os: str | None = None
    user_agent: str | None = None
    ip_address: str | None = None
    ip_location: str | None = None


class LogoutRequest(BaseModel):
    device_token: str | None = None


def to_user_brief(row: dict[str, Any]) -> dict[str, Any]:
    """DB 用户行 → UserBrief 契约字段（openapi.yaml components/schemas/UserBrief）。"""
    username = row.get("username") or ""
    nickname = row.get("nickname")
    letter_source = nickname or username
    return {
        "id": row["id"],
        "username": username,
        "role": row.get("role", "user"),
        "nickname": nickname,
        "letter": letter_source[0] if letter_source else None,
        "email": row.get("email"),
        "phone": row.get("phone"),
        "two_factor_enabled": bool(row.get("two_factor_enabled", 0)),
        "avatar_path": row.get("avatar_path"),
        "created_at": row["created_at"],
        "last_login_at": row.get("last_login_at"),
    }
