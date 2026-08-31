"""应用异常与全局异常处理器:业务代码只管抛 AppException 子类,
这里统一转成 ApiResponse 封皮的 JSON 响应,端点里不再手写 try/except。"""

import logging
from typing import Any, ClassVar, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ExceptionHandler

from agent_backend.core.response import ApiResponse

logger = logging.getLogger(__name__)


class AppException(Exception):
    """业务异常基类:子类用 http_status 声明语义化状态码。"""

    http_status: ClassVar[int] = 400

    def __init__(self, message: str = "", data: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.data = data if data is not None else {}


class NotFoundException(AppException):
    http_status: ClassVar[int] = 404


class ConflictException(AppException):
    http_status: ClassVar[int] = 409


class GoneException(AppException):
    """资源不存在或已结束(如审批已决议/超时被清理),相关决策不再生效。"""

    http_status: ClassVar[int] = 410


def register_exception_handlers(app: FastAPI) -> None:

    async def handle_app(request: Request, e: AppException):
        resp = ApiResponse.fail(message=e.message, data=e.data)
        return JSONResponse(status_code=e.http_status, content=resp.model_dump())

    async def handle_http(request: Request, e: StarletteHTTPException):
        # FastAPI/Starlette 自身抛的 404/405 等也统一封皮,前端只有一种错误形状
        resp = ApiResponse.fail(message=str(e.detail))
        return JSONResponse(status_code=e.status_code, content=resp.model_dump())

    async def handle_validation(request: Request, e: RequestValidationError):
        resp = ApiResponse.fail(message="请求参数校验失败", data={"errors": e.errors()})
        return JSONResponse(status_code=422, content=resp.model_dump())

    async def handle_unknown(request: Request, e: Exception):
        # 兜底:不把内部细节暴露给客户端,但完整堆栈进日志供排查
        logger.exception("未处理异常: %s", e)
        resp = ApiResponse.fail(message="服务器内部错误")
        return JSONResponse(status_code=500, content=resp.model_dump())

    # 处理器按具体异常类收窄参数,注册点用 cast 声明签名兼容(FastAPI 官方文档用法)
    handlers: list[tuple[type[Exception], ExceptionHandler]] = [
        (AppException, cast(ExceptionHandler, handle_app)),
        (StarletteHTTPException, cast(ExceptionHandler, handle_http)),
        (RequestValidationError, cast(ExceptionHandler, handle_validation)),
        (Exception, cast(ExceptionHandler, handle_unknown)),
    ]
    for exc, handler in handlers:
        app.add_exception_handler(exc, handler)
