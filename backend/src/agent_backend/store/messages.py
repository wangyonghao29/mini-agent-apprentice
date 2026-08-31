import json
from collections.abc import Sequence
from typing import Literal, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_backend.llm import Message
from agent_backend.store.database import with_db
from agent_backend.store.models import MessageRow


async def append_message(conversation_id: str, msg: Message) -> None:
    """追加一条协议消息;tool_calls 序列化为 JSON 文本存入"""
    calls = msg.get("tool_calls")
    tool_calls_json = json.dumps(calls, ensure_ascii=False) if calls else None

    async def op(db: AsyncSession) -> None:
        db.add(
            MessageRow(
                conversation_id=conversation_id,
                role=msg["role"],
                content=msg.get("content", ""),
                tool_calls=tool_calls_json,
                tool_call_id=msg.get("tool_call_id"),
            )
        )

    await with_db(op)


async def load_messages(conversation_id: str) -> list[Message]:
    """按写入顺序还原协议消息"""

    async def op(db: AsyncSession) -> Sequence[MessageRow]:
        return (
            (
                await db.execute(
                    select(MessageRow)
                    .where(MessageRow.conversation_id == conversation_id)
                    .order_by(MessageRow.id)
                )
            )
            .scalars()
            .all()
        )

    rows = await with_db(op)
    return _repair_orphan_tool_calls([_row_to_message(r) for r in rows])


def _row_to_message(row: MessageRow) -> Message:
    """行 → 协议消息的纯映射;session 已关闭,读的是对象上已加载的属性。"""
    # 表上的 CHECK 约束已保证 role 合法,这里只是把 str 收窄回字面量联合
    role = cast(Literal["user", "assistant", "tool", "system"], row.role)
    msg: Message = {"role": role, "content": row.content}
    if row.tool_calls is not None:
        msg["tool_calls"] = json.loads(row.tool_calls)
    if row.tool_call_id is not None:
        msg["tool_call_id"] = row.tool_call_id
    return msg


def _synthesized_result(call_id: str) -> Message:
    """给悬空 tool_call 合成的占位结果:如实告诉模型"这个调用没有结果"。

    不伪造内容——模型据此知道上次任务断在这里,会自行调整。"""
    return {
        "role": "tool",
        "tool_call_id": call_id,
        "content": json.dumps({"error": "该调用因中断没有结果"}),
    }


def _repair_orphan_tool_calls(messages: list[Message]) -> list[Message]:
    """兜底修复孤儿 tool_call(纯函数,不碰数据库,可独立测试)。

    依据的协议不变量:tool 结果必须紧跟其 assistant 调用。所以只要出现一条
    不是"悬空调用的结果"的新消息(用户新发言/新的 assistant 轮),pending 里
    的调用就永远等不到结果了,立即补上合成结果再放行。"""
    out: list[Message] = []
    pending: list[str] = []  # 已发起、还没等到回传结果的 tool_call id

    for msg in messages:
        call_id = msg.get("tool_call_id")
        if msg["role"] == "tool" and call_id in pending:
            pending.remove(call_id)  # 正常路径:结果准时到达,配对成功
            out.append(msg)
            continue

        # 走到这里 = 新消息不是那些悬空调用的结果:先补齐,再处理新消息
        out.extend(_synthesized_result(cid) for cid in pending)
        pending = [tc["id"] for tc in msg.get("tool_calls") or []]
        out.append(msg)

    out.extend(_synthesized_result(cid) for cid in pending)  # 对话以悬空调用收尾
    return out
