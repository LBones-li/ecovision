"""HMAC 自签 token（认证凭证，接口设计 §2.3.2）。

payload 仅 `{user_id, exp}`；`base64url(json) + hmac-sha256` 签名。
- 标准库实现，无 JWT 依赖
- 签名用 `hmac.compare_digest` 防时序侧信道
- 设备下线（revoke）不在此校验，仅在 login 时用 is_device_revoked 拦截（契约 A-02）
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from config import PROJECT_ROOT


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def effective_token_secret(token_secret: str = "") -> str:
    """token 签名密钥：显式配置优先；空则从项目根派生稳定默认（开发重启不失效）。

    生产环境必须通过环境变量 WASTE_TOKEN_SECRET 显式设置。
    """
    if token_secret:
        return token_secret
    return hashlib.sha256(f"waste-classification::{PROJECT_ROOT}".encode()).hexdigest()


def create_token(user_id: int, secret: str, ttl_seconds: int) -> str:
    """签发 token：payload = {user_id, exp}。"""
    payload = {"user_id": user_id, "exp": int(time.time()) + ttl_seconds}
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def decode_token(token: str, secret: str) -> dict[str, Any] | None:
    """解签 token：签名无效 / 已过期 / 结构非法返回 None。"""
    try:
        body, sig = token.rsplit(".", 1)
    except ValueError:
        return None
    expected = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None
    try:
        payload = json.loads(_b64url_decode(body))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict) or "user_id" not in payload:
        return None
    exp = payload.get("exp")
    if exp is not None and exp < time.time():
        return None
    return payload
