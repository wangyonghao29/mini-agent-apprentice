/**
 * 后端契约类型——与 backend/src/agent_backend 的实际实现一一对应（事实源是代码）。
 * REST 前缀 /api/v1；所有响应统一封皮，错误（409/404/410/422…）也是封皮。
 */

/** 统一响应封皮 */
export interface ApiEnvelope<T> {
  code: "success" | "fail";
  message: string;
  data: T;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

/** 结构化 diff 行：ctx 灰、add 绿、del 红 */
export interface DiffLine {
  type: "ctx" | "add" | "del";
  text: string;
}

/** OpenAI 风格协议消息（GET /conversations/{id}/messages 的返回形态） */
export interface ToolCallRef {
  id: string;
  type: "function";
  function: { name: string; arguments: string };
}

export interface Message {
  role: "user" | "assistant" | "tool" | "system";
  content: string;
  /** role=assistant 时可能带：模型发起的工具调用（arguments 是 JSON 字符串） */
  tool_calls?: ToolCallRef[];
  /** role=tool 时带：与 assistant.tool_calls[].id 配对 */
  tool_call_id?: string;
}

/** 审批详情（GET /approvals/{id}；decision 为 null 表示等待中，410 = 不存在/已结束） */
export interface ApprovalDetail {
  id: string;
  tool: string;
  arguments: Record<string, unknown>;
  diff: DiffLine[] | null;
  decision: boolean | null;
}

/** SSE 事件（POST /chat 逐帧 data 载荷，前端按 type 分发） */
export type AgentEvent =
  | { type: "step_start"; step: number }
  | { type: "delta"; text: string }
  | {
      type: "tool_call";
      id: string;
      name: string;
      arguments: Record<string, unknown>;
    }
  | {
      type: "approval_required";
      id: string;
      tool: string;
      arguments: Record<string, unknown>;
      diff: DiffLine[];
    }
  | {
      type: "approval_result";
      id: string;
      approved: boolean;
      timed_out: boolean;
    }
  | { type: "tool_result"; id: string; content: string; ok: boolean }
  | { type: "reasoning"; text: string }
  | { type: "error"; message: string }
  | { type: "interrupted" }
  | { type: "done"; steps: number };
