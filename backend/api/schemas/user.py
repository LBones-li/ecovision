"""用户域 Pydantic 请求模型（接口设计 B-02/B-03）。"""

from __future__ import annotations

from pydantic import BaseModel


class ProfileUpdateRequest(BaseModel):
    nickname: str | None = None
    email: str | None = None
    phone: str | None = None
    two_factor_enabled: bool | None = None
    avatar: str | None = None


class PasswordChangeRequest(BaseModel):
    old_password: str
    new_password: str
    confirm_password: str
