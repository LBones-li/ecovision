"""训练域 Pydantic 请求模型（接口设计 G-01）。"""

from __future__ import annotations

from pydantic import BaseModel


class TrainRequest(BaseModel):
    base_model: str
    epochs: int | None = None
    imgsz: int | None = None
    batch: int | None = None
