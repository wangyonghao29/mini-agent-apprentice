"""审批端点:查询待审请求 + 决定并唤醒挂起的 agent 循环。

与 SSE 是两条不同连接:这里进(HTTP 决议),chat 那边出(事件推送)。
"""

from fastapi import APIRouter
from pydantic import BaseModel

from agent_backend.agent.approvals import approval_manager
from agent_backend.core.exceptions import GoneException
from agent_backend.core.response import ApiResponse

router = APIRouter()


class DecisionRequest(BaseModel):
    approved: bool


@router.get("/approvals/{approval_id}")
async def get_approval(approval_id: str) -> ApiResponse:
    """查询审批详情(decision 为 null 表示等待中);不存在 → 410。"""
    approval = approval_manager.get(approval_id)
    if approval is None:
        raise GoneException("审批不存在或已结束")
    return ApiResponse.ok(
        {
            "id": approval.id,
            "tool": approval.tool,
            "arguments": approval.arguments,
            "diff": approval.diff,
            "decision": approval.decision,
        }
    )


@router.post("/approvals/{approval_id}/decision")
async def decide_approval(approval_id: str, req: DecisionRequest) -> ApiResponse:
    """批准/拒绝:唤醒挂起的循环。
    审批不存在或已决议/被清理 → 410(重复决议同样得到 410,非严格幂等)。"""
    approval_manager.decide(approval_id, req.approved)
    return ApiResponse.ok()
