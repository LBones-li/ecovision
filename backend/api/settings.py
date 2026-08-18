"""API 层配置（pydantic-settings）。

阶段 0 落地（0.3）：API 层获得类型化 + .env 加载的配置能力。
仅管理 API 层专属配置；全局业务常量仍以 `backend/config.py` 为权威，
本模块**只读复用**（不改动 config.py，遵守 CLAUDE.md 保留清单）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from config import DATABASE_PATH, PROJECT_ROOT


class Settings(BaseSettings):
    """API 层运行配置（环境变量前缀 `WASTE_`，如 `WASTE_AUTH_TOKEN`）。"""

    model_config = SettingsConfigDict(
        env_prefix="WASTE_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI 智能检测平台"
    api_prefix: str = "/api/v1"
    host: str = "0.0.0.0"
    port: int = 8000

    # 部署级鉴权（接口设计 §2.3.1）：外网部署必须设置，内网留空关闭
    auth_token: str = ""

    # 用户登录 token（HMAC 自签，接口设计 §2.3.2）：签名密钥与有效期
    token_secret: str = ""
    token_ttl_hours: int = 72

    # CORS：开发期允许 localhost:5173（Vite dev server）
    cors_origins: list[str] = ["http://localhost:5173"]

    # 数据库路径：默认复用 backend/config.py 的 DATABASE_PATH
    database_path: Path = DATABASE_PATH


@lru_cache
def get_settings() -> Settings:
    return Settings()
