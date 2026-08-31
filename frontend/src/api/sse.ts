/**
 * streamChat——手写 SSE 客户端（fetch + ReadableStream）。
 * 不用 EventSource：仅支持 GET、不能携带 JSON body。
 */
import { ApiError } from "./client";
import type { AgentEvent } from "./types";

export interface StreamHandlers {
  onEvent: (event: AgentEvent) => void;
  /** 传输层失败（断流 / 建流被拒 / JSON 解析失败）；SSE 的 error 事件是业务错误，不走这里 */
  onError: (error: unknown) => void;
}

/** POST /chat 建流，逐帧解析 `data: {json}`，按 type 分发给 onEvent；流读完即返回。 */
export async function streamChat(
  baseUrl: string,
  body: { conversation_id: string; message: string },
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${baseUrl}/api/v1/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    handlers.onError(err);
    return;
  }
  if (!res.ok || !res.body) {
    // 建流被拒：409（同会话已有运行中任务）等，body 仍是封皮
    let message = `请求失败（${res.status}）`;
    try {
      const envelope = await res.json();
      if (envelope.message) message = envelope.message;
    } catch {
      // 保持默认信息
    }
    handlers.onError(new ApiError(res.status, message));
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  const consume = (chunk: string): void => {
    buffer += chunk;
    const frames = buffer.split("\n\n"); // 最后一段可能不完整，留在 buffer
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      const dataLine = frame
        .split("\n")
        .find((line) => line.startsWith("data:"));
      if (!dataLine) continue;
      try {
        handlers.onEvent(JSON.parse(dataLine.slice(5).trim()) as AgentEvent);
      } catch {
        // 单帧损坏只丢弃该帧,不让整条流中断成"连接中断"
        console.warn("丢弃无法解析的 SSE 帧", frame);
      }
    }
  };
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      consume(decoder.decode(value, { stream: true }));
    }
    consume(decoder.decode()); // 冲刷 decoder 里可能残留的尾字节
  } catch (err) {
    handlers.onError(err);
  }
}
