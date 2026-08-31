import json
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from openai import APIStatusError, AsyncOpenAI
from openai.types.chat import ChatCompletionChunk
from pydantic import BaseModel

from agent_backend.agent.loop import SYSTEM_PROMPT
from agent_backend.core.config import settings
from agent_backend.tools import all_tool_schemas

router = APIRouter(prefix="/debug", tags=["debug"])

# 调试专用客户端:与 llm.client 同一套配置,但独立实例化,互不共享状态
_client = AsyncOpenAI(
    base_url=settings.agent_openai_base_url or None,
    api_key=settings.agent_openai_api_key,
)


class EchoBody(BaseModel):
    """最简入参:一句话 + 思考开关。"""

    question: str = "用一句话介绍你自己"
    # 默认开启;发给端点的是 GLM 形态的 thinking 字段(见 _build_payload)
    thinking: bool = True


def _sse(data: dict) -> str:
    """SSE 帧:data: <json> + 空行。ensure_ascii=False 让中文肉眼可读。"""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _build_payload(body: EchoBody) -> dict:
    """构造线上真实请求体:与实际发给端点的 body 逐字段一致,
    原样放进 request 帧。"""
    return {
        "model": settings.agent_openai_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": body.question},
        ],
        "tools": all_tool_schemas(),
        "stream": True,
        # OpenAI 要求 stream_options 开关才随流返回 usage;个别兼容端点
        # 若不认识该字段会 400——正好从 upstream_error 帧看到,删掉即可
        "stream_options": {"include_usage": True},
        # 思考开关:GLM 兼容端点的字段形态(o 系列用 reasoning_effort,
        # DeepSeek 靠换 reasoner 模型);端点不认识会 400 → 看 upstream_error 帧
        "thinking": {"type": "enabled" if body.thinking else "disabled"},
    }


def _assemble_chunk(
    chunk: ChatCompletionChunk, parts: list[str], assembling: dict[int, dict[str, str]]
) -> str | None:
    """照 agent 循环(_stream_chat_openai)的方式消化一个分片:
    文本增量进 parts,tool_call 按 index 分片累积;返回 finish_reason(若有)。"""
    finish_reason = None
    for choice in chunk.choices:
        finish_reason = choice.finish_reason or finish_reason
        delta = choice.delta
        # reasoning_content(DeepSeek/GLM 思考增量)是类型外扩展字段,
        # 只在 upstream_chunk 帧里可见;与 agent 循环同策略:不进装配结果
        if delta.content:
            parts.append(delta.content)
        for tc in delta.tool_calls or []:
            slot = assembling.setdefault(
                tc.index, {"id": "", "name": "", "arguments": ""}
            )
            if tc.id:
                slot["id"] = tc.id
            if tc.function and tc.function.name:
                slot["name"] = tc.function.name
            if tc.function and tc.function.arguments:
                slot["arguments"] += tc.function.arguments
    return finish_reason


@router.post("/llm-echo")
async def llm_echo(body: EchoBody) -> StreamingResponse:
    """仅用于调试、测试。回显一次真实 LLM 流式请求的完整过程,以 SSE 帧逐个推送。"""

    async def generate() -> AsyncIterator[str]:
        payload = _build_payload(body)
        yield _sse({"type": "request", "body": payload})

        started = time.perf_counter()
        try:
            # thinking 是 OpenAI 规范外的字段,SDK 的 create() 不认,直接
            # **payload 会 TypeError;必须装进 extra_body,SDK 才会把它合并
            # 进请求体顶层——兼容端点私有参数的标准传法
            sdk_fields = {k: v for k, v in payload.items() if k != "thinking"}
            stream = await _client.chat.completions.create(
                **sdk_fields, extra_body={"thinking": payload["thinking"]}
            )
        except APIStatusError as e:
            yield _sse(
                {
                    "type": "upstream_error",
                    "status_code": e.status_code,
                    "body": e.response.text,
                }
            )
            return
        except Exception as e:  # noqa: BLE001  调试接口:错误原样透出
            yield _sse({"type": "error", "error": f"{type(e).__name__}: {e}"})
            return

        parts: list[str] = []
        assembling: dict[int, dict[str, str]] = {}  # index -> {id, name, arguments}
        finish_reason = None
        usage = None
        chunk_count = 0
        try:
            async for chunk in stream:
                chunk_count += 1
                yield _sse({"type": "upstream_chunk", "chunk": chunk.model_dump()})
                fr = _assemble_chunk(chunk, parts, assembling)
                finish_reason = fr or finish_reason
                if chunk.usage:  # 开了 include_usage 后通常只有最后一个分片带
                    usage = chunk.usage.model_dump()
        except Exception as e:  # noqa: BLE001
            yield _sse({"type": "error", "error": f"{type(e).__name__}: {e}"})
            return

        assembled: dict = {"role": "assistant", "content": "".join(parts)}
        if assembling:
            assembled["tool_calls"] = [
                {
                    "id": slot["id"],
                    "type": "function",
                    "function": {"name": slot["name"], "arguments": slot["arguments"]},
                }
                for _, slot in sorted(assembling.items())
            ]
        yield _sse(
            {
                "type": "final",
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
                "chunk_count": chunk_count,
                "finish_reason": finish_reason,
                "usage": usage,
                "assembled_message": assembled,
            }
        )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
