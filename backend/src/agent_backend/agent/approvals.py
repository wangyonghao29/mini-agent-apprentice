"""审批子系统:写入类工具的暂停-等待-恢复。

ApprovalManager 登记 / 查询 / 决议 / 丢弃(内存 dict,id 用 uuid4)。
挂起 = agent 循环 await 一个 asyncio.Event,决议端点 set 它。
审批只存在于内存与 SSE 事件流,不落库,进程重启即丢失。
"""

import asyncio
import uuid
from dataclasses import dataclass, field

from agent_backend.core.exceptions import GoneException
from agent_backend.tools import DiffLine

# 审批等待超时(秒):超时按拒绝处理,避免任务无限挂起
APPROVAL_TIMEOUT = 600


@dataclass
class PendingApproval:
    """一条挂起中的写入审批;decision 为 None = 等待用户。"""

    id: str
    tool: str
    arguments: dict
    diff: list[DiffLine]
    event: asyncio.Event = field(default_factory=asyncio.Event)
    decision: bool | None = None


class ApprovalManager:
    def __init__(self) -> None:
        self._pending: dict[str, PendingApproval] = {}

    def register(
        self, tool: str, arguments: dict, diff: list[DiffLine]
    ) -> PendingApproval:
        approval = PendingApproval(
            id=str(uuid.uuid4()),
            tool=tool,
            arguments=arguments,
            diff=diff,
        )
        self._pending[approval.id] = approval
        return approval

    def get(self, approval_id: str) -> PendingApproval | None:
        return self._pending.get(approval_id)

    def decide(self, approval_id: str, approved: bool) -> None:
        approval = self._pending.get(approval_id)
        if approval is None or approval.decision is not None:
            raise GoneException("审批不存在或已结束")
        approval.decision = approved
        approval.event.set()

    def discard(self, approval_id: str) -> None:
        self._pending.pop(approval_id, None)


approval_manager = ApprovalManager()
