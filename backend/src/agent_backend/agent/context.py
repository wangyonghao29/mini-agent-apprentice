import json
import logging

from agent_backend.llm import Message

logger = logging.getLogger(__name__)


class ContextTooLongError(Exception):
    """单轮就超预算,裁无可裁:上层提示用户缩短内容,而不是 500。"""


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text) * 0.6 + text.count(" ") * 0.3))


def _message_tokens(m: Message) -> int:
    total = estimate_tokens(m.get("content", ""))
    calls = m.get("tool_calls")
    if calls:
        total += estimate_tokens(json.dumps(calls, ensure_ascii=False))
    return total


def _tokens(messages: list[Message]) -> int:
    return sum(_message_tokens(m) for m in messages)


def _split_rounds(
    messages: list[Message],
) -> tuple[Message | None, list[list[Message]]]:
    head = messages[0] if messages and messages[0]["role"] == "system" else None
    rest = messages[1:] if head else messages
    rounds: list[list[Message]] = []
    for m in rest:
        if m["role"] == "user" or not rounds:
            rounds.append([m])
        else:
            rounds[-1].append(m)
    return head, rounds


def _assemble(
    head: Message | None, dropped: int, kept: list[list[Message]]
) -> list[Message]:
    out: list[Message] = []
    if head:
        out.append(head)
    if dropped:
        out.append({"role": "system", "content": f"（较早的 {dropped} 轮对话已省略）"})
    out.extend(m for round_ in kept for m in round_)
    return out


def trim_history(messages: list[Message], budget: int) -> list[Message]:
    if _tokens(messages) <= budget:
        return messages

    head, rounds = _split_rounds(messages)
    kept, dropped = rounds, 0
    while len(kept) > 1 and _tokens(_assemble(head, dropped, kept)) > budget:
        kept = kept[1:]  # 从旧到新逐轮丢弃(每轮验算时带上占位说明的开销)
        dropped += 1
    trimmed = _assemble(head, dropped, kept)
    if _tokens(trimmed) > budget:
        raise ContextTooLongError(
            f"单轮内容已超出上下文预算（约 {_tokens(kept[-1])} tokens"
            f" > 预算 {budget}），请缩短后重试"
        )
    logger.info(
        "上下文超限：裁掉 %d 轮旧对话，%d -> 约 %d tokens（预算 %d）",
        dropped,
        _tokens(messages),
        _tokens(trimmed),
        budget,
    )
    return trimmed
