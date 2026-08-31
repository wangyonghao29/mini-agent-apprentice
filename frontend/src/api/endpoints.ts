/**
 * REST 端点——前端 ↔ 后端的全部 REST 通讯面（SSE 流见 sse.ts）。
 * baseUrl 形如 http://127.0.0.1:<port>（端口由桌面壳动态分配，见 platform 层），本层拼 /api/v1 前缀。
 * 所有函数的失败路径统一抛 ApiError（见 client.ts）。
 */
import { request } from "./client";
import type { Conversation, Message } from "./types";

/** 会话列表（后端按 updated_at 倒序 = 最近活跃在前）。 */
export async function listConversations(
  baseUrl: string,
): Promise<Conversation[]> {
  return request(`${baseUrl}/api/v1/conversations`);
}

/** 新建会话（标题为后端默认「新对话」，首轮对话后由后端自动命名）。 */
export async function createConversation(
  baseUrl: string,
): Promise<Conversation> {
  return request(`${baseUrl}/api/v1/conversations`, { method: "POST" });
}

/** 删除会话（CASCADE 带走消息）；404 = 不存在。 */
export async function deleteConversation(
  baseUrl: string,
  conversationId: string,
): Promise<void> {
  await request(`${baseUrl}/api/v1/conversations/${conversationId}`, {
    method: "DELETE",
  });
}

/** 历史协议消息数组——时间线还原（restoreTimeline）的输入；404 = 不存在。 */
export async function getMessages(
  baseUrl: string,
  conversationId: string,
): Promise<Message[]> {
  return request(`${baseUrl}/api/v1/conversations/${conversationId}/messages`);
}

/** 停止运行中的任务（SSE 随后以 interrupted 收尾）；404 = 该会话没有运行中的任务。 */
export async function stopChat(
  baseUrl: string,
  conversationId: string,
): Promise<void> {
  await request(`${baseUrl}/api/v1/chat/${conversationId}/stop`, {
    method: "POST",
  });
}

/**
 * 扩展机制清单：commands 供 / 菜单列出与发送前展开；
 * skills 由模型按 system 提示自行触发（前端暂不展示，字段仅保持契约完整）。
 */
export interface Extensions {
  commands: { name: string; description: string; template: string }[];
  skills: { name: string; description: string; path: string }[];
}

/** / 命令与技能清单（文件约定见 backend/src/agent_backend/agent/extensions.py）。 */
export async function getExtensions(baseUrl: string): Promise<Extensions> {
  return request(`${baseUrl}/api/v1/extensions`);
}

/**
 * 审批决议——与 SSE 是两条独立连接（决议走 HTTP 入，事件从 SSE 出）。
 * 同一审批只能决议一次；410 = 已决议或超时被清理（幂等，UI 已由 SSE 事件定型时忽略即可）。
 */
export async function decideApproval(
  baseUrl: string,
  approvalId: string,
  approved: boolean,
): Promise<void> {
  await request(`${baseUrl}/api/v1/approvals/${approvalId}/decision`, {
    method: "POST",
    body: JSON.stringify({ approved }),
  });
}
