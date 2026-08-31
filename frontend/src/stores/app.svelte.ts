/**
 * 应用主 store：会话列表 + 每会话运行态 + 业务动作（发送/停止/审批/增删切）。
 *
 * 核心决策：会话切换时运行中任务**在后台继续运行**——
 * runtimes 按会话 id 各自持有时间线，SSE 事件写入事件所属会话的 runtime，
 * 与当前展示的会话无关；侧栏徽标显示运行中的会话。
 * runtimes 是 $state 里的普通对象（Record）——Svelte 只深度代理 POJO，Map 不代理。
 */
import { toast } from "svelte-sonner";
import { ApiError } from "@/api/client";
import {
  createConversation as apiCreate,
  decideApproval as apiDecide,
  deleteConversation as apiDelete,
  getMessages,
  listConversations,
  stopChat,
} from "@/api/endpoints";
import { streamChat } from "@/api/sse";
import type { Conversation } from "@/api/types";
import {
  applyEvent,
  emptyTimeline,
  restoreTimeline,
  type TimelineState,
} from "@/timeline/model";

export interface ConversationRuntime {
  timeline: TimelineState;
  busy: boolean;
}

export const appStore = $state({
  conversations: [] as Conversation[],
  activeId: null as string | null,
  runtimes: {} as Record<string, ConversationRuntime>,
});

/** 当前选中会话的运行态（无选中或尚未加载时为 undefined） */
export function activeRuntime(): ConversationRuntime | undefined {
  return appStore.activeId ? appStore.runtimes[appStore.activeId] : undefined;
}

/** backend ready 后调用：拉会话列表并选中最近活跃的一个 */
export async function loadConversations(baseUrl: string): Promise<void> {
  appStore.conversations = await listConversations(baseUrl);
  if (!appStore.activeId && appStore.conversations.length > 0) {
    await selectConversation(baseUrl, appStore.conversations[0].id);
  }
}

/** 切换会话：本地已有 runtime（含后台跑着的）直接展示，否则拉历史还原时间线 */
export async function selectConversation(
  baseUrl: string,
  id: string,
): Promise<void> {
  appStore.activeId = id;
  if (appStore.runtimes[id]) return;
  try {
    const messages = await getMessages(baseUrl, id);
    appStore.runtimes[id] = {
      timeline: restoreTimeline(messages),
      busy: false,
    };
  } catch (error) {
    toast.error(errorText(error, "加载会话历史失败"));
  }
}

/** 新建会话并选中（空时间线） */
export async function createConversation(baseUrl: string): Promise<void> {
  try {
    const conversation = await apiCreate(baseUrl);
    appStore.conversations.unshift(conversation);
    appStore.runtimes[conversation.id] = {
      timeline: emptyTimeline(),
      busy: false,
    };
    appStore.activeId = conversation.id;
  } catch (error) {
    toast.error(errorText(error, "新建会话失败"));
  }
}

/** 删除会话（运行中的禁止删）；删的是当前会话则切到列表剩余的第一个。
 * 与 API 层 deleteConversation 同名：这里是「UI 删除动作」（含守卫与切换），
 * API 层是纯 REST 调用。 */
export async function deleteConversation(
  baseUrl: string,
  id: string,
): Promise<void> {
  if (appStore.runtimes[id]?.busy) {
    toast.warning("会话正在运行任务，请先停止再删除");
    return;
  }
  try {
    await apiDelete(baseUrl, id);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) {
      toast.error(errorText(error, "删除会话失败"));
      return;
    }
  }
  delete appStore.runtimes[id];
  appStore.conversations = appStore.conversations.filter((c) => c.id !== id);
  if (appStore.activeId === id) {
    appStore.activeId = null;
    const next = appStore.conversations[0];
    if (next) await selectConversation(baseUrl, next.id);
  }
}

/**
 * 发送消息：push user 条目 → 建流；事件经 applyEvent 写入该会话的 runtime。
 * done 后刷新列表（标题已被后端自动命名、排序按活跃更新）。
 * 409/断流：已收到过事件则保留现场并提示；一个事件都没有（如 409 并发守卫，
 * 后端此时也不会落库）则回滚本地 user 条目。
 */
export async function sendMessage(
  baseUrl: string,
  conversationId: string,
  text: string,
): Promise<void> {
  const runtime = appStore.runtimes[conversationId];
  if (!runtime || runtime.busy) return;

  const itemsBefore = runtime.timeline.items.length;
  runtime.timeline.items.push({ kind: "user", text });
  runtime.busy = true;
  let receivedEvents = false;

  await streamChat(
    baseUrl,
    { conversation_id: conversationId, message: text },
    {
      onEvent: (event) => {
        receivedEvents = true;
        const target = appStore.runtimes[conversationId];
        if (!target) return; // 理论不可达：运行中的会话禁止删除
        target.timeline = applyEvent(target.timeline, event);
        if (event.type === "done") {
          target.busy = false;
          void refreshConversations(baseUrl);
        }
      },
      onError: (error) => {
        const target = appStore.runtimes[conversationId];
        if (!target) return;
        target.busy = false;
        if (!receivedEvents) {
          // 建流即失败：后端没有受理（409 等），本地回滚
          target.timeline.items.length = itemsBefore;
          toast.error(errorText(error, "发送失败"));
        } else {
          // 中途断流：保留已生成内容，标记中断
          target.timeline.items.push({
            kind: "error",
            message: "连接中断，已保留生成内容",
          });
          toast.error(errorText(error, "连接中断"));
        }
      },
    },
  );
}

/** 停止运行中的任务（SSE 随后以 interrupted → done 收尾，busy 在 done 时释放） */
export async function stopRunning(
  baseUrl: string,
  conversationId: string,
): Promise<void> {
  try {
    await stopChat(baseUrl, conversationId);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) {
      toast.error(errorText(error, "停止失败"));
    }
  }
}

/** 审批决议：与 SSE 两条独立连接；410 = 已决议/超时，UI 已由事件定型，静默容忍 */
export async function decideApproval(
  baseUrl: string,
  approvalId: string,
  approved: boolean,
): Promise<void> {
  try {
    await apiDecide(baseUrl, approvalId, approved);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 410) {
      toast.error(errorText(error, "提交审批失败"));
    }
  }
}

/** 重新拉列表（done 后刷新标题/排序）；不动本地 runtime */
async function refreshConversations(baseUrl: string): Promise<void> {
  try {
    appStore.conversations = await listConversations(baseUrl);
  } catch {
    // 刷新失败不打扰：下一次操作自然重试
  }
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}
