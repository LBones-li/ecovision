"""设置域 Pydantic 请求模型（接口设计 L-02）。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class SettingUpdateRequest(BaseModel):
    settings: dict[str, Any]
