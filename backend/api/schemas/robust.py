"""鲁棒性域 Pydantic 请求模型（接口设计 I-01）。"""

from __future__ import annotations

from pydantic import BaseModel


class RobustRunRequest(BaseModel):
    image_count: int | None = None
    scenes: list[str] | None = None
