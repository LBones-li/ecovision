"""系统健康/就绪探针（接口设计 N-01/N-02）。

统一响应格式 `{code, message, data}`（接口设计 §2.2）。
- 端点权威：`/api/v1/health`、`/api/v1/ready`（N 模块前缀 /api/v1）
- 探针兼容：根路径 `/health`、`/ready`（Docker / 负载均衡存活检查，任务列表 0.2 简写）
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request

from config import MODEL_VERSION

from ..response import ok

_STARTED_AT = time.time()
_APP_VERSION = "0.1.0"


def _wrap(data: dict[str, Any]) -> dict[str, Any]:
    """统一响应包装（接口设计 §2.2），复用 api/response.ok。"""
    return ok(data)


def _health_data() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": _APP_VERSION,
        "uptime_seconds": int(time.time() - _STARTED_AT),
    }


def _ready_data(request: Request) -> dict[str, Any]:
    # 阶段 0：模型未加载占位；阶段 1 SPIKE 后接入 model_cache 真实状态
    database = "ok" if getattr(request.app.state, "database_ok", False) else "error"
    return {
        "status": "ready" if database == "ok" else "degraded",
        "model_loaded": False,
        "model_version": MODEL_VERSION,
        "device": "cpu",
        "database": database,
    }


# ===== 接口设计权威前缀（/api/v1）=====
router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/health")
def health() -> dict[str, Any]:
    return _wrap(_health_data())


@router.get("/ready")
def ready(request: Request) -> dict[str, Any]:
    return _wrap(_ready_data(request))


# ===== 根路径探针（Docker 兼容）=====
probe = APIRouter(tags=["probe"])


@probe.get("/health")
def health_probe() -> dict[str, Any]:
    return _wrap(_health_data())


@probe.get("/ready")
def ready_probe(request: Request) -> dict[str, Any]:
    return _wrap(_ready_data(request))
