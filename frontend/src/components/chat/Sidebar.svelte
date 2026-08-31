<script lang="ts">
  /** 会话侧栏：会话列表 + 新建 + 后端状态与日志抽屉。
   *  会话相关状态由 props 传入；后端连接状态与主题读全局 store。 */
  import { Copy, Moon, Plus, ScrollText, Sun, Trash2 } from "@lucide/svelte";
  import { mode, toggleMode } from "mode-watcher";
  import type { Conversation } from "@/api/types";
  import brand from "@/assets/brand.png";
  import { Button } from "@/components/ui/button";
  import {
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
  } from "@/components/ui/collapsible";
  import { ScrollArea } from "@/components/ui/scroll-area";
  import { backendStore } from "@/stores/backend.svelte";

  let {
    conversations,
    activeId,
    runningIds,
    onSelect,
    onCreate,
    onDelete,
  }: {
    conversations: Conversation[];
    activeId: string | null;
    runningIds: string[];
    onSelect: (id: string) => void;
    onCreate: () => void;
    onDelete: (id: string) => void;
  } = $props();

  const STATUS_VIEW = {
    starting: { dot: "bg-primary animate-pulse", label: "后端启动中" },
    ready: { dot: "bg-success", label: "后端在线" },
    stopped: { dot: "bg-destructive", label: "后端已退出" },
    error: { dot: "bg-destructive", label: "后端启动失败" },
  } as const;

  let logOpen = $state(false);

  function copyBaseUrl(): void {
    if (backendStore.baseUrl)
      void navigator.clipboard.writeText(backendStore.baseUrl);
  }
</script>

<aside class="flex w-64 shrink-0 flex-col bg-sidebar text-sidebar-foreground">
  <!-- 品牌行 + 主题切换 -->
  <header class="flex items-center justify-between px-4 pt-4 pb-3">
    <h1
      class="flex items-center gap-2 text-[13px] font-semibold tracking-tight"
    >
      <img src={brand} alt="" class="size-8 rounded-lg object-cover" />
      agent-apprentice
    </h1>
    <Button
      variant="ghost"
      size="icon-sm"
      class="text-sidebar-foreground/70 hover:text-sidebar-foreground"
      onclick={toggleMode}
      title="切换明暗主题"
    >
      {#if mode.current === "dark"}
        <Sun class="size-4" />
      {:else}
        <Moon class="size-4" />
      {/if}
    </Button>
  </header>

  <!-- 新建会话 -->
  <div class="px-3 pb-2">
    <Button
      variant="outline"
      class="w-full justify-start gap-2 rounded-lg bg-card/50 hover:bg-card"
      onclick={onCreate}
    >
      <Plus class="size-4" /> 新建会话
    </Button>
  </div>

  <!-- 会话列表 -->
  <nav class="min-h-0 flex-1 overflow-y-auto px-2">
    {#if conversations.length === 0}
      <p
        class="px-3 py-8 text-center text-xs leading-relaxed text-muted-foreground"
      >
        还没有会话<br />点上方按钮开始
      </p>
    {:else}
      <ul class="space-y-0.5">
        {#each conversations as conversation (conversation.id)}
          <li
            class="group flex items-center gap-1 rounded-lg
              {conversation.id === activeId
              ? 'bg-sidebar-accent'
              : 'hover:bg-sidebar-accent/60'}"
          >
            <button
              type="button"
              class="min-w-0 flex-1 truncate px-2.5 py-2 text-left text-[13px]
                {conversation.id === activeId ? 'font-medium' : ''}"
              onclick={() => onSelect(conversation.id)}
            >
              {conversation.title}
            </button>
            {#if runningIds.includes(conversation.id)}
              <span
                class="size-1.5 shrink-0 animate-pulse rounded-full bg-primary"
                title="运行中"
              ></span>
            {/if}
            <button
              type="button"
              class="mr-1.5 hidden text-sidebar-foreground/50 group-hover:block hover:text-sidebar-foreground"
              aria-label="删除会话"
              onclick={() => onDelete(conversation.id)}
            >
              <Trash2 class="size-3.5" />
            </button>
          </li>
        {/each}
      </ul>
    {/if}
  </nav>

  <!-- 后端状态 + 日志抽屉 -->
  <footer class="px-3 pb-3 text-xs">
    <div class="flex items-center gap-2">
      <span
        class={`inline-block size-2 rounded-full ${STATUS_VIEW[backendStore.status].dot}`}
      ></span>
      <span class="flex-1 text-muted-foreground"
        >{STATUS_VIEW[backendStore.status].label}</span
      >
      {#if backendStore.baseUrl}
        <button
          type="button"
          class="text-muted-foreground/70 hover:text-foreground"
          title={backendStore.baseUrl}
          onclick={copyBaseUrl}
        >
          <Copy class="size-3.5" />
        </button>
      {/if}
    </div>
    {#if backendStore.status === "error" || backendStore.status === "stopped"}
      <p class="mt-1 line-clamp-2 text-destructive/90">
        {backendStore.errorDetail}
      </p>
    {/if}

    <Collapsible bind:open={logOpen}>
      <CollapsibleTrigger
        class="mt-2.5 flex items-center gap-1.5 text-muted-foreground transition-colors hover:text-foreground"
      >
        <ScrollText class="size-3.5" />
        后端日志
      </CollapsibleTrigger>
      <CollapsibleContent>
        <ScrollArea
          class="mt-1.5 h-36 rounded-lg bg-card/70 p-2 font-mono text-[11px] leading-snug"
        >
          {#each backendStore.logs as line, i (i)}
            <div
              class={line.source === "stderr"
                ? "text-destructive/90"
                : "text-muted-foreground"}
            >
              {line.text || " "}
            </div>
          {/each}
        </ScrollArea>
      </CollapsibleContent>
    </Collapsible>
  </footer>
</aside>
