"""统一响应封皮:所有端点的成功/失败都包成 ApiResponse 返回。

HTTP 状态码表达传输层语义(404/409/410…),业务结果码 code 表达
成败本身——前端拿 4xx/5xx 做通用提示,拿 code 做业务分支。
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ResultCode(StrEnum):
    SUCCESS = "success"
    FAIL = "fail"


class ApiResponse(BaseModel):
    code: ResultCode = ResultCode.SUCCESS
    message: str = ""
    data: Any = Field(default_factory=dict)

    @classmethod
    def ok(cls, data: Any = None, message: str = "") -> "ApiResponse":
        return cls(
            message=message,
            data=data if data is not None else {},
        )

    @classmethod
    def fail(cls, message: str = "", data: Any = None) -> "ApiResponse":
        return cls(
            code=ResultCode.FAIL,
            message=message,
            data=data if data is not None else {},
        )
