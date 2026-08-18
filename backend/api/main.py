"""FastAPI 应用入口（backend/api/main.py）。

阶段 0 脚手架（0.2 / RA-01）：
- lifespan：启动时校验数据库连通性（复用 repositories/database.py，不 import services）
- CORS：开发期允许 localhost:5173
- 路由注册：健康/就绪探针（接口设计 N-01/N-02）
- /docs 自动生成（FastAPI 内置）

⚠️ 运行约束：uvicorn 必须单 worker（--workers 1），见 CLAUDE.md 后端约束。
启动示例（backend/ 目录下）：
    conda activate waste-yolo-gpu
    uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1 --reload
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import __version__
from .deps import deploy_auth
from .response import AppError, err, register_exception_handlers
from .routers import auth, detect, evaluate, files, health, logs, realtime, records, reports, robust, sessions, stats, training, user
from .routers import settings as settings_router
from .settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时初始化数据库连通（仅建现有 schema，不改动既有逻辑）。"""
    settings = get_settings()
    try:
        from repositories.database import initialize_database

        initialize_database(settings.database_path)
        app.state.database_ok = True
    except Exception:  # noqa: BLE001 - 探针兜底，启动不因 DB 异常崩溃
        app.state.database_ok = False
    yield


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # L1 部署级鉴权：HTTP middleware（不作用于 WebSocket；WS 在 realtime 内部校验 query token）
    @app.middleware("http")
    async def _deploy_auth_middleware(request: Request, call_next):
        try:
            deploy_auth(request)
        except AppError as exc:
            return JSONResponse(status_code=exc.code, content=err(exc.code, exc.message))
        return await call_next(request)

    # 统一异常 → {code, message, data} 信封（接口设计 §2.2）
    register_exception_handlers(app)

    # 业务路由：认证 / 识别 / 实时 WS / 统计 / 日志 / 评估 / 记录 / 会话 / 设置 / 用户 / 报表（阶段 4 + 7）
    app.include_router(auth.router)
    app.include_router(detect.router)
    app.include_router(realtime.router)
    app.include_router(stats.router)
    app.include_router(logs.router)
    app.include_router(evaluate.router)
    app.include_router(records.router)
    app.include_router(sessions.router)
    app.include_router(settings_router.router)
    app.include_router(user.router)
    app.include_router(reports.router)
    app.include_router(training.router)
    app.include_router(robust.router)
    app.include_router(files.router)

    # 健康/就绪：接口设计权威前缀 /api/v1 + Docker 根路径探针兼容
    app.include_router(health.router)
    app.include_router(health.probe)

    return app


app = create_app()
