/**
 * 时间线模型——「事件 / 协议消息 → 时间线条目」的纯函数层，无副作用。
 *
 * 两处消费必须输出同一结构：
 *  - 实时：applyEvent() 逐帧消费 SSE AgentEvent（返回新状态）
 *  - 历史：restoreTimeline() 消费 GET /messages 的协议消息数组（重启后会话还原）
 */
import type { AgentEvent, DiffLine, Message } from "@/api/types";

export type TimelineItem =
  | { kind: "step"; step: number }
  | { kind: "user"; text: string }
  | { kind: "assistant"; text: string }
  | {
      kind: "thinking";
      /** 本轮思考全文（reasoning 增量拼接） */
      text: string;
      /** 思考起止时间戳（组件算时长用）；思考不落库，历史还原无此条目 */
      startedAt: number;
      endedAt: number;
    }
  | {
      kind: "tool";
      /** 工具调用 id（tool_result 按 id 回填） */
      id: string;
      name: string;
      arguments: Record<string, unknown>;
      status: "running" | "done" | "failed";
      result?: string;
      /** 写入类工具的审批子状态：approval_required 挂到最近一条 running 工具上（事件流内严格顺序） */
      approval?: {
        id: string;
        diff: DiffLine[];
        decision: "pending" | "approved" | "rejected";
        timedOut: boolean;
      };
    }
  | { kind: "system-note"; text: string }
  | { kind: "error"; message: string }
  | { kind: "interrupted" };

export interface TimelineState {
  items: TimelineItem[];
  /** 正在生成的文本（delta 累积，下一轮 step/tool_call/终止事件时固化为 assistant 条目） */
  streaming: string;
  /** 本轮思考的累积文本（reasoning 增量；先于同轮文本到达，首个 delta/tool_call/终止事件时固化） */
  thinking: string;
  /** 本轮思考的开始时间戳（时长显示用；null = 本轮还没有思考） */
  thinkingStartedAt: number | null;
  /** 当前步数（输入区上方的步数计数用；历史还原后为 0） */
  step: number;
}

export function emptyTimeline(): TimelineState {
  return {
    items: [],
    streaming: "",
    thinking: "",
    thinkingStartedAt: null,
    step: 0,
  };
}

/**
 * 事件 reducer——每种 AgentEvent 一个分支，返回新状态（调用方整体替换）。
 * 时序知识：delta 先流式累积；tool_call 与 approval_required 严格相邻（后端同步
 * 顺序产出），审批挂最近一条 running 工具；三条终止路径都以 done 收尾。
 */
export function applyEvent(
  state: TimelineState,
  event: AgentEvent,
): TimelineState {
  const next: TimelineState = { ...state, items: [...state.items] };
  switch (event.type) {
    case "step_start": {
      flushThinking(next);
      flushStreaming(next);
      next.step = event.step;
      next.items.push({ kind: "step", step: event.step });
      break;
    }
    case "reasoning": {
      next.thinking += event.text;
      next.thinkingStartedAt ??= Date.now();
      break;
    }
    case "delta": {
      flushThinking(next);
      next.streaming += event.text;
      break;
    }
    case "tool_call": {
      flushThinking(next);
      flushStreaming(next);
      next.items.push({
        kind: "tool",
        id: event.id,
        name: event.name,
        arguments: event.arguments,
        status: "running",
      });
      break;
    }
    case "approval_required": {
      const target = lastRunningTool(next);
      if (target) {
        target.approval = {
          id: event.id,
          diff: event.diff,
          decision: "pending",
          timedOut: false,
        };
      }
      break;
    }
    case "approval_result": {
      const tool = findToolByApproval(next, event.id);
      if (tool?.approval) {
        tool.approval.decision = event.approved ? "approved" : "rejected";
        tool.approval.timedOut = event.timed_out;
      }
      break;
    }
    case "tool_result": {
      const tool = next.items.find(
        (item): item is Extract<TimelineItem, { kind: "tool" }> =>
          item.kind === "tool" && item.id === event.id,
      );
      if (tool) {
        tool.status = event.ok ? "done" : "failed";
        tool.result = event.content;
      }
      break;
    }
    case "error": {
      flushThinking(next);
      flushStreaming(next);
      next.items.push({ kind: "error", message: event.message });
      break;
    }
    case "interrupted": {
      flushThinking(next);
      flushStreaming(next);
      next.items.push({ kind: "interrupted" });
      break;
    }
    case "done": {
      flushThinking(next);
      flushStreaming(next);
      break;
    }
  }
  return next;
}

/**
 * 历史还原——协议消息数组 → 时间线。
 * assistant.tool_calls 与其后 role:'tool' 消息按 tool_call_id 配对成工具条目；
 * 写入类工具（write_file/edit_file）的工具结果含后端固定拒绝话术时还原为已拒绝
 * 审批态；role:'system' 的中断/强制停止备注 → system-note 条目。
 */
export function restoreTimeline(messages: Message[]): TimelineState {
  const state = emptyTimeline();
  const pendingTools = new Map<
    string,
    Extract<TimelineItem, { kind: "tool" }>
  >();

  for (const message of messages) {
    switch (message.role) {
      case "user": {
        state.items.push({ kind: "user", text: message.content });
        break;
      }
      case "assistant": {
        if (message.content) {
          state.items.push({ kind: "assistant", text: message.content });
        }
        for (const call of message.tool_calls ?? []) {
          const tool: Extract<TimelineItem, { kind: "tool" }> = {
            kind: "tool",
            id: call.id,
            name: call.function.name,
            arguments: parseArguments(call.function.arguments),
            status: "running",
          };
          if (APPROVAL_TOOLS.has(call.function.name)) {
            // diff 历史里拿不到（只存在审批事件里），卡片折叠态用不到
            tool.approval = {
              id: "",
              diff: [],
              decision: "pending",
              timedOut: false,
            };
          }
          state.items.push(tool);
          pendingTools.set(call.id, tool);
        }
        break;
      }
      case "tool": {
        const tool = message.tool_call_id
          ? pendingTools.get(message.tool_call_id)
          : undefined;
        if (tool) {
          tool.result = message.content;
          const failed = containsBusinessError(message.content);
          tool.status = failed ? "failed" : "done";
          if (tool.approval) {
            const rejected = REJECTED_BY_USER.test(message.content);
            tool.approval.decision = rejected ? "rejected" : "approved";
            tool.approval.timedOut = APPROVAL_TIMED_OUT.test(message.content);
          }
          pendingTools.delete(message.tool_call_id!);
        }
        break;
      }
      case "system": {
        state.items.push({ kind: "system-note", text: message.content });
        break;
      }
    }
  }
  return state;
}

/** 后端注册表里 requires_approval 的工具名（tools/registry.py 唯一事实来源的镜像） */
const APPROVAL_TOOLS = new Set(["write_file", "edit_file"]);

// 后端拒绝决议时写进 tool 结果的固定话术（agent/loop.py）；超时是其中一种
const REJECTED_BY_USER = /用户拒绝|用户未在|按拒绝处理/;
const APPROVAL_TIMED_OUT = /用户未在/;

function flushStreaming(state: TimelineState): void {
  if (state.streaming !== "") {
    state.items.push({ kind: "assistant", text: state.streaming });
    state.streaming = "";
  }
}

/** 思考固化：本轮思考结束（首个文本/工具/终止事件到达）时入列并清空累积 */
function flushThinking(state: TimelineState): void {
  if (state.thinking !== "" && state.thinkingStartedAt !== null) {
    state.items.push({
      kind: "thinking",
      text: state.thinking,
      startedAt: state.thinkingStartedAt,
      endedAt: Date.now(),
    });
  }
  state.thinking = "";
  state.thinkingStartedAt = null;
}

function lastRunningTool(
  state: TimelineState,
): Extract<TimelineItem, { kind: "tool" }> | undefined {
  for (let i = state.items.length - 1; i >= 0; i--) {
    const item = state.items[i];
    if (item.kind === "tool") {
      return item.status === "running" ? item : undefined;
    }
  }
  return undefined;
}

function findToolByApproval(
  state: TimelineState,
  approvalId: string,
): Extract<TimelineItem, { kind: "tool" }> | undefined {
  return state.items.find(
    (item): item is Extract<TimelineItem, { kind: "tool" }> =>
      item.kind === "tool" && item.approval?.id === approvalId,
  );
}

function parseArguments(raw: string): Record<string, unknown> {
  try {
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    return {};
  }
}

/** 工具结果约定为 JSON 载荷，带 error 键 = 业务失败（与后端 execute_tool 同一判据） */
function containsBusinessError(content: string): boolean {
  try {
    return "error" in (JSON.parse(content) as object);
  } catch {
    return false;
  }
}
