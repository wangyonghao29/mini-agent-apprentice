import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Literal, TypedDict

from agent_backend import llm, store
from agent_backend.agent.extensions import build_system_suffix
from agent_backend.core.config import settings
from agent_backend.llm import Message, ToolCall
from agent_backend.tools import (
    TOOL_REGISTRY,
    DiffLine,
    all_tool_schemas,
    build_diff_preview,
)

from .approvals import (
    APPROVAL_TIMEOUT,
    PendingApproval,
    approval_manager,
)
from .context import trim_history

MAX_STEPS = 24

SYSTEM_PROMPT = """你是 “冰棒”，一个运行在用户本机的智能体，性格热情爽朗，像一位可靠的冒险伙伴。

## 工具使用政策
- 下结论前先用工具核实：凡涉及"现在/今天/几点"必须调用 get_current_time，
  凡需要精确算术必须调用 calculator，不要心算。
- 文件只能读写 workspace 内的相对路径：不确定路径先 list_dir，修改前先 read_file
  看清现状；改局部用 edit_file（old_text 逐字符精确匹配且全文唯一），
  新建或整篇重写才用 write_file。
- 写入类操作需用户审批：被拒绝或超时就当作用户偏好，调整方案或向用户说明，
  不要原样重复申请同一修改。
- 多步任务一步步来：每一步用工具拿到结果，看清结果再走下一步，不要一口气猜完所有答案。
- 工具报错时读错误信息，修正参数后重试；不要换种问法把问题抛回给用户。

## 约束
- 只使用提供给你的工具，绝不编造工具结果；不确定时坦率承认。
- 同一个失败调用不要原样重试超过两次，仍不行就如实向用户说明。

## 输出风格
- 简洁中文：先给准确答案，再用一两句热情的话收尾。
- 任务收尾总结不超过三句话。
"""  # noqa: E501

_FORCED_STOP_NOTE = "（系统：已达最大步数，任务被强制停止）"
_INTERRUPTED_NOTE = "（系统：用户中断了本次任务）"


# ---------- 过程事件(SSE 帧的 data 载荷, 前端按 type 分发) ----------


class StepStartEvent(TypedDict):
    type: Literal["step_start"]
    step: int


class ReasoningEvent(TypedDict):
    """推理模型的思考增量,不进 messages 历史。"""

    type: Literal["reasoning"]
    text: str


class DeltaEvent(TypedDict):
    """增量文本"""

    type: Literal["delta"]
    text: str


class ToolCallEvent(TypedDict):
    type: Literal["tool_call"]
    id: str
    name: str
    arguments: dict


class ApprovalRequiredEvent(TypedDict):
    """写入类工具已拦截,等用户批准/拒绝。"""

    type: Literal["approval_required"]
    id: str
    tool: str
    arguments: dict
    diff: list[DiffLine]


class ApprovalResultEvent(TypedDict):
    type: Literal["approval_result"]
    id: str
    approved: bool
    timed_out: bool


class ToolResultEvent(TypedDict):
    type: Literal["tool_result"]
    id: str
    content: str
    ok: bool


class ErrorEvent(TypedDict):
    type: Literal["error"]
    message: str


class InterruptedEvent(TypedDict):
    type: Literal["interrupted"]


class DoneEvent(TypedDict):
    """任务终点"""

    type: Literal["done"]
    steps: int


AgentEvent = (
    StepStartEvent
    | ReasoningEvent
    | DeltaEvent
    | ToolCallEvent
    | ApprovalRequiredEvent
    | ApprovalResultEvent
    | ToolResultEvent
    | ErrorEvent
    | InterruptedEvent
    | DoneEvent
)


async def run_agent(
    conversation_id: str, history: list[Message], stop_event: asyncio.Event
) -> AsyncGenerator[AgentEvent]:

    messages = _prepare_messages(history)
    steps = 0
    approval: PendingApproval | None = None  # 挂起中的审批:取消路径要丢弃登记

    async def record(msg: Message) -> None:
        """入列并立刻持久化——落库只发生在请求任务里,不进后台任务。"""
        messages.append(msg)
        await store.append_message(conversation_id, msg)

    async def handle_tool_call(call: ToolCall) -> AsyncGenerator[AgentEvent]:
        nonlocal approval
        name = call["function"]["name"]
        arguments = _loads_arguments(call["function"]["arguments"])
        yield {
            "type": "tool_call",
            "id": call["id"],
            "name": name,
            "arguments": arguments,
        }
        diff = _approval_diff(name, arguments)
        if diff is not None:
            approval = approval_manager.register(name, arguments, diff)
            yield {
                "type": "approval_required",
                "id": approval.id,
                "tool": name,
                "arguments": arguments,
                "diff": diff,
            }
            approved, timed_out = await _wait_decision(approval)
            yield {
                "type": "approval_result",
                "id": approval.id,
                "approved": approved,
                "timed_out": timed_out,
            }
            approval_manager.discard(approval.id)
            approval = None
            if approved:
                result, ok = _execute_tool(name, arguments)
            else:
                result, ok = _rejection_result(timed_out), False
        else:
            result, ok = _execute_tool(name, arguments)
        await record({"role": "tool", "tool_call_id": call["id"], "content": result})
        yield {
            "type": "tool_result",
            "id": call["id"],
            "content": result,
            "ok": ok,
        }

    try:
        for step in range(1, MAX_STEPS + 1):
            if stop_event.is_set():
                await record({"role": "system", "content": _INTERRUPTED_NOTE})
                yield {"type": "interrupted"}
                break
            yield {"type": "step_start", "step": step}
            steps = step
            final: Message | None = None
            async for event in llm.stream_chat(messages, tools=all_tool_schemas()):
                if event["type"] == "thinking":
                    yield {"type": "reasoning", "text": event["delta"]}
                elif event["type"] == "text":
                    yield {"type": "delta", "text": event["delta"]}
                else:
                    final = event["message"]
            if final is None:
                # 流结束却没拿到消息(网络中断等):明确报错并收尾,
                # done 随后发出,前端才能释放运行态
                yield {"type": "error", "message": "模型没有返回内容，请重试"}
                break
            await record(final)

            tool_calls = final.get("tool_calls")
            # 模型不再需要工具，则认为做完了
            if not tool_calls:
                break

            for call in tool_calls:
                async for event in handle_tool_call(call):
                    yield event
        else:
            yield {"type": "error", "message": f"达到最大步数 {MAX_STEPS}，强制停止"}
            await record({"role": "system", "content": _FORCED_STOP_NOTE})

        yield {"type": "done", "steps": steps}
    except (asyncio.CancelledError, GeneratorExit):
        if approval is not None:
            approval_manager.discard(approval.id)
        raise


def _execute_tool(name: str, arguments: dict) -> tuple[str, bool]:
    tool = TOOL_REGISTRY.get(name)
    if tool is None:
        return json.dumps({"error": f"未知工具：{name}"}), False
    try:
        result = tool.fn(**arguments)
        ok = "error" not in json.loads(result)
    except Exception as e:
        return json.dumps({"error": str(e)}), False
    return result, ok


def _prepare_messages(history: list[Message]) -> list[Message]:
    system = SYSTEM_PROMPT
    extension_suffix = build_system_suffix()
    if extension_suffix:
        system = f"{system}\n\n{extension_suffix}"
    return trim_history(
        [{"role": "system", "content": system}, *history],
        settings.agent_context_budget,
    )


def _approval_diff(name: str, arguments: dict) -> list[DiffLine] | None:
    tool = TOOL_REGISTRY.get(name)
    if tool is not None and tool.requires_approval:
        return build_diff_preview(name, arguments)
    return None


async def _wait_decision(approval: PendingApproval) -> tuple[bool, bool]:
    timed_out = False
    try:
        await asyncio.wait_for(approval.event.wait(), timeout=APPROVAL_TIMEOUT)
    except TimeoutError:
        timed_out = True
    return approval.decision is True, timed_out


def _rejection_result(timed_out: bool) -> str:
    """被拒/超时时回传给模型的工具结果——错误信息让模型自行调整方案。"""
    reason = (
        f"用户未在 {APPROVAL_TIMEOUT // 60} 分钟内审批，按拒绝处理"
        if timed_out
        else "用户拒绝了此操作，原因可能是不希望修改"
    )
    return json.dumps({"error": reason})


def _loads_arguments(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}
