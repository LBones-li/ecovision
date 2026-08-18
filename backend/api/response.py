"""统一响应包装与异常处理（接口设计 §2.2 信封 / §2.6 错误码）。

所有业务端点返回 `{code, message, data}`，HTTP 状态码 == 业务 code。
异常统一由 register_exception_handlers 捕获并转为信封，不泄露内部堆栈。
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


def ok(data: Any = None, message: str = "success", code: int = 200) -> dict[str, Any]:
    """成功信封 {code, message, data}。"""
    return {"code": code, "message": message, "data": data}


def err(code: int, message: str, data: Any = None) -> dict[str, Any]:
    """失败信封，data 默认 None（序列化为 JSON null）。"""
    return {"code": code, "message": message, "data": data}


class AppError(Exception):
    """业务错误：HTTP 状态码即业务 code，message 即响应 message。"""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def register_exception_handlers(app: FastAPI) -> None:
    """统一异常 → 信封。注册顺序：业务 → 参数校验 → 标准 HTTP → 兜底。"""

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.code, content=err(exc.code, exc.message))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # 请求体缺字段 / 类型错误统一 422（契约 §2.6）
        return JSONResponse(status_code=422, content=err(422, "请求参数校验失败"))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else str(exc.status_code)
        return JSONResponse(status_code=exc.status_code, content=err(exc.status_code, message))

    @app.exception_handler(Exception)
    async def _unhandled_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error: %s", exc)
        return JSONResponse(status_code=500, content=err(500, "服务器内部错误"))
