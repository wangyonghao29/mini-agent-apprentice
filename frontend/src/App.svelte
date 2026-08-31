<script lang="ts">
  /** 根布局：左侧 Sidebar（会话列表 + 后端状态），右侧 Timeline + Composer。
   *  启动序：等 sidecar 就绪后加载会话列表，选中最近活跃的一个。 */
  import { CircleAlert, Plus, Sparkles } from "@lucide/svelte";
  import { ModeWatcher } from "mode-watcher";
  import { Toaster } from "@/components/ui/sonner";
  import { Button } from "@/components/ui/button";
  import Composer from "@/components/chat/Composer.svelte";
  import Sidebar from "@/components/chat/Sidebar.svelte";
  import Timeline from "@/components/chat/Timeline.svelte";
  import { backendStore, initBackend } from "@/stores/backend.svelte";
  import {
    activeRuntime,
    appStore,
    createConversation,
    decideApproval,
    deleteConversation,
    loadConversations,
    selectConversation,
    sendMessage,
    stopRunning,
  } from "@/stores/app.svelte";

  let baseUrl = $state("");
  void boot();

  async function boot(): Promise<void> {
    try {
      baseUrl = await initBackend();
      await loadConversations(baseUrl);
    } catch {
      // 失败状态已进 backendStore，界面按状态呈现
    }
  }

  const runtime = $derived(activeRuntime());
  const runningIds = $derived(
    Object.entries(appStore.runtimes)
      .filter(([, r]) => r.busy)
      .map(([id]) => id),
  );
</script>

<ModeWatcher />
<Toaster />

<div class="flex h-screen bg-background text-foreground">
  <Sidebar
    conversations={appStore.conversations}
    activeId={appStore.activeId}
    {runningIds}
    onSelect={(id) => void selectConversation(baseUrl, id)}
    onCreate={() => void createConversation(baseUrl)}
    onDelete={(id) => void deleteConversation(baseUrl, id)}
  />
  <main class="flex min-w-0 flex-1 flex-col">
    {#if backendStore.status !== "ready"}
      <div
        class="flex flex-1 flex-col items-center justify-center gap-3 px-6 text-center text-sm text-muted-foreground"
      >
        {#if backendStore.status === "starting"}
          <span class="size-2 animate-pulse rounded-full bg-primary"></span>
          <p>正在启动后端引擎…</p>
        {:else}
          <CircleAlert class="size-5 text-destructive/70" />
          <p>
            {backendStore.status === "stopped"
              ? "后端进程已退出，请重启应用"
              : "后端启动失败，展开侧栏「后端日志」排查"}
          </p>
        {/if}
      </div>
    {:else if runtime}
      <!-- 轻量头部：当前会话标题 + 运行中的步数计数（体现 agent 循环进度） -->
      <header
        class="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-border/60 px-6"
      >
        <span class="truncate text-[13px] font-medium text-foreground/85">
          {appStore.conversations.find((c) => c.id === appStore.activeId)
            ?.title ?? ""}
        </span>
        {#if runtime.busy}
          <span
            class="flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground"
          >
            <span class="size-1.5 animate-pulse rounded-full bg-primary"></span>
            第 {runtime.timeline.step || 1} 步
          </span>
        {/if}
      </header>
      <Timeline
        items={runtime.timeline.items}
        thinking={runtime.timeline.thinking}
        thinkingStartedAt={runtime.timeline.thinkingStartedAt}
        streaming={runtime.timeline.streaming}
        busy={runtime.busy}
        onDecide={(approvalId, approved) =>
          void decideApproval(baseUrl, approvalId, approved)}
      />
      <Composer
        busy={runtime.busy}
        onSend={(text) => void sendMessage(baseUrl, appStore.activeId!, text)}
        onStop={() => void stopRunning(baseUrl, appStore.activeId!)}
      />
    {:else}
      <div
        class="flex flex-1 flex-col items-center justify-center gap-4 px-6 text-center"
      >
        <div
          class="flex size-12 items-center justify-center rounded-2xl bg-bubble"
        >
          <Sparkles class="size-5 text-primary" />
        </div>
        <div class="space-y-1">
          <p class="text-[15px] font-medium">开始一段新对话</p>
          <p class="text-[13px] text-muted-foreground">
            选择左侧会话，或直接新建一个
          </p>
        </div>
        <Button
          class="gap-1.5 rounded-full"
          onclick={() => void createConversation(baseUrl)}
        >
          <Plus class="size-4" /> 新建会话
        </Button>
      </div>
    {/if}
  </main>
</div>
