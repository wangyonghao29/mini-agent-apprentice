import json
from collections.abc import AsyncIterator, Iterable
from typing import Literal, NotRequired, TypedDict, cast

from anthropic import NOT_GIVEN, AsyncAnthropic, Omit
from anthropic.types import Message as AnthropicMessage
from anthropic.types import (
    MessageParam,
    TextBlockParam,
    ThinkingConfigParam,
    ToolUnionParam,
)
from openai import NOT_GIVEN as OPENAI_NOT_GIVEN
from openai import AsyncOpenAI
from openai import Omit as OPENAI_OMIT
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolUnionParam

from agent_backend.core.config import settings


class ToolCallFunction(TypedDict):
    name: str
    arguments: str  # JSON 字符串(沿 OpenAI 形态:规范格式不做对象化)


class ToolCall(TypedDict):
    id: str
    type: Literal["function"]
    function: ToolCallFunction


class Message(TypedDict):
    """规范格式 messages 的元素(沿 OpenAI 形态)。
    role 与 content 恒存在、必填;两个工具字段按角色可选。"""

    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_calls: NotRequired[list[ToolCall]]  # assistant 发起调用时携带,原样保留
    tool_call_id: NotRequired[str]  # role=="tool" 时与 assistant.tool_calls[].id 配对


class StreamThinkingEvent(TypedDict):
    """思考增量:推理模型的 reasoning 流"""

    type: Literal["thinking"]
    delta: str


class StreamTextEvent(TypedDict):
    """文本增量"""

    type: Literal["text"]
    delta: str


class StreamMessageEvent(TypedDict):
    """流结束事件"""

    type: Literal["message"]
    message: Message


StreamEvent = StreamThinkingEvent | StreamTextEvent | StreamMessageEvent

# 单次请求的最大输出 token 上限;AGENT_THINKING_BUDGET 须小于该值
MAX_OUTPUT_TOKENS = 4096

_openai_client = AsyncOpenAI(
    base_url=settings.agent_openai_base_url or None,
    api_key=settings.agent_openai_api_key,
)
_anthropic_client = AsyncAnthropic(
    base_url=settings.agent_anthropic_base_url or None,
    api_key=settings.agent_anthropic_api_key,
)


async def chat(messages: list[Message], tools: list[dict] | None = None) -> Message:
    """非流式单次请求"""
    provider = settings.agent_provider
    if provider == "openai":
        return await _chat_openai(messages, tools)
    if provider == "anthropic":
        return await _chat_anthropic(messages, tools)
    raise RuntimeError(f"未知的 AGENT_PROVIDER={provider!r}，可选：openai / anthropic")


def stream_chat(
    messages: list[Message], tools: list[dict] | None = None
) -> AsyncIterator[StreamEvent]:
    """流式请求"""
    provider = settings.agent_provider
    if provider == "openai":
        return _stream_chat_openai(messages, tools)
    if provider == "anthropic":
        return _stream_chat_anthropic(messages, tools)
    raise RuntimeError(f"未知的 AGENT_PROVIDER={provider!r}，可选：openai / anthropic")


# ---------- OpenAI 适配器 ----------


async def _chat_openai(messages: list[Message], tools: list[dict] | None) -> Message:
    response = await _openai_client.chat.completions.create(
        model=settings.agent_openai_model,
        messages=cast(list[ChatCompletionMessageParam], messages),
        tools=cast(
            Iterable[ChatCompletionToolUnionParam] | OPENAI_OMIT,
            tools if tools else OPENAI_NOT_GIVEN,
        ),
    )
    msg = response.choices[0].message
    out: Message = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        calls: list[ToolCall] = []
        for c in msg.tool_calls:
            if c.type != "function":
                continue
            calls.append(
                {
                    "id": c.id,
                    "type": "function",
                    "function": {
                        "name": c.function.name,
                        "arguments": c.function.arguments,
                    },
                }
            )
        out["tool_calls"] = calls
    return out


async def _stream_chat_openai(
    messages: list[Message], tools: list[dict] | None
) -> AsyncIterator[StreamEvent]:
    response = await _openai_client.chat.completions.create(
        model=settings.agent_openai_model,
        messages=cast(list[ChatCompletionMessageParam], messages),
        tools=cast(
            Iterable[ChatCompletionToolUnionParam] | OPENAI_OMIT,
            tools if tools else OPENAI_NOT_GIVEN,
        ),
        stream=True,
    )
    parts: list[str] = []
    assembling: dict[int, dict[str, str]] = {}  # index -> {id, name, arguments}
    async for chunk in response:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        reasoning = getattr(delta, "reasoning_content", None)
        if reasoning:
            yield {"type": "thinking", "delta": reasoning}
        if delta.content:
            parts.append(delta.content)
            yield {"type": "text", "delta": delta.content}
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
    message: Message = {"role": "assistant", "content": "".join(parts)}
    if assembling:
        message["tool_calls"] = [
            {
                "id": slot["id"],
                "type": "function",
                "function": {
                    "name": slot["name"],
                    "arguments": slot["arguments"],
                },
            }
            for _, slot in sorted(assembling.items())
        ]
    yield {"type": "message", "message": message}


# ---------- Anthropic 适配器(工具定义解包、历史转 blocks、响应转回规范格式) ----------


def _to_anthropic_tools(tools: list[dict] | None) -> Iterable[ToolUnionParam] | Omit:
    """规范 schema(function 嵌套形态)→ Anthropic 工具定义(扁平形态);无工具时省参。"""
    if not tools:
        return cast("Iterable[ToolUnionParam] | Omit", NOT_GIVEN)
    converted = [
        {
            "name": t["function"]["name"],
            "description": t["function"]["description"],
            "input_schema": t["function"]["parameters"],
        }
        for t in tools
    ]
    return cast("Iterable[ToolUnionParam] | Omit", converted)


def _anthropic_to_message(response: AnthropicMessage) -> Message:
    """Anthropic 响应 -> 规范消息:text 拼 content,tool_use 转 tool_calls。"""
    out: Message = {"role": "assistant", "content": ""}
    tool_calls: list[ToolCall] = []
    for block in response.content:
        if block.type == "text":
            out["content"] += block.text
        elif block.type == "tool_use":  # 参数对象 -> JSON 字符串
            tool_calls.append(
                {
                    "id": block.id,
                    "type": "function",
                    "function": {
                        "name": block.name,
                        "arguments": json.dumps(block.input),
                    },
                }
            )
    if tool_calls:
        out["tool_calls"] = tool_calls
    return out


def _to_anthropic_messages(messages: list[Message]) -> list[MessageParam]:
    """规范 -> Anthropic 消息序列。

    没有 tool 角色:tool 消息并入紧随其后的 user 消息(其后是 assistant
    或结尾时,补一条纯 tool_result 的 user 消息承载);最后合并连续同角色
    (Anthropic 要求 user/assistant 严格交替,否则 400)。
    """
    converted: list[dict] = []
    pending_results: list[dict] = []  # 待并入下一条 user 消息的 tool_result blocks

    for m in messages:
        role = m["role"]
        if role == "tool":
            if "tool_call_id" not in m:  # 类型收窄 + 防御孤儿 tool 消息
                raise ValueError("tool 消息缺少 tool_call_id，无法配对 tool_result")
            pending_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": m["tool_call_id"],
                    "content": m["content"],
                }
            )
            continue
        if role == "user":
            blocks = pending_results + [{"type": "text", "text": m["content"]}]
            pending_results = []
        else:  # assistant
            if pending_results:
                converted.append({"role": "user", "content": pending_results})
                pending_results = []
            blocks = _assistant_blocks(m)
        converted.append({"role": role, "content": blocks})

    if pending_results:  # 消息以 tool 结尾(带结果再问):补一条 user 消息承载
        converted.append({"role": "user", "content": pending_results})

    merged: list[dict] = []
    for msg in converted:
        if merged and merged[-1]["role"] == msg["role"]:
            merged[-1]["content"] = merged[-1]["content"] + msg["content"]
        else:
            merged.append(msg)
    # 中间结构按 blocks 动态拼接,不便逐项标注;出口处断言整体契约
    return cast(list[MessageParam], merged)


def _assistant_blocks(m: Message) -> list[dict]:
    """assistant -> content blocks:文本 + tool_use(arguments 转对象)。"""
    blocks = [{"type": "text", "text": m["content"]}] if m.get("content") else []
    blocks.extend(
        {
            "type": "tool_use",
            "id": tc["id"],
            "name": tc["function"]["name"],
            "input": json.loads(tc["function"]["arguments"]),
        }
        for tc in m.get("tool_calls", [])
    )
    return blocks


def _split_system(messages: list[Message]) -> tuple[str, list[Message]]:
    """Anthropic 要求 system 是顶层参数:抽出 system 文本,返回剩余消息。"""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    return system, [m for m in messages if m["role"] != "system"]


async def _chat_anthropic(messages: list[Message], tools: list[dict] | None) -> Message:
    system, non_system = _split_system(messages)
    response = await _anthropic_client.messages.create(
        model=settings.agent_anthropic_model,
        # Omit 是 SDK 新哨兵类型:参数联合按 Omit 标注,运行时同样接受 NOT_GIVEN
        system=cast(str | Iterable[TextBlockParam] | Omit, system or NOT_GIVEN),
        messages=_to_anthropic_messages(non_system),
        max_tokens=MAX_OUTPUT_TOKENS,
        tools=_to_anthropic_tools(tools),
    )
    return _anthropic_to_message(response)


def _thinking_param() -> "ThinkingConfigParam | Omit":
    """anthropic 协议的 thinking 开关:关闭时省参(端点按模型默认行为)。"""
    if not settings.agent_thinking:
        return cast("ThinkingConfigParam | Omit", NOT_GIVEN)
    return {"type": "enabled", "budget_tokens": settings.agent_thinking_budget}


async def _stream_chat_anthropic(
    messages: list[Message], tools: list[dict] | None
) -> AsyncIterator[StreamEvent]:
    """Anthropic 流式适配器:遍历原始流事件取增量的原因是 text_stream
    只吐文本——thinking 块的 thinking_delta 拿不到。思考只转发不落消息;
    结束后 get_final_message 复用非流式转换(它只取 text/tool_use 块)。"""
    system, non_system = _split_system(messages)
    async with _anthropic_client.messages.stream(
        model=settings.agent_anthropic_model,
        system=cast(str | Iterable[TextBlockParam] | Omit, system or NOT_GIVEN),
        messages=_to_anthropic_messages(non_system),
        max_tokens=MAX_OUTPUT_TOKENS,
        tools=_to_anthropic_tools(tools),
        thinking=cast("ThinkingConfigParam | Omit", _thinking_param()),
    ) as stream:
        async for event in stream:
            if event.type != "content_block_delta":
                continue
            if event.delta.type == "thinking_delta":
                yield {"type": "thinking", "delta": event.delta.thinking}
            elif event.delta.type == "text_delta":
                yield {"type": "text", "delta": event.delta.text}
        final = await stream.get_final_message()
    yield {"type": "message", "message": _anthropic_to_message(final)}
