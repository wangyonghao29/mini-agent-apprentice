"""chat 端点:SSE 过程事件流 + 同对话并发守卫 + 停止 + 首轮自动命名。"""

import asyncio
import json
import logging

from fastapi import APIRouter
from pydantic import BaseModel, Field
from starlette.responses import StreamingResponse

from agent_backend import agent, llm, store
from agent_backend.agent.context import ContextTooLongError
from agent_backend.core.exceptions import ConflictException, NotFoundException
from agent_backend.core.response import ApiResponse
from agent_backend.llm import Message
from agent_backend.store import DEFAULT_TITLE

logger = logging.getLogger(__name__)

router = APIRouter()


class ChatRequest(BaseModel):
    conversation_id: str
    message: str = Field(min_length=1, max_length=8000)


running_tasks: dict[str, asyncio.Event] = {}


@router.post("/chat")
async def chat(req: ChatRequest) -> StreamingResponse:
    if req.conversation_id in running_tasks:
        raise ConflictException("该对话已有正在运行的任务，请等待完成或先停止")
    stop_event = asyncio.Event()
    running_tasks[req.conversation_id] = stop_event  # 查表与占位之间无 await

    try:
        # 客户端可直接传新 id,此处自动建对话
        await store.ensure_conversation(req.conversation_id)
        history = await store.load_messages(req.conversation_id)
        user_message: Message = {"role": "user", "content": req.message}
        await store.append_message(req.conversation_id, user_message)
        history.append(user_message)
    except Exception:
        running_tasks.pop(req.conversation_id, None)
        raise

    async def event_generator():
        agen = agent.run_agent(req.conversation_id, history, stop_event)
        try:
            async for event in agen:
                if event["type"] == "done":
                    await store.touch_conversation(req.conversation_id)
                    await _maybe_rename(req.conversation_id, history)
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except ContextTooLongError:
            yield (
                "data: "
                + json.dumps(
                    {
                        "type": "error",
                        "message": "这条消息太长了，超出上下文预算，请缩短后重试",
                    },
                    ensure_ascii=False,
                )
                + "\n\n"
            )
        except Exception:
            # 网络/写库等意外异常(CancelledError 等不走这里,交给 finally 清理):
            # 补发 error 帧,避免前端无提示断流
            logger.exception("对话 %s 的任务异常中断", req.conversation_id)
            yield (
                "data: "
                + json.dumps(
                    {
                        "type": "error",
                        "message": "任务异常中断，请重试；已生成的内容已保留",
                    },
                    ensure_ascii=False,
                )
                + "\n\n"
            )
        finally:
            running_tasks.pop(req.conversation_id, None)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


async def _maybe_rename(conversation_id: str, history: list[Message]) -> None:
    """标题自动化:首轮对话后用一次独立请求,基于第一句用户输入生成 ≤10 字标题。
    失败只告警不影响主流程;标题仍为默认值,下一轮满足条件时再次尝试。"""
    conversation = await store.get_conversation(conversation_id)
    if conversation is None or conversation["title"] != DEFAULT_TITLE:
        return
    first_user = next((m["content"] for m in history if m["role"] == "user"), "")
    if not first_user:
        return
    try:
        title_prompt = (
            "为下面的对话起一个不超过 10 个字的中文标题，概括用户意图。"
            "只输出标题本身，不要引号和标点。"
        )
        reply = await llm.chat(
            [
                {"role": "system", "content": title_prompt},
                {"role": "user", "content": first_user[:200]},
            ],
        )
        # 剥掉模型可能附加的中英文引号,再截取前 10 字
        title = reply["content"].strip().strip("\"'“”‘’「」『』").strip()[:10]
        if title:
            await store.update_conversation_title(conversation_id, title)
    except Exception:
        logger.warning("对话 %s 自动命名失败", conversation_id, exc_info=True)


@router.post("/chat/{conversation_id}/stop")
async def stop_chat(conversation_id: str) -> ApiResponse:
    stop_event = running_tasks.get(conversation_id)
    if stop_event is None:
        raise NotFoundException("该对话没有正在运行的任务")
    stop_event.set()  # 循环在下一迭代顶感知,当步模型调用不打断
    return ApiResponse.ok()
