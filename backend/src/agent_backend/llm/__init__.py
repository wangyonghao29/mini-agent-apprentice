"""LLM 统一入口与双协议适配(OpenAI/Anthropic),公开 API 在此 re-export。"""

from agent_backend.llm.client import (
    Message,
    StreamMessageEvent,
    StreamTextEvent,
    StreamThinkingEvent,
    ToolCall,
    ToolCallFunction,
    chat,
    stream_chat,
)

__all__ = [
    "Message",
    "StreamMessageEvent",
    "StreamThinkingEvent",
    "StreamTextEvent",
    "ToolCall",
    "ToolCallFunction",
    "chat",
    "stream_chat",
]
